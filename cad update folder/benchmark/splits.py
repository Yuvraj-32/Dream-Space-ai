"""Which FloorPlanCAD tiles may teach, and which may only test.

usage: python splits.py       writes out/splits.json

The dataset repeats drawings under other building numbers (1215-0007 and 0969-0007 are the same plan), so
keeping buildings apart is not enough. Tiles that share most of their line lengths count as one drawing here,
and a drawing with a tile in a test set never teaches.
train   the line reader learns from these
tune    used to choose settings
check, fresh, final   as in confidence_data.py; "copy" lists the check and fresh tiles with a copy in practice
"""
import collections
import glob
import json
import multiprocessing
import os
import random

import numpy as np
from scipy.sparse import csr_matrix

import floorplancad as F
from bench_core import OUT
from confidence_data import FINAL_SEED, shuffled

SAME = 0.6             # share of line lengths two tiles have in common
PATH = os.path.join(OUT, "splits.json")


def building_of(tile):
    return tile.split("-")[0]


def look(tile):
    """(tile, line lengths in cm, worth scoring?)"""
    prims = F.parse(os.path.join(F.SVG_DIR, tile + ".svg"))
    mm = F.tile_scale(prims)
    gt = F.ground_truth(prims, mm)
    boxes = [b for _, b in gt["doors"]] + gt["windows"]
    n = [int(round(np.hypot(p["p"][2] - p["p"][0], p["p"][3] - p["p"][1]) * mm / 10)) for p in prims if p["kind"] == "line"]
    return tile, sorted(v for v in n if v > 10), any(F._complete(b, gt["tile_m"]) for b in boxes) and len(gt["wall_segs"]) >= 20


def copies(sizes):
    """Pairs of tiles that show the same drawing."""
    names, rows, cols, vocab = list(sizes), [], [], {}
    for i, t in enumerate(names):
        seen = collections.Counter()
        for v in sizes[t]:
            seen[v] += 1
            rows.append(i)
            cols.append(vocab.setdefault((v, seen[v]), len(vocab)))
    X = csr_matrix((np.ones(len(rows), np.float32), (rows, cols)), (len(names), len(vocab)))
    n, out = np.maximum(np.array([len(sizes[t]) for t in names], np.float32), 1), []
    for a in range(0, len(names), 400):
        both = (X[a:a + 400] @ X.T).toarray()
        i, j = np.where(both >= SAME * np.maximum(n[a:a + 400, None], n[None]))
        out += [(names[a + p], names[q]) for p, q in zip(i, j) if a + p < q and min(n[a + p], n[q]) >= 25]
    return out


def main():
    tiles = sorted(os.path.basename(f)[:-4] for f in glob.glob(os.path.join(F.SVG_DIR, "*.svg")))
    with multiprocessing.Pool(int(os.environ.get("WORKERS", "6"))) as pool:
        seen = pool.map(look, tiles, chunksize=20)
    scorable = {t for t, _, ok in seen if ok}
    near = collections.defaultdict(set)
    for a, b in copies({t: v for t, v, _ in seen}):
        if building_of(a) != building_of(b):
            near[a].add(b)
            near[b].add(a)
    out = {}
    for name in ("check", "fresh", "practice"):
        with open(os.path.join(OUT, f"confidence_{name}.json"), encoding="utf-8") as f:
            out[name] = list(json.load(f))
    out["final"] = [t for t in shuffled(FINAL_SEED) if t in scorable][:300]
    practice = {building_of(t) for t in out.pop("practice")}
    shut = {building_of(t) for v in out.values() for t in v}
    tested = {t for t in tiles if building_of(t) in shut}
    free = [t for t in tiles if t not in tested and not near[t] & tested]
    held = set(tested)
    left = sorted({building_of(t) for t in free} - shut)
    random.Random(5).shuffle(left)
    out["tune"] = [t for t in free if building_of(t) in set(left[:40])]
    held |= set(out["tune"])
    teach = set(left[40:])
    out["train"] = [t for t in free if building_of(t) in teach and not near[t] & held]
    out["copy"] = [t for k in ("check", "fresh") for t in out[k] if any(building_of(c) in practice for c in near[t])]
    with open(PATH, "w", encoding="utf-8") as f:
        json.dump(out, f)
    print({k: (len(v), "tiles", len({building_of(t) for t in v}), "buildings") for k, v in out.items()})


if __name__ == "__main__":
    main()
