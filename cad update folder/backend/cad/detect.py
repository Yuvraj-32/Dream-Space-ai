"""CAD detection: one drawing of an inspected file -> walls, doors/windows, rooms.

Output is the same JSON schema as detector.detect_floor_plan / ml_detector
(pixel space, so the 2D editor and 3D scene work unchanged), plus exact
real-world measurements, and a preview PNG drawn in that exact pixel space to
serve as the editor's background image.
"""
import hashlib
import json
import logging
import math
import os
import pickle
import sys
import time

from . import ai_assist, confidence, curves, linereader
from .converter import CadError
from .layers import ROLES, _name_role
from .loader import NAME_TO_M
from .doorways import find_doorways, place_doorways
from .gaps import bridge_windows
from .furniture import drop_rows, furniture_lines
from .glazing import windows_in_walls
from .leaves import drop_door_leaves, drop_leaf_walls, open_leaf_ends
from .lifts import is_box, lift_doors
from .openings import attach_indices, find_openings, is_door_name, is_window_name
from .pipeline import INSPECT_VERSION, inspect_file, session_dir
from .readerdoors import add_doors
from .readerwindows import add_windows
from .render import render_preview
from .rooms import find_rooms, name_stair_rooms
from .sliding import place_sliding
from .swings import place_swings
from .thickness import redraw
from .tidy import tidy_walls
from .walls import build_walls, extend_to_junctions
from .windowsigns import Lines, in_outside_wall, place_windows, sash_swings, sash_windows, window_units

log = logging.getLogger(__name__)

TARGET_LONG_PX = 2000
MARGIN_M = 1.0
READER_MAX_LINES = 60000      # a bigger drawing would take the line reader too long


class PlanNotChosen(CadError):
    status = 422


def _load_state(src_path, cache_root):
    insp = inspect_file(src_path, cache_root)
    path = os.path.join(session_dir(cache_root, insp["session_id"]), "state.pkl")
    if os.path.isfile(path):
        try:
            with open(path, "rb") as f:
                state = pickle.load(f)
        except (OSError, EOFError, pickle.UnpicklingError, ValueError):
            state = {}                     # damaged cache: rebuild it below
        if state.get("inspect_version") == INSPECT_VERSION:
            return insp, state
    insp = inspect_file(src_path, cache_root, use_cache=False)
    path = os.path.join(session_dir(cache_root, insp["session_id"]), "state.pkl")
    with open(path, "rb") as f:
        return insp, pickle.load(f)


def detect_file(src_path, cache_root, cluster_id=None, layer_roles=None, units_name=None):
    """`cluster_id`: which drawing (default: the suggested floor plan).
    `layer_roles`: {layer: role} overrides of the suggested roles.
    `units_name`: "mm"/"cm"/"m"/"in"/"ft" override of the detected units."""
    t_start = time.time()
    insp, state = _load_state(src_path, cache_root)
    clusters = {c["id"]: c for c in insp["clusters"]}
    if cluster_id is None:
        cluster_id = next((c["id"] for c in insp["clusters"] if c["suggested"]), None)
        if cluster_id is None:
            raise PlanNotChosen("No drawing in this file was confidently identified as a floor plan; "
                                "choose one in the review step.")
    if cluster_id not in clusters:
        raise PlanNotChosen(f"Unknown drawing '{cluster_id}'.")
    cluster = clusters[cluster_id]

    roles = {l["name"]: l["suggested_role"] for l in insp["layers"]}
    for name, role in (layer_roles or {}).items():
        if role not in ROLES:
            raise CadError(f"Unknown role '{role}' for layer '{name}'. Use one of: {', '.join(ROLES)}.")
        roles[name] = role
    if units_name:
        if units_name not in NAME_TO_M:
            raise CadError(f"Unknown unit '{units_name}'. Use one of: {', '.join(NAME_TO_M)}.")
        mpu = NAME_TO_M[units_name]
    else:
        mpu = insp["units"]["metres_per_unit"]

    records, inserts = state["records"], state["inserts"]
    members = state["members"][cluster_id]
    x0, y0, x1, y1 = cluster["bbox"]
    W_m, H_m = (x1 - x0) * mpu, (y1 - y0) * mpu

    def to_m(x, y):
        return ((x - x0) * mpu, (y - y0) * mpu)

    def seg_m(s):
        return (*to_m(s[0], s[1]), *to_m(s[2], s[3]))

    def arc_m(a):
        return (*to_m(a[0], a[1]), a[2] * mpu, a[3], *to_m(a[4], a[5]), *to_m(a[6], a[7]))

    # Door / window symbols (blocks). Their lines must not be read as walls.
    member_set = set(members)
    door_blocks, window_blocks, in_symbol = [], [], set()
    symbol_kind = {}                       # record index -> "door" / "window" (evidence for confidence.py)
    for ins in inserts:
        role = roles.get(ins.layer)
        kind = ("door" if is_door_name(ins.name) or role == "door"
                else "window" if is_window_name(ins.name) or role == "window" else None)
        if kind is None:
            continue
        idxs = [i for i in range(ins.start, ins.end) if i in member_set and i not in in_symbol]
        if not idxs:
            continue
        in_symbol.update(idxs)
        symbol_kind.update((i, kind) for i in idxs)
        pts = [to_m(*p) for i in idxs for p in ((records[i].bbox[0], records[i].bbox[1]),
                                                   (records[i].bbox[2], records[i].bbox[3]))]
        arcs = [arc_m(records[i].arc) for i in idxs if records[i].arc]
        (door_blocks if kind == "door" else window_blocks).append({"arcs": arcs, "points": pts})

    furniture = furniture_lines(records, members, inserts, in_symbol, mpu)
    wall_segs, wall_arcs, window_segs, loose_arcs, texts, names = [], [], [], [], [], []
    all_segs = []  # every straight line, any layer: evidence for window gaps
    opening_segs = []  # lines on a door or window layer
    symbol_segs = []  # lines inside door/window symbols: not wall/window evidence, but they show leaves
    named_window_segs, named_window_arcs = [], []  # on a window layer or in a window symbol (windowsigns.py)
    doors_apart = bool(door_blocks)                # doors have a layer or symbol of their own
    for i in members:
        r = records[i]
        if r.text:
            texts.append((*to_m(*r.center), r.text))
            names.append((*to_m(*(r.middle or r.center)), r.text))
        if i in in_symbol:
            if r.segs and r.kind != "ARC":
                symbol_segs.extend(seg_m(sg) for sg in r.segs)
                if symbol_kind[i] == "window":
                    named_window_segs.extend(seg_m(sg) for sg in r.segs)
            continue
        if r.segs and r.kind != "ARC":
            all_segs.extend(seg_m(sg) for sg in r.segs)
        role = roles.get(r.layer, "ignore")
        if r.arc:
            loose_arcs.append(arc_m(r.arc))  # openings.py checks it really swings from a wall
            if role == "window":
                named_window_arcs.append(loose_arcs[-1])
        if not r.segs:
            continue
        doors_apart = doors_apart or role == "door"
        if role in ("door", "window") and r.kind != "ARC":
            opening_segs.extend(seg_m(s) for s in r.segs)
            if role == "window":
                named_window_segs.extend(seg_m(s) for s in r.segs)
        if role == "wall" and i not in furniture:
            if r.kind == "ARC":
                wall_arcs.append(arc_m(r.arc))
            else:
                wall_segs.extend(seg_m(s) for s in r.segs)
        elif role == "window":
            window_segs.extend(seg_m(s) for s in r.segs)

    # Leaf lines show which end of each swing is the OPEN leaf; the other end is the doorway.
    all_arcs = loose_arcs + [a for blk in door_blocks for a in blk["arcs"]]
    hints = open_leaf_ends(all_segs + symbol_segs, all_arcs)
    hint_of = {id(a): h for a, h in zip(all_arcs, hints)}
    loose_arcs = [a + (hint_of[id(a)],) if hint_of[id(a)] is not None else a for a in loose_arcs]
    for blk in door_blocks:
        blk["arcs"] = [a + (hint_of[id(a)],) if hint_of[id(a)] is not None else a for a in blk["arcs"]]
    # Door leaf lines (hinge -> arc end, one radius long) are not wall faces.
    door_arcs = [a[:8] for a in loose_arcs] + [a[:8] for blk in door_blocks for a in blk["arcs"]]
    wall_segs, leaves_dropped = drop_door_leaves(drop_rows(wall_segs), door_arcs)
    # Curved walls are read first and kept apart: the straight-wall rules would break them up.
    faces = curves.collect(records, [i for i in members if i not in furniture], roles, symbol_kind, to_m, mpu)
    bends = curves.find_curves(faces)
    walls, wall_info = build_walls(curves.unused_segments(wall_segs, faces), curves.unused_arcs(wall_arcs, faces))
    drawn = wall_info.pop("pieces")
    walls, leaf_walls = drop_leaf_walls(walls, door_arcs)
    # A window's open sashes swing like doors: their arcs are left out of every door rule below.
    drawn_lines = Lines(all_segs + symbol_segs)
    sashes = sash_swings(loose_arcs, named_window_arcs, drawn_lines, walls, doors_apart)
    loose_arcs = [a for a in loose_arcs if a[:8] not in sashes]
    all_arcs = [a for a in all_arcs if a[:8] not in sashes]
    door_arcs = [a for a in door_arcs if a[:8] not in sashes]
    bends = curves.drop_loose(bends, walls)
    bends = curves.add_single(bends, walls, faces, wall_info["mode"] == "single_line")
    walls = curves.connect(bends, walls, extend_to_junctions)
    bends, panels, curve_swings = curves.cut_openings(
        bends, walls, faces, loose_arcs + [a for blk in door_blocks for a in blk["arcs"]])
    in_gaps, gap_swings = curves.fill_gaps(bends, walls, faces, [a for a in door_arcs if a not in curve_swings])
    panels, curve_swings = panels + in_gaps, curve_swings + gap_swings
    curved, curve_of, curved_openings = curves.pieces(bends, panels)
    wall_info["curved_walls"], wall_info["curved_pieces"] = len(bends), len(curved)
    # Openings standing in a curved wall are done: not to be read again.
    loose_arcs = [a for a in loose_arcs if a[:8] not in curve_swings]
    door_blocks = [blk for blk in door_blocks if not any(a[:8] in curve_swings for a in blk["arcs"])]
    window_segs = curves.unused_segments(window_segs, faces, "window")
    window_blocks = [blk for blk in window_blocks if not curves.on_panel(blk["points"], panels)]
    wall_info["door_leaf_lines_removed"] = leaves_dropped
    wall_info["door_leaf_walls_removed"] = leaf_walls
    raw_walls = list(walls)
    walls, openings = find_openings(walls, loose_arcs, door_blocks, window_blocks, window_segs)
    openings = openings + curved_openings
    doorways = find_doorways(walls, openings, all_segs + symbol_segs)
    # Windows drawn as plain lines (any layer) leave gaps in the walls: bridge them.
    walls, gap_windows = bridge_windows(walls, all_segs, [(o["x"], o["y"]) for o in openings],
                                        sum(1 for o in openings if o["type"] == "window"))
    openings = openings + gap_windows
    # Doors drawn half open, or with small leaves: no quarter circle for find_openings to read.
    walls, openings, _ = place_swings(walls, openings, raw_walls, [a for a in all_arcs if a[:8] not in curve_swings],
                                      all_segs + symbol_segs,
                                      opening_segs + symbol_segs)
    sliding_windows = []

    def which_are_windows(units, found):
        outside = [o for o in found if in_outside_wall(o, walls)]
        numbers = window_units(units, named_window_segs, drawn_lines, outside, doors_apart)
        sliding_windows.extend(units[i] for i in numbers)
        return numbers

    walls, openings, sliding = place_sliding(walls, openings, raw_walls, all_segs + symbol_segs, opening_segs, which_are_windows)
    walls, openings = place_windows(sliding_windows + sash_windows(list(sashes.values())), walls, openings)
    # Doors and windows none of these rules could read: a small trained network looks at every line (linereader.py).
    walls, openings, read_doors, read_windows = _read_openings(records, members, layer_roles or {}, seg_m, arc_m, walls, openings)
    openings = windows_in_walls(walls, openings, wall_segs + opening_segs)     # after the reader, which also joins doubled walls
    lift_doors([(*to_m(*records[i].bbox[:2]), *to_m(*records[i].bbox[2:])) for i in members if is_box(records[i])],
               walls, openings, lambda o: in_outside_wall(o, walls))
    # No door drawn in any way: the sheet leaves them out, and its plain gaps are the doorways.
    walls, openings, _ = place_doorways(doorways, walls, openings)
    # fixtures/stair blobs/stubs out, open corners closed
    walls, tidy_stats = tidy_walls(walls, openings, curved)
    curve_of = [None] * len(walls) + curve_of
    straight = len(walls)
    walls, raw_walls = list(walls) + curved, raw_walls + curved

    ppm = TARGET_LONG_PX / (max(W_m, H_m) + 2 * MARGIN_M)
    img_w = int(math.ceil((W_m + 2 * MARGIN_M) * ppm))
    img_h = int(math.ceil((H_m + 2 * MARGIN_M) * ppm))
    preview_name = _preview_name(cluster_id, roles, mpu, cluster["bbox"])
    sdir = session_dir(cache_root, insp["session_id"])

    # Image-AI door referee (ai_assist.py): settles which of each swing's two exact
    # doorways is the real one where the rules and the model disagree.
    ai_det, ai_stats = None, {"used": False}
    if ai_assist.enabled():
        _backend_on_path()
        stem = os.path.join(sdir, "ai_" + preview_name[len("preview_"):-len(".png")])
        if not os.path.isfile(stem + ".json"):
            ai_assist.render_linework(records, members, x0, y1, ppm * mpu, MARGIN_M * ppm, img_w, img_h,
                                      stem + ".png")
        ai_det = ai_assist.image_ai(stem + ".png", stem + ".json")
        if ai_det is not None:
            ai_doors = [(o["x"] / ppm - MARGIN_M, H_m + MARGIN_M - o["y"] / ppm)
                        for o in ai_det["openings"] if o["type"] == "door"]
            sure = [bool(o.get("sliding") or o.get("part_swing") or "doorway" in o or "reader" in o or "curved" in o) for o in openings]
            settled = [o for o, s in zip(openings, sure) if s]             # their doorway is certain: not moved
            rest = [o for o, s in zip(openings, sure) if not s]
            openings, moved = ai_assist.referee_doors(rest, door_arcs, ai_doors)
            openings = openings + settled
            ai_stats = {"used": True, "doors_moved": moved, "model_seconds": ai_det.get("seconds")}
        else:
            ai_stats = {"used": False, "reason": "image model not available"}

    openings = attach_indices(walls, openings)
    # The rules above were tuned on the thickness that joining gives; rooms and 3D get the drawn one.
    joined, walls = walls, redraw(walls[:straight], drawn, openings) + walls[straight:]
    rooms = find_rooms(walls, names, W_m, H_m, openings, all_segs)
    name_stair_rooms(rooms, all_segs)
    scene = _scene(records, members, roles, symbol_kind, seg_m, arc_m, raw_walls, joined, rooms, texts)
    possible = []                          # too unlikely to put in the plan: offered as suggestions
    for o, e in zip(openings, confidence.evidence_for(openings, scene)):
        o.update(confidence.reader_score(o["reader"], o["type"]) if "reader" in o else
                 curves.score(o) if "curved" in o else confidence.score(e))
        if o["confidence_level"] == "low":
            possible.append(o)
    openings = [o for o in openings if o["confidence_level"] != "low"]

    def px(x, y):
        return (int(round((x + MARGIN_M) * ppm)), int(round((H_m + MARGIN_M - y) * ppm)))

    preview_path = os.path.join(sdir, preview_name)
    if not os.path.isfile(preview_path):
        render_preview(records, members, roles, preview_path, img_w, img_h,
                       x0, y1, ppm * mpu, MARGIN_M * ppm, MARGIN_M * ppm)

    result = _to_schema(walls, openings, rooms, px, ppm, img_w, img_h)
    for w, n in zip(result["walls"], curve_of):
        if n is not None:
            w["curve"] = n                 # pieces with the same number are one curved wall
    result["possible_openings"] = _openings_schema(possible, px, ppm, "possible")
    if not rooms and ai_det is not None and len(ai_det["rooms"]) >= ai_assist.FALLBACK_MIN_ROOMS:
        # Last resort: the rules found no rooms at all (unusual layers or drawing style);
        # the image model's result is in this same pixel space, so it can stand in.
        result = {k: ai_det[k] for k in ("image_size", "walls", "rooms", "openings", "door_arcs")}
        result["possible_openings"] = []
        ai_stats["fallback"] = True
    ft_per_px = 1.0 / (ppm * 0.3048)
    result["stats"] = {
        "engine": "cad_vector",
        "method": wall_info["mode"],
        "cluster_id": cluster_id,
        "image_size": {"width": img_w, "height": img_h},
        "walls_final": len(result["walls"]),
        "rooms_detected": len(result["rooms"]),
        "openings_detected": len(result["openings"]),
        "doors": sum(1 for o in result["openings"] if o["type"] == "door"),
        "sliding_doors": sum(1 for o in result["openings"] if o.get("door_style") == "sliding"),
        "windows": sum(1 for o in result["openings"] if o["type"] == "window"),
        "openings_to_check": sum(1 for o in result["openings"] if o.get("confidence_level") == "medium"),
        "openings_suggested": len(result["possible_openings"]),
        "doors_from_line_reader": read_doors,
        "windows_from_line_reader": read_windows,
        "wall_pairing": wall_info,
        "tidy": tidy_stats,
        "units": {"name": units_name or insp["units"]["name"], "metres_per_unit": mpu},
        "scale_ft_per_px": round(ft_per_px, 6),
        "label_dim_check": _label_check(result["rooms"]),
        "ai_assist": ai_stats,
        "seconds": round(time.time() - t_start, 2),
    }
    result["measurements"] = {
        "scale_ft_per_px": round(ft_per_px, 6),
        "building_ft": [round(W_m / 0.3048, 1), round(H_m / 0.3048, 1)],
        "dimension_labels_read": [r["label"] for r in result["rooms"] if r.get("label")],
    }
    result["source"] = "cad"
    result["session_id"] = insp["session_id"]
    result["preview_file"] = preview_name
    return result


def _read_openings(records, members, chosen_roles, seg_m, arc_m, walls, openings):
    """Doors and windows only the line reader sees, added where nothing was found, and how many of each.
    DREAMSPACE_CAD_READER=0 turns it off. Layers the user set to "ignore" are not read, and a plan without
    walls gets none."""
    if os.environ.get("DREAMSPACE_CAD_READER", "1") == "0" or not walls or not linereader.available():
        return walls, openings, 0, 0
    rows, layers, arcs = [], [], {}
    for i in members:
        r = records[i]
        if r.text or r.kind == "HATCH" or chosen_roles.get(r.layer) == "ignore":
            continue
        if r.arc:
            a = arc_m(r.arc)
            arcs[len(rows)] = a
            rows.append((*a[4:8], a[2], a[3] / 360.0))
            layers.append(r.layer)
        elif r.segs:
            for s in map(seg_m, r.segs):
                if math.hypot(s[2] - s[0], s[3] - s[1]) > 0.005:
                    rows.append((*s, 0.0, 0.0))
                    layers.append(r.layer)
    if len(rows) > READER_MAX_LINES:
        return walls, openings, 0, 0
    names = {n: k for k, n in enumerate(dict.fromkeys(layers))}
    role = {n: chosen_roles.get(n) or _name_role(n)[0] for n in names}     # as in training: by name only
    try:
        p = linereader.read(rows, [names[n] for n in layers], [role[n] for n in layers])
        straight = [i for i in range(len(rows)) if i not in arcs]
        new_walls, new, doors = add_doors(walls, openings, [(*rows[i][:4], float(p[i, 1]), float(p[i, 3])) for i in straight],
                                          [(a, float(p[i, 3])) for i, a in arcs.items()])
        new_walls, new, windows = add_windows(new_walls, new, [(*rows[i][:4], float(p[i, 2])) for i in straight])
        return new_walls, new, doors, windows
    except Exception:                     # an extra: the plan must still open without it
        log.exception("line reader failed, using the rules alone")
        return walls, openings, 0, 0


def _scene(records, members, roles, symbol_kind, seg_m, arc_m, raw_walls, walls, rooms, texts):
    """The drawing around the openings, with where each line comes from (confidence.py)."""
    lines, arcs = [], []
    for i in members:
        r = records[i]
        if r.text or r.kind == "HATCH":
            continue
        role = symbol_kind.get(i) or roles.get(r.layer)
        source = role if role in ("wall", "door", "window") else "other"
        if r.arc:
            arcs.append((r.arc, source))
        elif r.segs:
            lines.extend((*seg_m(sg), source) for sg in r.segs)
    arcs = [arc_m(a) + (source,) for a, source in arcs]
    ends = open_leaf_ends([s[:4] for s in lines], arcs)
    return confidence.Scene(lines, [a + (e,) for a, e in zip(arcs, ends)], raw_walls, walls, rooms, texts)


def _preview_name(cluster_id, roles, mpu, bbox):
    # the bbox is part of the key: cluster ids can point at different drawings after a re-inspect
    key = json.dumps([sorted(roles.items()), mpu, [round(v, 1) for v in bbox]]).encode()
    return f"preview_{cluster_id}_{hashlib.sha1(key).hexdigest()[:10]}.png"


def _backend_on_path():
    """The image pipeline's modules (detector, ml_detector) live in backend/."""
    backend = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "backend")
    if backend not in sys.path:
        sys.path.insert(0, backend)


def _openings_schema(openings, px, ppm, prefix):
    out_openings = []
    for i, o in enumerate(openings):
        x, y = px(o["x"], o["y"])
        out_openings.append({
            "id": f"{prefix}_{i}",
            "wall_id": f"wall_{o['wall_index']}",
            "x": x, "y": y,
            "width_px": round(o["width"] * ppm, 1),
            "width_m": round(o["width"], 3),
            "type": o["type"],
            "confidence": o["confidence"],             # confidence.py: 0..1, high | medium | low, and why
            "confidence_level": o["confidence_level"],
            "reasons": o["reasons"],
            **({"maybe": o["maybe"]} if "maybe" in o else {}),
        })
        # Door geometry for 3D (image px): hinge = swing centre, leaf_end = the leaf's tip when
        # open (which side it opens to), leaves = 2 for a double door. Absent when not known.
        if o["type"] == "door":
            if o.get("chord"):
                out_openings[-1]["hinge"] = list(px(o["chord"][0], o["chord"][1]))
            if o.get("leaf_end"):
                out_openings[-1]["leaf_end"] = list(px(*o["leaf_end"]))
            out_openings[-1]["leaves"] = o.get("leaves", 1)
            if o.get("sliding"):
                out_openings[-1].update(door_style="sliding", leaves=max(2, o["panels"]))
    return out_openings


def _to_schema(walls, openings, rooms, px, ppm, img_w, img_h):
    _backend_on_path()
    from detector import _angle_deg, _classify_wall_types, _len

    lines = [(*px(w[0], w[1]), *px(w[2], w[3])) for w in walls]
    thick = [max(1.0, w[4] * ppm) for w in walls]
    _, wall_types = _classify_wall_types(lines, thick) if lines else ([], [])
    out_walls = []
    for i, (l, w) in enumerate(zip(lines, walls)):
        out_walls.append({
            "id": f"wall_{i}",
            "x1": l[0], "y1": l[1], "x2": l[2], "y2": l[3],
            "length": round(_len(*l), 1),
            "angle": round(_angle_deg(*l), 1),
            "wall_type": wall_types[i] if i < len(wall_types) else "partition",
            "thickness": round(thick[i], 2),
            "thickness_m": round(w[4], 3),
            "length_ft": round(math.hypot(w[2] - w[0], w[3] - w[1]) / 0.3048, 2),
        })
    out_openings = _openings_schema(openings, px, ppm, "opening")
    out_rooms = []
    for i, r in enumerate(rooms):
        bx, by, bw, bh = r["bbox_m"]
        tl = px(bx, by + bh)
        cx, cy = px(*r["centroid_m"])
        room = {
            "id": f"room_{i}",
            "type": r["type"],
            "label": r["label"],
            "area": round(r["area_m2"] * ppm * ppm, 1),
            "bbox": {"x": tl[0], "y": tl[1], "w": int(round(bw * ppm)), "h": int(round(bh * ppm))},
            "centroid": {"x": cx, "y": cy},
            "polygon": [list(px(*p)) for p in r["polygon_m"]],
            "computed_dim_ft": [round(bw / 0.3048, 1), round(bh / 0.3048, 1)],
            "area_sqft": round(r["area_m2"] * 10.7639, 1),
        }
        if r["label_dim_ft"]:
            room["label_dim"] = r["label"]
            room["label_dim_ft"] = r["label_dim_ft"]
        out_rooms.append(room)
    return {"image_size": {"width": img_w, "height": img_h}, "walls": out_walls,
            "rooms": out_rooms, "openings": out_openings, "door_arcs": []}


def _label_check(rooms):
    """Compare each labelled room size (e.g. 12'-3" x 14'-0") with the size measured from the walls."""
    errors = []
    for r in rooms:
        if r.get("label_dim_ft"):
            lab = sorted(r["label_dim_ft"])
            got = sorted(r["computed_dim_ft"])
            errors.append(max(abs(g - l) / l for g, l in zip(got, lab) if l > 0) * 100.0)
    if not errors:
        return {"rooms_checked": 0}
    errors.sort()
    return {"rooms_checked": len(errors), "median_error_pct": round(errors[len(errors) // 2], 1),
            "max_error_pct": round(errors[-1], 1)}
