"""Score the CAD rules on FloorPlanCAD's official test drawings: plans the rules have never seen.

Each test file is a 10 m x 10 m tile of a real CAD drawing, as SVG, keeping the drawing's own
layer names; every labelled line carries `semantic-id` (what it is) and `instance-id` (which
object). A tile is rewritten as DXF (layers kept, millimetres) and run through the pipeline
exactly like an upload, rules only.

Label numbers in these files (checked on the data, Nov 2026 - they differ from the published
list): 1 wall, 2 curtain wall, 3 single door, 4 double door, 5 sliding door, 6-8 other doors,
9 window, 10 bay window, 11 blind window, 12 opening symbol, 13-32 furniture and fixtures.

usage: python floorplancad.py view <tile> ...        draw the labels of tiles (out/fpc_view_*.png)
       python floorplancad.py score [--n 300] [--seed 7]
The dataset is non-commercial (CC BY-NC 4.0) and stays in .cache/ (git-ignored).
"""
import json
import math
import os
import random
import re
import sys
import xml.etree.ElementTree as ET

import numpy as np

from bench_core import CACHE, OUT, _min_dist, _samples

FPC = os.path.join(CACHE, "floorplancad")
SVG_DIR = os.path.join(FPC, "test_svg")
TILE_UNITS = 100.0
MM_PER_UNIT = 100.0                   # door swings come out at 600 / 800 / 900 / 1000 mm
TILE_M = TILE_UNITS * MM_PER_UNIT / 1000.0
WALL, CURTAIN = 1, 2
DOORS = {3: "single", 4: "double", 5: "sliding", 6: "other", 7: "other", 8: "other"}
WINDOWS = {9, 10, 11}
OPENING_SYMBOL = 12
FURNITURE = set(range(13, 30))
_NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
_LINE = re.compile(rf"M\s*({_NUM})[ ,]+({_NUM})\s*L\s*({_NUM})[ ,]+({_NUM})")
_ARC = re.compile(rf"M\s*({_NUM})[ ,]+({_NUM})\s*A\s*({_NUM})[ ,]+({_NUM})\s+({_NUM})\s+([01])[ ,]+([01])\s+({_NUM})[ ,]+({_NUM})")
_SVG = "{http://www.w3.org/2000/svg}"
_INK = "{http://www.inkscape.org/namespaces/inkscape}"


def _arc_centre(x0, y0, r, large, sweep, x1, y1):
    """Centre of an SVG circular arc (SVG axes, y down), or None if the radius is too small."""
    dx, dy = (x0 - x1) / 2.0, (y0 - y1) / 2.0
    d2 = dx * dx + dy * dy
    if d2 < 1e-18 or r * r < d2:
        return None
    k = math.sqrt(max(0.0, r * r - d2) / d2) * (-1.0 if large == sweep else 1.0)
    return (x0 + x1) / 2.0 + k * dy, (y0 + y1) / 2.0 - k * dx


def parse(path):
    """-> list of primitives: {"layer", "kind": line|arc|circle|text, "sem", "inst", ...} in
    tile units with y UP. arc: cx, cy, r, a0, a1 (degrees, counter-clockwise from a0 to a1)."""
    out = []
    root = ET.parse(path).getroot()
    for g in root.iter(_SVG + "g"):
        layer = g.get(_INK + "label") or g.get("id") or "0"
        for e in g:
            tag = e.tag.replace(_SVG, "")
            sem = int(e.get("semantic-id") or 0)
            inst = int(e.get("instance-id") or -1)
            base = {"layer": layer, "sem": sem, "inst": inst}
            if tag == "path":
                d = e.get("d") or ""
                m = _ARC.search(d)
                if m:
                    x0, y0, rx, ry, _, large, sweep, x1, y1 = (float(v) for v in m.groups())
                    chord = math.hypot(x1 - x0, y1 - y0)
                    c = _arc_centre(x0, y0, rx, int(large), int(sweep), x1, y1) if abs(rx - ry) < 1e-6 * max(1.0, rx) else None
                    if c is None or chord < 1e-9 or rx / chord >= 5.0:     # nearly straight: a line
                        out.append({**base, "kind": "line", "p": (x0, TILE_UNITS - y0, x1, TILE_UNITS - y1)})
                        continue
                    # Flip y: a clockwise-on-screen arc (sweep 1) becomes counter-clockwise, and back.
                    ang = lambda x, y: math.degrees(math.atan2(-(y - c[1]), x - c[0])) % 360.0   # noqa: E731
                    a_start, a_end = ang(x0, y0), ang(x1, y1)
                    a0, a1 = (a_start, a_end) if int(sweep) == 0 else (a_end, a_start)
                    out.append({**base, "kind": "arc", "cx": c[0], "cy": TILE_UNITS - c[1], "r": rx, "a0": a0, "a1": a1,
                                "p": (x0, TILE_UNITS - y0, x1, TILE_UNITS - y1)})
                    continue
                m = _LINE.search(d)
                if m:
                    x0, y0, x1, y1 = (float(v) for v in m.groups())
                    out.append({**base, "kind": "line", "p": (x0, TILE_UNITS - y0, x1, TILE_UNITS - y1)})
            elif tag == "circle":
                out.append({**base, "kind": "circle", "cx": float(e.get("cx")), "cy": TILE_UNITS - float(e.get("cy")),
                            "r": float(e.get("r"))})
            elif tag == "text":
                out.append({**base, "kind": "text", "x": float(e.get("x") or 0), "y": TILE_UNITS - float(e.get("y") or 0),
                            "h": float(e.get("font-size") or 2), "text": "".join(e.itertext()).strip()})
    return out


def _bbox(prim):
    if prim["kind"] in ("line", "arc"):
        x0, y0, x1, y1 = prim["p"]
        pts = [(x0, y0), (x1, y1)]
        if prim["kind"] == "arc":                      # include the arc's bulge
            sweep = (prim["a1"] - prim["a0"]) % 360.0
            for k in range(1, 8):
                a = math.radians(prim["a0"] + sweep * k / 8.0)
                pts.append((prim["cx"] + prim["r"] * math.cos(a), prim["cy"] + prim["r"] * math.sin(a)))
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return min(xs), min(ys), max(xs), max(ys)
    if prim["kind"] == "circle":
        return prim["cx"] - prim["r"], prim["cy"] - prim["r"], prim["cx"] + prim["r"], prim["cy"] + prim["r"]
    return None


def tile_scale(prims):
    """Millimetres per tile unit. The dataset fits every drawing into a 100 x 100 tile, so the
    real size of a unit varies from tile to tile (door boxes are 0.3 m in one, 1.0 m in the
    next). The labelled doors give it back: a single door's box is about 0.95 m on its long
    side, a double door's about 1.5 m. Tiles with neither keep the typical 100 mm.
    So does any tile where a labelled swing is a normal 0.55-1.3 m door at 100 mm: going by the
    median alone blew up toilets full of 0.6 m cubicle doors by half (found in the Dec 2026 audit)."""
    if any(p["sem"] in (3, 4) and p["kind"] == "arc" and .55 <= p["r"] * MM_PER_UNIT / 1000 <= 1.3 for p in prims):
        return MM_PER_UNIT
    def sides(sem):
        boxes = {}
        for p in prims:
            if p["sem"] == sem and p["kind"] in ("line", "arc", "circle"):
                b = _bbox(p)
                o = boxes.get(p["inst"])
                boxes[p["inst"]] = b if o is None else (min(o[0], b[0]), min(o[1], b[1]), max(o[2], b[2]), max(o[3], b[3]))
        return sorted(max(b[2] - b[0], b[3] - b[1]) for b in boxes.values())
    for sem, real_mm in ((3, 950.0), (4, 1500.0)):
        v = sides(sem)
        if len(v) >= 2:
            mm = real_mm / v[len(v) // 2]
            return min(max(mm, 40.0), 300.0)
    return MM_PER_UNIT


def inside_box(prim, b, mm=MM_PER_UNIT):
    """Is a primitive's own box inside the metre box b (grown a little)?"""
    pb = _bbox(prim)
    if pb is None:
        return False
    u = mm / 1000.0
    pb = tuple(v * u for v in pb)
    return pb[0] >= b[0] - .05 and pb[1] >= b[1] - .05 and pb[2] <= b[2] + .05 and pb[3] <= b[3] + .05


def ground_truth(prims, mm=MM_PER_UNIT):
    """-> {"doors": [(kind, box)], "windows": [box], "ignore": [box], "wall_segs": [...],
    "opening_segs": [...]} in metres, y up. A box is (x0, y0, x1, y1)."""
    u = mm / 1000.0
    boxes = {}
    for p in prims:
        if p["sem"] in DOORS or p["sem"] in WINDOWS or p["sem"] == OPENING_SYMBOL:
            b = _bbox(p)
            if b is None:
                continue
            key = (p["sem"], p["inst"])
            o = boxes.get(key)
            boxes[key] = b if o is None else (min(o[0], b[0]), min(o[1], b[1]), max(o[2], b[2]), max(o[3], b[3]))
    m = lambda b: tuple(v * u for v in b)                                       # noqa: E731

    def segs(p):                                       # an arc is followed, not cut short between its ends
        if p["kind"] == "line":
            return [tuple(v * u for v in p["p"])]
        sweep = (p["a1"] - p["a0"]) % 360.0
        n = max(1, math.ceil(sweep / 6.0))
        at = [math.radians(p["a0"] + sweep * k / n) for k in range(n + 1)]
        pts = [((p["cx"] + p["r"] * math.cos(a)) * u, (p["cy"] + p["r"] * math.sin(a)) * u) for a in at]
        return [(*a, *b) for a, b in zip(pts, pts[1:])]

    return {
        "doors": [(DOORS[s], m(b)) for (s, _), b in boxes.items() if s in DOORS],
        "windows": [m(b) for (s, _), b in boxes.items() if s in WINDOWS],
        "ignore": [m(b) for (s, _), b in boxes.items() if s == OPENING_SYMBOL],
        "wall_segs": [s for p in prims if p["sem"] == WALL and p["kind"] in ("line", "arc") for s in segs(p)],
        "opening_segs": [s for p in prims if p["sem"] in WINDOWS or p["sem"] == CURTAIN
                         if p["kind"] in ("line", "arc") for s in segs(p)],
        "furniture": any(p["sem"] in FURNITURE for p in prims),
        "tile_m": TILE_UNITS * mm / 1000.0, "mm": mm,
    }


def view(tile):
    """Draw a tile with its door/window labels, to check the label numbers by eye."""
    import cv2
    prims = parse(os.path.join(SVG_DIR, tile + ".svg"))
    s = 12
    img = np.full((int(TILE_UNITS * s), int(TILE_UNITS * s), 3), 255, np.uint8)
    P = lambda x, y: (int(round(x * s)), int(round((TILE_UNITS - y) * s)))        # noqa: E731
    for p in prims:
        col = (0, 0, 0) if p["sem"] == WALL else (170, 170, 170)
        th = 2 if p["sem"] == WALL else 1
        if p["kind"] == "line":
            cv2.line(img, P(*p["p"][:2]), P(*p["p"][2:]), col, th, cv2.LINE_AA)
        elif p["kind"] == "arc":
            sweep = (p["a1"] - p["a0"]) % 360.0
            pts = [P(p["cx"] + p["r"] * math.cos(math.radians(p["a0"] + sweep * k / 16)),
                     p["cy"] + p["r"] * math.sin(math.radians(p["a0"] + sweep * k / 16))) for k in range(17)]
            cv2.polylines(img, [np.array(pts, np.int32)], False, col, th, cv2.LINE_AA)
        elif p["kind"] == "circle":
            cv2.circle(img, P(p["cx"], p["cy"]), max(1, int(p["r"] * s)), col, 1, cv2.LINE_AA)
    colours = {3: (0, 0, 255), 4: (255, 0, 255), 5: (0, 150, 0), 9: (255, 120, 0), 10: (255, 200, 0), 11: (200, 160, 0),
               12: (0, 200, 200), 2: (120, 60, 0), 6: (0, 100, 200), 7: (0, 100, 200), 8: (0, 100, 200)}
    boxes = {}
    for p in prims:
        if p["sem"] in colours and p["sem"] != 2:
            b = _bbox(p)
            if b:
                o = boxes.get((p["sem"], p["inst"]))
                boxes[(p["sem"], p["inst"])] = b if o is None else (min(o[0], b[0]), min(o[1], b[1]), max(o[2], b[2]), max(o[3], b[3]))
    for (sem, _), b in boxes.items():
        a, c = P(b[0], b[3]), P(b[2], b[1])
        cv2.rectangle(img, (a[0] - 3, a[1] - 3), (c[0] + 3, c[1] + 3), colours[sem], 2)
        cv2.putText(img, str(sem), (a[0] - 3, a[1] - 7), 0, 0.6, colours[sem], 2, cv2.LINE_AA)
    os.makedirs(OUT, exist_ok=True)
    out = os.path.join(OUT, f"fpc_view_{tile}.png")
    cv2.imwrite(out, img)
    return out


# ── tile -> DXF -> the pipeline ───────────────────────────────────────────
_BAD = re.compile(r'[<>/\\":;?*|=`,]')


def to_dxf(prims, path, mm=MM_PER_UNIT):
    """Write the tile as a millimetre DXF with the drawing's own layers."""
    import ezdxf
    doc = ezdxf.new("R2010", units=4)
    msp = doc.modelspace()
    s = mm
    names = {}
    for p in prims:
        name = names.get(p["layer"])
        if name is None:
            name = names[p["layer"]] = (_BAD.sub("_", p["layer"]).strip() or "0")[:200]
            if name != "0" and not doc.layers.has_entry(name):
                doc.layers.add(name)
        at = {"layer": name}
        if p["kind"] == "line":
            x0, y0, x1, y1 = p["p"]
            msp.add_line((x0 * s, y0 * s), (x1 * s, y1 * s), dxfattribs=at)
        elif p["kind"] == "arc":
            msp.add_arc((p["cx"] * s, p["cy"] * s), p["r"] * s, p["a0"], p["a1"], dxfattribs=at)
        elif p["kind"] == "circle":
            msp.add_circle((p["cx"] * s, p["cy"] * s), p["r"] * s, dxfattribs=at)
        elif p["kind"] == "text" and p["text"]:
            msp.add_text(p["text"], height=max(1.0, p["h"] * s), dxfattribs=at).set_placement((p["x"] * s, p["y"] * s))
    doc.saveas(path)


def detect_tile(dxf, cache):
    """Run the rules on every drawing the pipeline finds in the tile; results in tile metres."""
    os.environ["DREAMSPACE_CAD_AI"] = "0"
    from cad.converter import CadError
    from cad.detect import MARGIN_M, TARGET_LONG_PX, detect_file
    from cad.pipeline import inspect_file
    out = {"doors": [], "windows": [], "walls": [], "units": None, "clusters": 0}
    try:
        insp = inspect_file(dxf, cache)
    except CadError as exc:
        out["error"] = str(exc)[:120]
        return out
    out["units"] = insp["units"]["name"]
    for c in insp["clusters"]:
        try:
            det = detect_file(dxf, cache, cluster_id=c["id"])
        except CadError:
            continue
        out["clusters"] += 1
        mpu = det["stats"]["units"]["metres_per_unit"]
        x0, y0, x1, y1 = c["bbox"]
        h_m = (y1 - y0) * mpu
        ppm = TARGET_LONG_PX / (max((x1 - x0) * mpu, h_m) + 2 * MARGIN_M)

        def tile_m(px, py):      # preview pixels -> drawing units (mm) -> true metres
            return ((px / ppm - MARGIN_M) / mpu + x0) / 1000.0, ((h_m + MARGIN_M - py / ppm) / mpu + y0) / 1000.0

        for o in det["openings"]:
            out["doors" if o["type"] == "door" else "windows"].append(tile_m(o["x"], o["y"]))
        for w in det["walls"]:
            out["walls"].append((*tile_m(w["x1"], w["y1"]), *tile_m(w["x2"], w["y2"])))
    return out


# ── scoring ───────────────────────────────────────────────────────────────
EDGE_M = 0.3          # a labelled object closer than this to the tile edge may be cut off: not scored
PRED_EDGE_M = 0.5     # ...and a detection this close to the edge is not counted as false
PAD_M = 0.25          # a detection matches a labelled object if it lies in its box, grown by this
WALL_TOL_M = 0.25


def _complete(b, tile=TILE_M):
    return b[0] >= EDGE_M and b[1] >= EDGE_M and b[2] <= tile - EDGE_M and b[3] <= tile - EDGE_M


def _inside(pt, b, pad=PAD_M):
    return b[0] - pad <= pt[0] <= b[2] + pad and b[1] - pad <= pt[1] <= b[3] + pad


def match(preds, boxes, other_boxes, ignore_boxes, tile=TILE_M):
    """One-to-one: each detection to the labelled box it lies in (nearest centre first).
    -> (matched box indexes, counts of false / duplicate / wrong-kind detections)."""
    cand = []
    for i, pt in enumerate(preds):
        for j, b in enumerate(boxes):
            if _inside(pt, b):
                cand.append((math.hypot(pt[0] - (b[0] + b[2]) / 2, pt[1] - (b[1] + b[3]) / 2), i, j))
    used_p, used_b = set(), set()
    for _, i, j in sorted(cand):
        if i not in used_p and j not in used_b:
            used_p.add(i)
            used_b.add(j)
    false = dup = wrong = 0
    for i, pt in enumerate(preds):
        if i in used_p:
            continue
        if any(_inside(pt, b) for b in boxes):
            dup += 1                                   # a second detection on an object already found
        elif any(_inside(pt, b) for b in ignore_boxes) or min(pt[0], pt[1], tile - pt[0], tile - pt[1]) < PRED_EDGE_M:
            continue
        elif any(_inside(pt, b) for b in other_boxes):
            wrong += 1                                 # a door found where a window is labelled, or the reverse
        else:
            false += 1
    return used_b, false, dup, wrong


def score_tile(gt, pred):
    doors = [b for _, b in gt["doors"]]
    kinds = [k for k, _ in gt["doors"]]
    wins = gt["windows"]
    tile = gt["tile_m"]
    cut = [b for b in doors + wins if not _complete(b, tile)]
    hit_d, d_false, d_dup, d_wrong = match(pred["doors"], doors, wins, gt["ignore"] + cut, tile)
    hit_w, w_false, w_dup, w_wrong = match(pred["windows"], wins, doors, gt["ignore"] + cut, tile)
    res = {"doors": {}, "door_false": d_false, "door_dup": d_dup, "door_wrong_kind": d_wrong,
           "win_tp": 0, "win_fn": 0, "win_false": w_false, "win_dup": w_dup, "win_wrong_kind": w_wrong}
    for j, b in enumerate(doors):
        if _complete(b, tile):
            k = res["doors"].setdefault(kinds[j], [0, 0])
            k[0 if j in hit_d else 1] += 1
    for j, b in enumerate(wins):
        if _complete(b, tile):
            res["win_tp" if j in hit_w else "win_fn"] += 1
    g = _samples(gt["wall_segs"], 0.05)
    p = _samples(pred["walls"], 0.05)
    res["wall_gt_m"] = len(g) * 0.05
    res["wall_gt_hit_m"] = float((_min_dist(g, pred["walls"]) <= WALL_TOL_M).sum()) * 0.05 if len(g) else 0.0
    ok = _min_dist(p, gt["wall_segs"] + gt["opening_segs"]) <= WALL_TOL_M if len(p) else np.zeros(0, bool)
    for k, pt in enumerate(p):                         # our walls run through door openings
        if not ok[k] and any(_inside(pt, b) for b in doors):
            ok[k] = True
    res["wall_pred_m"] = len(p) * 0.05
    res["wall_pred_ok_m"] = float(ok.sum()) * 0.05
    return res


def run(n=300, seed=7):
    import glob
    import shutil
    work = os.path.join(FPC, "run")
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(os.path.join(work, "dxf"))
    os.makedirs(OUT, exist_ok=True)
    tiles = sorted(os.path.basename(f)[:-4] for f in glob.glob(os.path.join(SVG_DIR, "*.svg")))
    random.Random(seed).shuffle(tiles)
    rows = {}
    for t in tiles:
        if len(rows) >= n:
            break
        prims = parse(os.path.join(SVG_DIR, t + ".svg"))
        mm = tile_scale(prims)
        gt = ground_truth(prims, mm)
        scored = [b for _, b in gt["doors"] if _complete(b, gt["tile_m"])] + [b for b in gt["windows"] if _complete(b, gt["tile_m"])]
        if not scored or len(gt["wall_segs"]) < 20:
            continue                                   # nothing to score, or not a plan with walls
        dxf = os.path.join(work, "dxf", t + ".dxf")
        to_dxf(prims, dxf, mm)
        pred = detect_tile(dxf, os.path.join(work, "cache"))
        rows[t] = {**score_tile(gt, pred), "mm": round(mm, 1), "units": pred["units"], "clusters": pred["clusters"],
                   "furniture": gt["furniture"], "error": pred.get("error")}
        if len(rows) % 25 == 0:
            print(f"{len(rows)} tiles", flush=True)
            with open(os.path.join(OUT, "fpc_scores.json"), "w", encoding="utf-8") as f:
                json.dump(rows, f)
    with open(os.path.join(OUT, "fpc_scores.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f)
    shutil.rmtree(work, ignore_errors=True)
    return rows


def report(rows, title):
    pct = lambda a, b: f"{100.0 * a / b:5.1f}%" if b else "   n/a"                 # noqa: E731
    print(f"\n== {title}: {len(rows)} tiles")
    tot_tp = tot_fn = 0
    for kind in ("single", "double", "sliding", "other"):
        tp = sum(r["doors"].get(kind, [0, 0])[0] for r in rows)
        fn = sum(r["doors"].get(kind, [0, 0])[1] for r in rows)
        tot_tp += tp
        tot_fn += fn
        print(f"  {kind + ' doors':<15} found {tp:>4} of {tp + fn:<4} {pct(tp, tp + fn)}")
    bad = sum(r["door_false"] + r["door_wrong_kind"] for r in rows)
    print(f"  {'all doors':<15} found {tot_tp:>4} of {tot_tp + tot_fn:<4} {pct(tot_tp, tot_tp + tot_fn)}   "
          f"correct when it says door: {pct(tot_tp, tot_tp + bad)} "
          f"({sum(r['door_false'] for r in rows)} false, {sum(r['door_wrong_kind'] for r in rows)} on a window, "
          f"{sum(r['door_dup'] for r in rows)} doubled)")
    wtp, wfn = sum(r["win_tp"] for r in rows), sum(r["win_fn"] for r in rows)
    wbad = sum(r["win_false"] + r["win_wrong_kind"] for r in rows)
    print(f"  {'windows':<15} found {wtp:>4} of {wtp + wfn:<4} {pct(wtp, wtp + wfn)}   "
          f"correct when it says window: {pct(wtp, wtp + wbad)} "
          f"({sum(r['win_false'] for r in rows)} false, {sum(r['win_wrong_kind'] for r in rows)} on a door, "
          f"{sum(r['win_dup'] for r in rows)} doubled)")
    print(f"  {'walls':<15} found {pct(sum(r['wall_gt_hit_m'] for r in rows), sum(r['wall_gt_m'] for r in rows))} of labelled "
          f"wall length   correct: {pct(sum(r['wall_pred_ok_m'] for r in rows), sum(r['wall_pred_m'] for r in rows))} of detected")
    units = {}
    for r in rows:
        units[r["units"]] = units.get(r["units"], 0) + 1
    print(f"  units chosen: {units}   tiles with no drawing found: {sum(1 for r in rows if not r['clusters'])}")


if __name__ == "__main__":
    if sys.argv[1] == "view":
        for t in sys.argv[2:]:
            print(view(t))
    elif sys.argv[1] in ("score", "report"):
        arg = lambda k, d: int(sys.argv[sys.argv.index(k) + 1]) if k in sys.argv else d   # noqa: E731
        if sys.argv[1] == "score":
            rows = run(arg("--n", 300), arg("--seed", 7))
        else:
            with open(os.path.join(OUT, "fpc_scores.json"), encoding="utf-8") as f:
                rows = json.load(f)
        report(list(rows.values()), "FloorPlanCAD test tiles (never seen), rules only")
        report([r for r in rows.values() if r["furniture"]], "of those, tiles with furniture or fixtures (homes)")
