"""Doors drawn as a plain opening, with no leaf and no swing. Metres, Y up.

On small presentation sheets many offices leave the door symbols out. A doorway is then a gap in a wall, as wide as
a door, with both wall ends closed off, clear inside, and at most one thin line across it (the edge of the floor):

        ─────────┐          ┌─────────
                 │          │
        ─────────┴──────────┴─────────

A window in the same gap has glass inside the wall, or lines along both faces. In a drawing that does show its
swings, such a gap is an open passage, so these are read only when no door was found any other way, and only when
there are at least two: a single one is more likely a corner of a roof or a terrace.
"""
import math

from .gaps import GLASS_INSIDE, PARALLEL_TOL, find_gaps
from .sliding import put_door, same_opening

WIDTH = (0.6, 1.3)          # m
SIDE_MIN = 2.0              # m, a single line this long can be the wall a doorway ends at
FEWEST = 2                 # doorways in a plan, or none at all
CAP_TOL = 0.05             # m, a closing line stands this close to the wall's end
CAP_SHARE = 0.7             # of the wall's thickness it covers
CROSSED = 0.6               # of the gap's width: a line along it this long crosses it


def _gaps(walls, segs=()):
    """Gaps of a door's width, as (one end, other end, wall thickness, ends at a side wall?). A side wall may be a
    long single line (segs): partitions are often drawn so on small sheets."""
    out = []
    xs, ys = [v for w in walls for v in (w[0], w[2])], [v for w in walls for v in (w[1], w[3])]

    def indoors(s):                                   # not the edge of the plot or the sheet
        x, y = (s[0] + s[2]) / 2, (s[1] + s[3]) / 2
        return min(xs) + WIDTH[0] < x < max(xs) - WIDTH[0] and min(ys) + WIDTH[0] < y < max(ys) - WIDTH[0]

    lines = [(*s[:4], 0.0) for s in segs
             if math.hypot(s[2] - s[0], s[3] - s[1]) >= SIDE_MIN and walls and indoors(s)]
    for i, ei, j, ej, length in find_gaps(walls):
        a, b = walls[i], walls[j]
        if WIDTH[0] <= length <= WIDTH[1]:
            p, q = (a[0:2] if ei == 0 else a[2:4]), (b[0:2] if ej == 0 else b[2:4])
            out.append((p, q, min(a[4], b[4]), False))      # a worktop or a rug can make one side look thicker
    # Real walls first: a line in front of one (a handrail, a worktop) must not cut its doorway short.
    for sides, i, a in [(walls, i, a) for i, a in enumerate(walls)] + [(lines, None, a) for a in walls]:
        L = math.hypot(a[2] - a[0], a[3] - a[1])
        for px, py, s in ((a[0], a[1], -1), (a[2], a[3], 1)):
            dx, dy, best = s * (a[2] - a[0]) / L, s * (a[3] - a[1]) / L, None
            for j, b in enumerate(sides):
                M = math.hypot(b[2] - b[0], b[3] - b[1])
                vx, vy = (b[2] - b[0]) / M, (b[3] - b[1]) / M
                turn = dx * vy - dy * vx
                if j == i or abs(turn) < 0.99:
                    continue
                far = ((b[0] - px) * vy - (b[1] - py) * vx) / turn        # to the side wall's middle line
                at = ((b[0] - px) * dy - (b[1] - py) * dx) / turn
                far -= b[4] / 2
                if -b[4] <= at <= M + b[4] and far > -0.05 and (best is None or far < best):
                    best = far
            if best is not None and WIDTH[0] <= best <= WIDTH[1]:
                out.append(((px, py), (px + dx * best, py + dy * best), a[4], True))
    return out


def _reading(p, q, t, segs):
    """(closed ends, faces with a line across, lines inside the wall) of one gap."""
    length = math.hypot(q[0] - p[0], q[1] - p[1])
    ux, uy = (q[0] - p[0]) / length, (q[1] - p[1]) / length
    x, y, half = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2, length / 2
    ends, faces, inside = set(), set(), 0
    for s in segs:
        if (min(s[0], s[2]) > x + half + t or max(s[0], s[2]) < x - half - t
                or min(s[1], s[3]) > y + half + t or max(s[1], s[3]) < y - half - t):
            continue
        sl = math.hypot(s[2] - s[0], s[3] - s[1])
        if sl < 0.02:
            continue
        along = sorted((s[k] - x) * ux + (s[k + 1] - y) * uy for k in (0, 2))
        off = sorted(-(s[k] - x) * uy + (s[k + 1] - y) * ux for k in (0, 2))
        turn = abs(ux * (s[3] - s[1]) - uy * (s[2] - s[0])) / sl
        if turn <= PARALLEL_TOL:
            shared = min(along[1], half) - max(along[0], -half)
            if abs(off[0]) < GLASS_INSIDE * t and shared > 0.1:
                inside += 1
            elif abs(off[0]) <= t / 2 + 0.05 and shared >= CROSSED * length:
                faces.add(off[0] > 0)
        elif turn >= 0.99:
            if min(off[1], t / 2) - max(off[0], -t / 2) < CAP_SHARE * t:
                continue
            if abs(abs(along[0]) - half) <= CAP_TOL:
                ends.add(along[0] > 0)
            elif abs(along[0]) < half:
                inside += 1                       # something stands in the gap
    return {"x": x, "y": y, "ux": ux, "uy": uy, "width": length}, len(ends), len(faces), inside


def find_doorways(walls, openings, segs):
    """The plain doorways, as (gap, wall thickness). Read before the gaps are bridged; placed last."""
    found = []
    for p, q, thick, side in _gaps(walls, segs):
        u, ends, faces, inside = _reading(p, q, thick, segs)
        if side and faces != 1:
            continue                                  # without the floor's edge drawn it is just the end of a wall
        if ends == 2 and faces <= 1 and not inside and not any(
                math.hypot(o["x"] - u["x"], o["y"] - u["y"]) < u["width"] for o in openings + [f[0] for f in found]):
            found.append((u, thick))
    return found if len(found) >= FEWEST else []


def place_doorways(found, walls, openings):
    """Use them when every other rule is done and none found a door. A window read in the same gap gives way.
    Returns (walls, openings, how many doors were added)."""
    if any(o["type"] == "door" for o in openings):
        return walls, openings, 0
    for u, thick in found:
        walls, openings = put_door(u, (0.0, thick), {"doorway": True}, walls, openings, same_opening(u, openings))
    return walls, openings, len(found)
