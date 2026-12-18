"""Why were labelled doors missed? Tally reasons on a development sample of FloorPlanCAD tiles.

usage: python fpc_diagnose.py [--seed 11] [--n 80]
Use a seed other than the ones used to report scores (7 = the first report, 99 = final check).
"""
import collections
import glob
import math
import os
import random
import sys

import floorplancad as F
from bench_core import CACHE
import cad.openings as O


def main():
    arg = lambda k, d: int(sys.argv[sys.argv.index(k) + 1]) if k in sys.argv else d      # noqa: E731
    seed, n = arg("--seed", 11), arg("--n", 80)
    tiles = sorted(os.path.basename(f)[:-4] for f in glob.glob(os.path.join(F.SVG_DIR, "*.svg")))
    random.Random(seed).shuffle(tiles)
    log = []
    orig = O._door_from_arc

    def spy(arc, walls):
        r = orig(arc, walls)
        log.append((arc, r, O._locate(arc[0], arc[1], walls, tol=O.DOOR_HINGE_TOL) is not None))
        return r

    O._door_from_arc = spy
    work = os.path.join(CACHE, "fpc_diag")
    os.makedirs(work, exist_ok=True)
    why = collections.Counter()
    examples = collections.defaultdict(list)
    done = 0
    for t in tiles:
        if done >= n:
            break
        prims = F.parse(os.path.join(F.SVG_DIR, t + ".svg"))
        mm = F.tile_scale(prims)
        gt = F.ground_truth(prims, mm)
        tm = gt["tile_m"]
        if not any(F._complete(b, tm) for _, b in gt["doors"] + [("w", b) for b in gt["windows"]]) or len(gt["wall_segs"]) < 20:
            continue
        dxf = os.path.join(work, t + ".dxf")
        F.to_dxf(prims, dxf, mm)
        log.clear()
        pred = F.detect_tile(dxf, os.path.join(work, "cache"))
        done += 1
        ours = pred["doors"] + pred["windows"]
        for kind, b in gt["doors"]:
            if not F._complete(b, tm) or any(F._inside(p, b) for p in pred["doors"]):
                continue
            as_window = any(F._inside(p, b) for p in pred["windows"])
            # swing arcs drawn inside this door's box (labelled primitives of any kind)
            arcs = [p for p in prims if p["kind"] == "arc" and p["sem"] in F.DOORS and F.inside_box(p, b, mm)]
            quarter = [p for p in arcs if 70 <= (p["a1"] - p["a0"]) % 360 <= 110]
            if as_window:
                reason = f"{kind}: read as a window"
            elif kind == "sliding":
                reason = "sliding: nothing found"
            elif not quarter:
                reason = f"{kind}: no quarter-circle swing in the drawing"
            else:
                u = F.MM_PER_UNIT / 1000.0
                tried = [(a, r, hinge) for a, r, hinge in log if any(
                    b[0] - .3 <= a[0] <= b[2] + .3 and b[1] - .3 <= a[1] <= b[3] + .3 for _ in [0])]
                if not tried:
                    reason = f"{kind}: swing arc never reached the door rule (layer or size filter)"
                elif all(not hinge for _, _, hinge in tried):
                    reason = f"{kind}: swing found, but no wall at its hinge"
                elif all(r is None for _, r, _ in tried):
                    reason = f"{kind}: swing found, door rule rejected it"
                else:
                    reason = f"{kind}: door placed, but outside the labelled box"
            why[reason] += 1
            if len(examples[reason]) < 3:
                examples[reason].append(t)
    print(f"{done} tiles, seed {seed}; missed labelled doors by reason:")
    for r, c in why.most_common():
        print(f"  {c:>4}  {r}   e.g. {examples[r]}")


if __name__ == "__main__":
    main()
