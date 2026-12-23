"""Turns FloorPlanCAD tiles into training data for the line reader: python line_reader_data.py [set ...]
Sets come from benchmark/splits.py. Writes benchmark/.cache/line_reader/<tile>.npz."""
import json
import math
import multiprocessing
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
BENCH = os.path.join(HERE, "..", "benchmark")
sys.path[:0] = [BENCH, os.path.join(HERE, "..", "backend")]
import floorplancad as F                                                  # noqa: E402
from bench_core import CACHE, OUT                                         # noqa: E402
from cad.layers import _name_role                                         # noqa: E402
from cad.linereader import features                                       # noqa: E402

DATA = os.path.join(CACHE, "line_reader")


def truth(sem):
    return 1 if sem == F.WALL else 2 if sem in F.WINDOWS else 3 if sem in F.DOORS else 0


def tile_lines(prims, mm):
    """-> lines (x0, y0, x1, y1, r, turn) in metres, their layer names, what they are, and their primitive"""
    u, out, names, cls, src = mm / 1000.0, [], [], [], []
    for i, p in enumerate(prims):
        if p["kind"] == "line":
            row = (*(v * u for v in p["p"]), 0, 0)
        elif p["kind"] == "arc":
            a, b, r = math.radians(p["a0"]), math.radians(p["a1"]), p["r"] * u
            x, y = p["cx"] * u, p["cy"] * u
            row = (x + r * math.cos(a), y + r * math.sin(a), x + r * math.cos(b), y + r * math.sin(b), r,
                   ((p["a1"] - p["a0"]) % 360) / 360)
        else:
            continue
        out.append(row)
        names.append(p["layer"])
        cls.append(truth(p["sem"]))
        src.append(i)
    return np.array(out, np.float64).reshape(-1, 6), names, np.array(cls, np.int64), src


def make(tile):
    path = os.path.join(DATA, tile + ".npz")
    if os.path.isfile(path):
        return
    prims = F.parse(os.path.join(F.SVG_DIR, tile + ".svg"))
    A, names, y, _ = tile_lines(prims, F.tile_scale(prims))
    if len(A) < 15:
        return
    f = features(A)
    layers, ids = np.unique(names, return_inverse=True)
    np.savez(path, X=f["X"].astype("f2"), NB=f["NB"].astype("u2"), E=f["E"].astype("f2"), ids=ids.reshape(-1).astype("i2"), y=y.astype("i1"),
             L=np.hypot(A[:, 2] - A[:, 0], A[:, 3] - A[:, 1]).astype("f4"),
             roles=np.array([{"wall": 0, "door": 1, "window": 2, "ignore": 3}.get(_name_role(n)[0], 4) for n in layers], "i1"))


if __name__ == "__main__":
    os.makedirs(DATA, exist_ok=True)
    with open(os.path.join(OUT, "splits.json"), encoding="utf-8") as fh:
        splits = json.load(fh)
    todo = [t for k in (sys.argv[1:] or ["train", "tune", "check", "fresh"]) for t in splits[k]]
    with multiprocessing.Pool(int(os.environ.get("WORKERS", "6")), maxtasksperchild=100) as pool:
        for n, _ in enumerate(pool.imap_unordered(make, todo, chunksize=4), 1):
            if n % 500 == 0:
                print(n, "of", len(todo), flush=True)
    print("done", len(todo))
