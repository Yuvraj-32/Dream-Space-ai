"""Turns FloorPlanCAD tiles into training data for the line reader: python line_reader_data.py [set ...]
Sets come from benchmark/splits.py. Writes benchmark/.cache/line_reader/<tile>.npz.
The set "own" is our own drawn plans, synthetic/plans_1000 (own_<plan>.npz)."""
import glob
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
OWN = os.path.join(HERE, "synthetic", "plans_1000")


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


def plan_lines(dxf, metres, answers):
    """The same for a DXF, line by line as detect.py's _read_openings gives them; answers: {handle: what it is}."""
    from cad.loader import flatten, load_doc
    doc = load_doc(dxf)[0]
    top = [answers.get(e.dxf.handle) for e in doc.modelspace()]
    out, names, cls = [], [], []
    for r in flatten(doc, metres)[0]:
        if r.text or r.kind == "HATCH":
            continue
        if r.arc:
            rows = [(*(v * metres for v in r.arc[4:8]), r.arc[2] * metres, r.arc[3] / 360)]
        else:
            rows = [(*(v * metres for v in s), 0, 0) for s in r.segs or () if math.hypot(s[2] - s[0], s[3] - s[1]) * metres > .005]
        out += rows
        names += [r.layer] * len(rows)
        cls += [{"wall": 1, "window": 2, "door": 3}.get(top[r.top], 0)] * len(rows)
    return np.array(out, np.float64).reshape(-1, 6), names, np.array(cls, np.int64)


def make_own(path):
    from cad.loader import NAME_TO_M
    out = os.path.join(DATA, "own_" + os.path.basename(path)[:-5] + ".npz")
    if not os.path.isfile(out):
        with open(path, encoding="utf-8") as fh:
            label = json.load(fh)
        save(out, *plan_lines(path[:-5] + ".dxf", NAME_TO_M[label["units"]], label["lines"]))


def make(tile):
    if tile.endswith(".json"):
        return make_own(tile)
    path = os.path.join(DATA, tile + ".npz")
    if os.path.isfile(path):
        return
    prims = F.parse(os.path.join(F.SVG_DIR, tile + ".svg"))
    A, names, y, _ = tile_lines(prims, F.tile_scale(prims))
    if len(A) >= 15:
        save(path, A, names, y)


def save(path, A, names, y):
    f = features(A)
    layers, ids = np.unique(names, return_inverse=True)
    np.savez(path, X=f["X"].astype("f2"), NB=f["NB"].astype("u2"), E=f["E"].astype("f2"), ids=ids.reshape(-1).astype("i2"), y=y.astype("i1"),
             L=np.hypot(A[:, 2] - A[:, 0], A[:, 3] - A[:, 1]).astype("f4"),
             roles=np.array([{"wall": 0, "door": 1, "window": 2, "ignore": 3}.get(_name_role(n)[0], 4) for n in layers], "i1"))


if __name__ == "__main__":
    os.makedirs(DATA, exist_ok=True)
    with open(os.path.join(OUT, "splits.json"), encoding="utf-8") as fh:
        splits = json.load(fh)
    splits["own"] = sorted(glob.glob(os.path.join(OWN, "*.json")))
    todo = [t for k in (sys.argv[1:] or ["train", "tune", "check", "fresh", "own"]) for t in splits[k]]
    with multiprocessing.Pool(int(os.environ.get("WORKERS", "6")), maxtasksperchild=100) as pool:
        for n, _ in enumerate(pool.imap_unordered(make, todo, chunksize=4), 1):
            if n % 500 == 0:
                print(n, "of", len(todo), flush=True)
    print("done", len(todo))
