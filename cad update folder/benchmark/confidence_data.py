"""Evidence behind every detected door and window on FloorPlanCAD tiles, with the right answer.

usage: python confidence_data.py practice [--n 700]     drawings used to set the scores
       python confidence_data.py check                  the 300 tiles of seed 7, to test them
       python confidence_data.py fresh [--n 300]        buildings in none of the other sets
       python confidence_data.py own                    the hand-labelled plans in labels/, AI check on
       python confidence_data.py final [--n 300]        seed 99: run once, at the very end
Practice tiles never come from a building that appears in the check or final tiles.
Writes out/confidence_<set>.json
"""
import glob
import json
import math
import multiprocessing
import os
import random
import re
import shutil
import sys

import floorplancad as F
from bench_core import CACHE, OUT

PRACTICE_SEED, CHECK_SEED, FINAL_SEED, FRESH_SEED = 2024, 7, 99, 31


def shuffled(seed):
    tiles = sorted(os.path.basename(f)[:-4] for f in glob.glob(os.path.join(F.SVG_DIR, "*.svg")))
    random.Random(seed).shuffle(tiles)
    return tiles


def unplaced_swings(openings, scene):
    """Door swings in the drawing that no detected door uses: [door-like opening dicts]."""
    from cad import confidence
    out = []
    for a in scene.arcs:
        if not confidence._quarter(a):
            continue
        ends = [(a[4], a[5]), (a[6], a[7])]
        mids = [((a[0] + e[0]) / 2.0, (a[1] + e[1]) / 2.0) for e in ends]
        if any(o["type"] == "door" and min(math.hypot(o["x"] - m[0], o["y"] - m[1]) for m in mids)
               <= max(0.35, o["width"] / 2.0) for o in openings):
            continue
        k = 1 - a[9] if a[9] is not None else max((0, 1), key=lambda i: -confidence._face_dist(*ends[i], scene.raw_walls))
        if any(math.hypot(o["x"] - mids[k][0], o["y"] - mids[k][1]) < 0.25 for o in out):
            continue
        out.append({"type": "door", "x": mids[k][0], "y": mids[k][1], "width": a[2],
                    "chord": (a[0], a[1], *ends[k]), "leaf_end": ends[1 - k]})
    return out


def load(tile):
    """(prims, mm, gt), or None for a tile with nothing to score (same rule as floorplancad.run)."""
    prims = F.parse(os.path.join(F.SVG_DIR, tile + ".svg"))
    mm = F.tile_scale(prims)
    gt = F.ground_truth(prims, mm)
    if len(gt["wall_segs"]) < 20 or not any(
            F._complete(b, gt["tile_m"]) for b in [b for _, b in gt["doors"]] + gt["windows"]):
        return None
    return prims, mm, gt


def verdicts(points, kind, gt):
    """ok | double (second hit on one object) | door:<kind> / window (the wrong type) | nothing | skip"""
    doors, wins, tile = gt["doors"], gt["windows"], gt["tile_m"]
    own = [("door:" + k, b) for k, b in doors] if kind == "door" else [("window", b) for b in wins]
    other = [("window", b) for b in wins] if kind == "door" else [("door:" + k, b) for k, b in doors]
    cut = [b for _, b in own + other if not F._complete(b, tile)]
    cand = sorted((abs(p[0] - (b[0] + b[2]) / 2) + abs(p[1] - (b[1] + b[3]) / 2), i, j)
                  for i, p in enumerate(points) for j, (_, b) in enumerate(own) if F._inside(p, b))
    used_p, used_b = {}, set()
    for _, i, j in cand:
        if i not in used_p and j not in used_b:
            used_p[i] = j
            used_b.add(j)
    out = []
    for i, p in enumerate(points):
        if i in used_p:
            out.append("ok")
        elif any(F._inside(p, b) for _, b in own):
            out.append("double")
        elif (any(F._inside(p, b) for b in gt["ignore"] + cut)
              or min(p[0], p[1], tile - p[0], tile - p[1]) < F.PRED_EDGE_M):
            out.append("skip")
        else:
            out.append(next((k for k, b in other if F._inside(p, b)), "nothing"))
    return out


def one(tile):
    got = load(tile)
    if got is None:
        return tile, None
    prims, mm, gt = got
    os.environ["DREAMSPACE_CAD_AI"] = "0"
    from cad import confidence
    from cad.converter import CadError
    from cad.detect import detect_file
    from cad.pipeline import inspect_file
    work = os.path.join(F.FPC, "confidence_run", tile)
    os.makedirs(work, exist_ok=True)
    dxf = os.path.join(work, tile + ".dxf")
    F.to_dxf(prims, dxf, mm)
    seen = []
    orig = getattr(one, "orig", None) or confidence.evidence_for
    one.orig = orig

    def spy(openings, scene):
        ev = orig(openings, scene)
        loose = unplaced_swings(openings, scene)
        seen.append((openings, ev, loose, [confidence.evidence({**o, "wall_index": None}, scene, openings) for o in loose]))
        return ev

    confidence.evidence_for = spy
    rows, swings = [], []
    try:
        insp = inspect_file(dxf, work)
        for c in insp["clusters"]:
            seen.clear()
            try:
                det = detect_file(dxf, work, cluster_id=c["id"])
            except CadError:
                continue
            mpu = det["stats"]["units"]["metres_per_unit"]
            at = lambda o: ((o["x"] / mpu + c["bbox"][0]) / 1000.0, (o["y"] / mpu + c["bbox"][1]) / 1000.0)  # noqa: E731
            openings, ev, loose, loose_ev = seen[0]
            rows += [(at(o), e) for o, e in zip(openings, ev)]
            swings += [(at(o), e) for o, e in zip(loose, loose_ev)]
    except CadError:
        pass
    finally:
        confidence.evidence_for = orig
        shutil.rmtree(work, ignore_errors=True)
    out = {"openings": [], "swings": []}
    for kind in ("door", "window"):
        sel = [(p, e) for p, e in rows if e["type"] == kind]
        out["openings"] += [{**e, "at": p, "truth": v} for (p, e), v in zip(sel, verdicts([p for p, _ in sel], kind, gt))]
    found = [p for p, e in rows if e["type"] == "door"]
    left = {**gt, "doors": [(k, b) for k, b in gt["doors"] if not any(F._inside(p, b) for p in found)]}
    taken = {**gt, "ignore": gt["ignore"] + [b for _, b in gt["doors"] if any(F._inside(p, b) for p in found)]}
    out["swings"] = [{**e, "at": p, "truth": v} for (p, e), v in zip(
        swings, verdicts([p for p, _ in swings], "door", {**left, "ignore": taken["ignore"]}))]
    out["doors"] = sum(F._complete(b, gt["tile_m"]) for _, b in gt["doors"])
    out["windows"] = sum(F._complete(b, gt["tile_m"]) for b in gt["windows"])
    return tile, out


def own_plans():
    """The same rows for our own labelled plans, run as the app runs them (AI referee on)."""
    import engines
    from bench_core import Plan, load_labels, match_points, opening_tol
    from cad import confidence
    orig, seen, rows = confidence.evidence_for, [], {}

    def spy(openings, scene):
        seen.append((openings, orig(openings, scene)))
        return seen[-1][1]

    confidence.evidence_for = spy
    for lab in load_labels():
        if lab.get("status") != "reviewed":          # left out of scoring too (see its notes)
            continue
        plan = Plan(lab)
        seen.clear()
        engines._with_ai(True, plan.detect_vector)
        out = []
        for kind in ("door", "window"):
            truth = {k: [(*d["at"], d["w"]) for d in lab.get(k + "s", [])] for k in ("door", "window")}
            sel = [(o, e) for o, e in zip(*seen[0]) if o["type"] == kind]
            pts = [(o["x"] + plan.dx, o["y"] + plan.dy, o["width"]) for o, _ in sel]
            hit = {j for _, j, _ in match_points(truth[kind], pts, opening_tol)[0]}
            other = {j for _, j, _ in match_points(truth["window" if kind == "door" else "door"], pts, opening_tol)[0]}
            wrong = "window" if kind == "door" else "door:other"
            if kind + "s" in lab.get("skip", []):
                continue
            out += [{**e, "at": p[:2], "truth": "ok" if j in hit else wrong if j in other else "nothing"}
                    for j, ((_, e), p) in enumerate(zip(sel, pts))]
        rows[lab["plan"]] = {"openings": out, "swings": [], "doors": len(lab.get("doors", [])),
                             "windows": len(lab.get("windows", [])), "split": lab.get("split", "tune")}
        print(lab["plan"], flush=True)
    return rows


def save(rows, which):
    path = os.path.join(OUT, f"confidence_{which}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rows, f)
    print(path)


def buildings_with_window_layer():
    """A tile is a 10 m crop; the app sees the whole drawing. So: does any tile of the building have one?"""
    from cad.layers import _name_role
    path = os.path.join(OUT, "confidence_buildings.json")
    if not os.path.isfile(path):
        has = set()
        for f in glob.glob(os.path.join(F.SVG_DIR, "*.svg")):
            b = os.path.basename(f).split("-")[0]
            if b not in has:
                with open(f, encoding="utf-8") as fh:
                    names = set(re.findall(r'inkscape:label="([^"]*)"', fh.read()))
                if any(_name_role(n)[0] == "window" for n in names):
                    has.add(b)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(sorted(has), fh)
    with open(path, encoding="utf-8") as fh:
        return set(json.load(fh))


def choose(which, n):
    """Candidate tiles in order, and how many scorable ones to take."""
    if which == "check":
        return shuffled(CHECK_SEED), 300
    if which == "final":
        return shuffled(FINAL_SEED), n or 300
    kept = set()
    for seed in (CHECK_SEED, FINAL_SEED):
        count = 0
        for t in shuffled(seed):
            if count >= 300:
                break
            if load(t) is not None:
                kept.add(t.split("-")[0])
                count += 1
    if which == "fresh":
        with open(os.path.join(OUT, "confidence_practice.json"), encoding="utf-8") as f:
            kept |= {t.split("-")[0] for t in json.load(f)}
        return [t for t in shuffled(FRESH_SEED) if t.split("-")[0] not in kept], n or 300
    return [t for t in shuffled(PRACTICE_SEED) if t.split("-")[0] not in kept], n or 700


def main():
    which = sys.argv[1]
    os.environ["DREAMSPACE_CAD_READER"] = "0"        # its doors get their own score, not these points
    if which == "own":
        return save(own_plans(), which)
    n = int(sys.argv[sys.argv.index("--n") + 1]) if "--n" in sys.argv else 0
    tiles, want = choose(which, n)
    print(f"{which}: {len(tiles)} candidate tiles, taking {want}", flush=True)
    rows = {}
    with multiprocessing.Pool(int(os.environ.get("WORKERS", "4")), maxtasksperchild=60) as pool:
        for t, r in pool.imap(one, tiles):           # in order, so the same tiles every time
            if r is None:
                continue
            rows[t] = r
            if len(rows) % 50 == 0:
                print(len(rows), flush=True)
            if len(rows) >= want:
                pool.terminate()
                break
    save(rows, which)


if __name__ == "__main__":
    main()
