"""Reads what each drawn line is (wall, window, door or something else) from the lines around it.

The rules in openings.py, swings.py and sliding.py need a wall to stand a door in, or an exact swing.
This is a small trained network instead: every line looks at the lines closest to it and at the other lines
of its layer. detect.py uses it only to add doors where the rules found nothing (readerdoors.py).

Plain numpy, no torch. The weights are in linereader.npz, made by training/train_line_reader.py from
FloorPlanCAD (CC BY-NC): retrain on owned drawings before selling the app. Windows are read with a second set,
linereader_windows.npz, trained on FloorPlanCAD and our own drawn plans: it sees more of them, but is no better at doors.
"""
import os

import numpy as np

NEAR = 0.8                 # m, lines further away than this are not looked at
SPECK, CROWD = 0.05, 600   # strokes under 5 cm, this many within 2 x 2 m, are planting or texture: not read
K = 12                     # how many of the nearest lines each line looks at
BANDS = np.array([0, .03, .075, .13, .2, .3, .45, NEAR], np.float32)     # m, distance to a parallel line
CLASSES = ("other", "wall", "window", "door")
ROLES = {"wall": 0, "door": 1, "window": 2, "ignore": 3}                 # what the layer's name says; else 4
WEIGHTS = os.path.join(os.path.dirname(__file__), "linereader.npz")
WINDOW_WEIGHTS = os.path.join(os.path.dirname(__file__), "linereader_windows.npz")
_net = _window_net = None


def _to_segment(px, py, ax, ay, ux, uy, L):
    t = np.clip((px - ax) * ux + (py - ay) * uy, 0, L)
    return np.hypot(px - ax - t * ux, py - ay - t * uy)


def specks(lines):
    """Which lines are part of such a texture."""
    x0, y0, x1, y1 = np.asarray(lines, np.float64).reshape(-1, 6)[:, :4].T
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2                       # counted from the drawing's own corner, so moving
    cells = np.stack([(mx - mx.min()) // 2, (my - my.min()) // 2], 1)     # the drawing changes nothing
    _, at, count = np.unique(cells, axis=0, return_inverse=True, return_counts=True)
    return (np.hypot(x1 - x0, y1 - y0) < SPECK) & (count[at.reshape(-1)] > CROWD)


def _pairs(x0, y0, x1, y1, skip):
    """All (i, j) whose boxes come within NEAR of each other, for every i not in skip."""
    lo_x, hi_x, lo_y, hi_y = np.minimum(x0, x1), np.maximum(x0, x1), np.minimum(y0, y1), np.maximum(y0, y1)
    long = (hi_x - lo_x > 2) | (hi_y - lo_y > 2)
    cell = np.floor((lo_x + hi_x) / 4) * 100003 + np.floor((lo_y + hi_y) / 4)
    cell[long] = 1e12 + np.arange(int(long.sum()))                       # a long line is looked at alone
    order = np.argsort(cell, kind="stable")
    order = order[~skip[order]]
    for group in np.split(order, np.flatnonzero(np.diff(cell[order])) + 1):
        if not len(group):
            continue
        cand = np.flatnonzero((lo_x <= hi_x[group].max() + NEAR) & (hi_x >= lo_x[group].min() - NEAR)
                              & (lo_y <= hi_y[group].max() + NEAR) & (hi_y >= lo_y[group].min() - NEAR))
        for part in np.array_split(group, max(1, len(group) * len(cand) // 4000000 + 1)):
            i, j = np.nonzero((lo_x[cand] <= hi_x[part, None] + NEAR) & (hi_x[cand] >= lo_x[part, None] - NEAR)
                              & (lo_y[cand] <= hi_y[part, None] + NEAR) & (hi_y[cand] >= lo_y[part, None] - NEAR))
            i, j = part[i], cand[j]
            keep = i != j
            yield i[keep], j[keep]


def features(lines):
    """lines: array of (x0, y0, x1, y1, radius or 0, share of a full turn or 0), metres.
    -> {"X": about each line, "NB": its nearest lines, "E": about each of those}"""
    A = np.asarray(lines, np.float64).reshape(-1, 6)
    A = A - np.array([*A[:, :2].mean(0), *A[:, :2].mean(0), 0, 0]) if len(A) else A
    x0, y0, x1, y1, r, turn = A.astype(np.float32).T
    n = len(A)
    L = np.maximum(np.hypot(x1 - x0, y1 - y0), 1e-3)
    ux, uy = (x1 - x0) / L, (y1 - y0) / L
    NB = np.repeat(np.arange(n)[:, None], K, 1)
    E = np.zeros((n, K, 6), np.float32)
    E[:, :, 0] = 3.0                                                     # "no line here"
    band = np.zeros((n, 14), np.float32)
    for i, j in _pairs(x0, y0, x1, y1, specks(A)):
        d = np.minimum(np.minimum(_to_segment(x0[i], y0[i], x0[j], y0[j], ux[j], uy[j], L[j]),
                                  _to_segment(x1[i], y1[i], x0[j], y0[j], ux[j], uy[j], L[j])),
                       np.minimum(_to_segment(x0[j], y0[j], x0[i], y0[i], ux[i], uy[i], L[i]),
                                  _to_segment(x1[j], y1[j], x0[i], y0[i], ux[i], uy[i], L[i])))
        keep = d < NEAR
        i, j, d = i[keep], j[keep], d[keep]
        if not len(i):
            continue
        rows, i = np.unique(i, return_inverse=True)                      # this batch's lines, numbered from 0
        order = np.argsort(i * 2.0 + d - .001 * np.minimum(L[j], 5), kind="stable")  # nearest first, the longer one on a tie
        i, j, d = i[order], j[order], d[order]
        rank = np.arange(len(i)) - np.searchsorted(i, i)
        i, local = rows[i], i
        slant = np.abs(ux[i] * uy[j] - uy[i] * ux[j])
        off = (-uy[i] * (x0[j] + x1[j] - 2 * x0[i]) + ux[i] * (y0[j] + y1[j] - 2 * y0[i])) / 2
        a = (x0[j] - x0[i]) * ux[i] + (y0[j] - y0[i]) * uy[i]
        b = (x1[j] - x0[i]) * ux[i] + (y1[j] - y0[i]) * uy[i]
        shared = np.clip(np.minimum(np.maximum(a, b), L[i]) - np.maximum(np.minimum(a, b), 0), 0, None) / L[i]
        side = (slant < .05) & (r[j] == 0) & (np.abs(off) < NEAR)
        slot = np.searchsorted(BANDS, np.abs(off[side]), side="right") - 1
        band[rows] += np.bincount(local[side] * 14 + 2 * slot + (off[side] > 0), shared[side], len(rows) * 14).reshape(-1, 14)
        keep = rank < K
        i, j, rank = i[keep], j[keep], rank[keep]
        NB[i, rank] = j
        E[i, rank] = np.stack([d[keep], slant[keep], np.minimum(np.abs(off[keep]), 3), shared[keep],
                               np.log(L[j] / L[i]), np.minimum(r[j], 2)], -1)
    band = np.minimum(band, 1.5).reshape(n, 7, 2)
    X = np.column_stack([np.log(L), np.minimum(L, 5), 2 * np.abs(ux * uy), r > 0, np.minimum(r, 3), turn,
                         band.max(2), band.min(2), E[:, :, 0].mean(1)]).astype(np.float32)
    return {"X": X, "NB": NB, "E": E}


def one_hot_roles(roles):
    out = np.zeros((len(roles), 5), np.float32)
    out[np.arange(len(roles)), [ROLES.get(v, 4) for v in roles]] = 1
    return out


def _mlp(w, name, x):
    x = x @ w[name + ".0.weight"].T + w[name + ".0.bias"]
    x = (x - x.mean(-1, keepdims=True)) / np.sqrt(x.var(-1, keepdims=True) + 1e-5)
    x = np.maximum(x * w[name + ".1.weight"] + w[name + ".1.bias"], 0)
    return x @ w[name + ".3.weight"].T + w[name + ".3.bias"]


def available():
    return os.path.isfile(WEIGHTS)


def _weights():
    """-> (the weights for walls and doors, those for windows)"""
    global _net, _window_net
    if _net is None:
        _net = _load(WEIGHTS)
    if _window_net is None:
        _window_net = _load(WINDOW_WEIGHTS) if os.path.isfile(WINDOW_WEIGHTS) else _net
    return _net, _window_net


def _load(path):
    with np.load(path) as f:
        return {k: f[k].astype(np.float32) for k in f.files}


def read(lines, layer_ids, roles, weights=None):
    """-> probability of each of CLASSES for every line. layer_ids: a number per line, the same for lines of one
    layer; roles: per line, what its layer's name says ("wall", "door", "window", "ignore" or None).
    The window column comes from the weights for windows, so a row need not add up to 1. weights: use only these."""
    if len(lines) < 4:
        return np.tile(np.array([1, 0, 0, 0], np.float32), (len(lines), 1))
    f = features(lines)
    main, for_windows = (weights, weights) if weights else _weights()
    out = _classify(main, f, layer_ids, roles)
    if for_windows is not main:
        out[:, 2] = _classify(for_windows, f, layer_ids, roles)[:, 2]
    out[specks(lines)] = 1, 0, 0, 0
    return out


def _classify(w, f, layer_ids, roles):
    ids = np.unique(np.asarray(layer_ids), return_inverse=True)[1].reshape(-1)
    X, NB = np.concatenate([f["X"], one_hot_roles(roles)], 1), f["NB"]
    E = (np.concatenate([f["E"], (ids[NB] == ids[:, None])[..., None].astype(np.float32)], -1) - w["em"]) / w["es"]
    h = _mlp(w, "i", (X - w["mu"]) / w["sd"])
    count = np.bincount(ids)[:, None].astype(np.float32)
    for k in range(sum(1 for name in w if name.startswith("m.") and name.endswith(".0.weight"))):
        z = np.concatenate([_mlp(w, f"m.{k}", np.concatenate(
            [h[NB[a:a + 4000]], np.repeat(h[a:a + 4000, None], K, 1), E[a:a + 4000]], -1)) for a in range(0, len(h), 4000)])
        g = np.zeros((len(count), h.shape[1]), np.float32)
        np.add.at(g, ids, h)
        h = h + _mlp(w, f"u.{k}", np.concatenate([h, z.max(1), z.mean(1), (g / count)[ids]], -1))
    out = h @ w["o.weight"].T + w["o.bias"]
    out = np.exp(out - out.max(1, keepdims=True))
    return out / out.sum(1, keepdims=True)
