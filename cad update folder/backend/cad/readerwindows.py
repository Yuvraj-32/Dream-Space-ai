"""Windows the rules missed, from what the line reader says each line is. Metres, Y up.

An office that draws walls and windows on one layer leaves no gap where a window is: its lines run on from the
wall's, and the rules read solid wall. linereader.py tells the lines apart by their shape. This turns those
lines into windows, only in a wall, only where no door or window was found, and flags each "to check".
"""
import math

from .openings import _place
from .readerdoors import _box, _taken, _wall_in_line
from .sliding import _direction, _line_up, _wall_share, same_opening
from .swings import _beside

SURE = 0.6                     # the reader's certainty that a line belongs to a window
SHORT = 0.25                   # m, shorter lines (jambs, mullions) don't say how wide it is
SIDE = 0.4                     # m, lines of one window are no further apart across the wall
SHARE = 0.6                    # of the shorter line runs beside the other
JOIN = 0.08                    # m, gap between two panes in one line
WIDTH = (0.4, 6.0)             # m
DEPTH = (0.02, 0.5)            # m
THROUGH = 0.9                  # of the window's width has a wall drawn through it


def _windows(lines):
    """Parallel lines side by side -> one unit each, as wide as most of its lines."""
    lines = [s for s in lines if s[4] >= SURE and math.hypot(s[2] - s[0], s[3] - s[1]) >= SHORT]
    parent = list(range(len(lines)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def along(s, d, x, y):
        t = sorted(((s[k] - x) * d[0] + (s[k + 1] - y) * d[1]) for k in (0, 2))
        return t[0], t[1], -((s[0] + s[2]) / 2 - x) * d[1] + ((s[1] + s[3]) / 2 - y) * d[0]

    for i, s in enumerate(lines):
        d = _direction(s)
        lo, hi, _ = along(s, d, s[0], s[1])
        for j in range(i + 1, len(lines)):
            q = lines[j]
            if abs((q[0] + q[2] - s[0] - s[2]) / 2) + abs((q[1] + q[3] - s[1] - s[3]) / 2) > 2 * WIDTH[1]:
                continue
            e = _direction(q)
            if abs(d[0] * e[1] - d[1] * e[0]) > 0.05:
                continue
            a, b, off = along(q, d, s[0], s[1])
            shared = min(hi, b) - max(lo, a)
            if abs(off) <= SIDE and shared >= SHARE * min(hi - lo, b - a) or abs(off) <= 0.02 and shared >= -JOIN:
                parent[root(j)] = root(i)
    groups = {}
    for i, s in enumerate(lines):
        groups.setdefault(root(i), []).append(s)
    out = []
    for g in groups.values():
        d = _direction(max(g, key=lambda s: math.hypot(s[2] - s[0], s[3] - s[1])))
        x, y = g[0][:2]
        rows = {}
        for a, b, off in sorted((along(s, d, x, y) for s in g), key=lambda r: r[2]):
            k = next((k for k in rows if abs(k - off) <= 0.012), off)
            r = rows.setdefault(k, [a, b])
            r[0], r[1] = min(r[0], a), max(r[1], b)
        n, depth = len(rows), max(rows) - min(rows)
        lo, hi = (sorted(r[k] for r in rows.values())[n // 2] for k in (0, 1))
        if n >= 2 and DEPTH[0] <= depth <= DEPTH[1] and WIDTH[0] <= hi - lo <= WIDTH[1]:
            t, o = (lo + hi) / 2, (max(rows) + min(rows)) / 2
            out.append({"x": x + t * d[0] - o * d[1], "y": y + t * d[1] + o * d[0], "ux": d[0], "uy": d[1], "width": hi - lo,
                        "rows": n, "p": sum(s[4] for s in g) / len(g)})
    return out


def add_windows(walls, openings, lines):
    """lines: [(x1, y1, x2, y2, p_window)]. Returns (walls, openings, how many were added)."""
    count = 0
    for u in _windows(lines):
        half = u["width"] / 2
        ends = [(u["x"] + s * half * u["ux"], u["y"] + s * half * u["uy"]) for s in (-1, 1)]
        if _taken(_box(ends), openings, 0.1) or same_opening(u, openings):
            continue
        if _wall_share(u, walls) < THROUGH and _wall_in_line(u, [w[:4] for w in walls]) < 2:
            continue
        turned, host = _beside(u, walls)
        if turned is None:
            continue
        x, y = turned["x"] - host[0] * turned["uy"], turned["y"] + host[0] * turned["ux"]
        joined, placed = _place({"type": "window", "x": x, "y": y, "width": u["width"]},
                                [w for w in walls if _line_up(turned, _direction(w))])
        if placed is None:
            continue
        walls = [w for w in walls if not _line_up(turned, _direction(w))] + [tuple(w) for w in joined]
        openings = openings + [{**placed, "reader": round(u["p"], 3)}]
        count += 1
    return walls, openings, count
