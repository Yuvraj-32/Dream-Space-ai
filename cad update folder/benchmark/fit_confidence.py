"""Set and test the points in backend/cad/confidence.py.

usage: python fit_confidence.py fit      from out/confidence_practice.json + confidence_own.json; prints the tables to paste
       python fit_confidence.py test     how the pasted scores do on the practice, check and own sets (and final, if made)
"""
import json
import math
import os
import sys

import numpy as np

from bench_core import OUT
from cad import confidence as C
from confidence_data import buildings_with_window_layer

RIDGE = 2.0
OWN_WEIGHT = 5.0         # one opening of our own plans counts as five practice ones: closer to what users upload


def rows(which, kind):
    """[(evidence, truth, building)] for one kind, without the ones the labels can't judge."""
    path = os.path.join(OUT, f"confidence_{which}.json")
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    with_layer, shared = buildings_with_window_layer(), set()
    for t, r in data.items():              # what the whole drawing would show (tiles are crops)
        if any(o["type"] == "door" and o["swing_source"] == "window" for o in r["openings"] + r["swings"]):
            shared.add(t.split("-")[0])
    return [({**o, "plan_windows": o["plan_windows"] or b in with_layer, "shared_layer": b in shared}, o["truth"], b)
            for t, r in data.items() for b in [t.split("-")[0]] for o in r["openings"]
            if o["type"] == kind and o["truth"] not in ("skip", "double")]


def logistic(X, y, w=None):
    """Ridge logistic regression (first column = constant, not shrunk) by Newton steps."""
    w = np.ones(len(y)) if w is None else w
    b = np.zeros(X.shape[1])
    R = np.eye(X.shape[1]) * RIDGE
    R[0, 0] = 1e-6
    for _ in range(50):
        p = 1 / (1 + np.exp(-X @ b))
        g = X.T @ (w * (p - y)) + R @ b
        step = np.linalg.solve((X * (w * p * (1 - p))[:, None]).T @ X + R, g)
        b -= step
        if abs(step).max() < 1e-8:
            break
    return b


def matrix(data, checks):
    return np.array([[1.0] + [float(c(e)) for c in (v[0] for v in checks.values())] for e, *_ in data])


def table(data, checks, y, w):
    b = logistic(matrix(data, checks), y, w)
    return {"base": round(float(b[0]), 2), **{k: round(float(v), 2) for k, v in zip(checks, b[1:])}}


def fit():
    for name, kind, checks, want in (("DOOR_POINTS", "door", C.DOOR_CHECKS, False),
                                     ("SLIDING_POINTS", "door", C.SLIDING_CHECKS, True),
                                     ("SHARED_POINTS", "window", C.WINDOW_CHECKS, "shared"),
                                     ("SEPARATE_POINTS", "window", C.SEPARATE_WINDOW_CHECKS, "separate"),
                                     ("PLAIN_POINTS", "window", C.PLAIN_WINDOW_CHECKS, "plain"),
                                     ("REALLY_DOOR_POINTS", "window", C.WINDOW_CHECKS, None)):
        ours = rows("own", kind)
        data = [d for d in rows("practice", kind) + ours if want is None
                or (d[0]["sliding"] if kind == "door" else C.style(d[0])) == want]
        y = np.array([t.startswith("door") if name == "REALLY_DOOR_POINTS" else t == "ok" for _, t, _ in data], float)
        mine = {id(d[0]) for d in ours}
        w = np.array([OWN_WEIGHT if id(d[0]) in mine else 1.0 for d in data])
        print(f"{name} = {json.dumps(table(data, checks, y, w))}  # {len(data)} {kind}s, {int(y.sum())} yes")


def auc(p, y):
    order = np.argsort(p, kind="stable")
    ranks = np.empty(len(p))
    ranks[order] = np.arange(1, len(p) + 1)
    for v in np.unique(p):
        ranks[p == v] = ranks[p == v].mean()
    n1 = y.sum()
    return (ranks[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * (len(y) - n1)) if 0 < n1 < len(y) else math.nan


def test():
    for which in ("practice", "check", "fresh", "own", "final"):
        for kind in ("door", "window"):
            data = rows(which, kind)
            if not data:
                continue
            kept = [t == "ok" for e, t, _ in data if C.score(e)["confidence_level"] != "low"]
            right = sum(t == "ok" for _, t, _ in data)
            print(f"\n{which}, all {kind}s: in the plan {len(data)} -> {len(kept)}, of those right "
                  f"{right / len(data):.1%} -> {sum(kept) / len(kept):.1%}; right ones left out {right - sum(kept)} of {right}")
            for title, sel in (("hinged doors", [d for d in data if not d[0].get("sliding")]),
                                ("sliding doors", [d for d in data if d[0].get("sliding")])) if kind == "door" else [
                    (f"windows, {s}", [d for d in data if C.style(d[0]) == s]) for s in ("shared", "separate", "plain")]:
                if not sel:
                    continue
                res = [C.score(e) for e, *_ in sel]
                y = np.array([t == "ok" for _, t, _ in sel], float)
                p = np.array([r["confidence"] for r in res])
                print(f"\n{which}: {title}: {len(sel)}, right {y.mean():.1%}, separates right from wrong {auc(p, y):.2f} (0.5 = guessing, 1 = perfect)")
                for lv in ("high", "medium", "low"):
                    k = [i for i, r in enumerate(res) if r["confidence_level"] == lv]
                    if k:
                        print(f"   {lv:<7}{len(k):>5}   right {y[k].mean():6.1%}   average score {p[k].mean():.0%}")
                door = [i for i, r in enumerate(res) if r.get("maybe") == "door"]
                if door:
                    ok = sum(sel[i][1].startswith("door") for i in door)
                    print(f"   'may be a door': {len(door)}, of which really doors {ok} ({ok / len(door):.0%}), "
                          f"really windows {sum(sel[i][1] == 'ok' for i in door)}")


if __name__ == "__main__":
    {"fit": fit, "test": test}[sys.argv[1]]()
