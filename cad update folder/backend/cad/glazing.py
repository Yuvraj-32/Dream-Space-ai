"""Windows drawn inside a wall whose two faces run on past them. Metres, Y up.

        ────┬───────────────┬────
            │───────────────│            the glass: one or a few lines inside the wall, from end mark to end mark
        ────┴───────────────┴────

The wall has no gap here, so gaps.py has nothing to look at. The box may sit a little to one side of the wall found
there: a glass line can pair with one of the wall's faces and pull the wall's middle towards it.
"""
import math

from .gaps import GLASS_INSIDE, PARALLEL_TOL

WIDTH = (0.4, 4.5)          # m
WIDER = 1.5                 # times the box's depth; squarer boxes are shelves and cupboards
END_TOL = 0.03              # the glass stops this close to the end marks
DEPTH_SHARE = 0.55          # an end mark is at least this share of the wall's thickness, and no longer than the wall is thick
MAX_LINES = 4               # more lines inside the wall are a hatch or a grille
FACE_COVER = 0.9            # of the window's width, along each face


def windows_in_walls(walls, openings, segs):
    """Returns the openings with these windows added. segs: lines on wall, door and window layers only; columns and
    the grid on other layers cross walls in the same way."""
    added = []
    for w in walls:
        L = math.hypot(w[2] - w[0], w[3] - w[1])
        if L < WIDTH[0]:
            continue
        ux, uy, t = (w[2] - w[0]) / L, (w[3] - w[1]) / L, w[4]
        marks, along = [], []                                # (place, side from, side to), (side, from, to)
        for s in segs:
            sl = math.hypot(s[2] - s[0], s[3] - s[1])
            if sl < 0.03:
                continue
            a = sorted((s[k] - w[0]) * ux + (s[k + 1] - w[1]) * uy for k in (0, 2))
            o = sorted(-(s[k] - w[0]) * uy + (s[k + 1] - w[1]) * ux for k in (0, 2))
            if a[1] < 0 or a[0] > L or o[1] < -t - 0.03 or o[0] > t + 0.03:
                continue
            turn = abs(ux * (s[3] - s[1]) - uy * (s[2] - s[0])) / sl
            if turn >= 0.99:
                # A longer line is a side wall: glass from side wall to side wall is a railing or a parapet.
                if DEPTH_SHARE * t <= sl <= t + 0.06 and abs(o[0] + o[1]) / 2 <= t / 2:
                    marks.append((a[0], *o))
            elif turn <= PARALLEL_TOL:
                along.append(((o[0] + o[1]) / 2, *a))
        for side, lo, hi in along:
            box = _box(marks, side, lo, hi)
            if box is None:
                continue
            middle, depth = (box[0] + box[1]) / 2, box[1] - box[0]
            if not max(WIDTH[0], WIDER * depth) <= hi - lo <= WIDTH[1]:
                continue
            if L - (hi - lo) < WIDTH[0]:                     # set in a wall; a whole "wall" of it is furniture
                continue
            if any(lo + END_TOL < m < hi - END_TOL and o0 < middle < o1 for m, o0, o1 in marks):
                continue                                     # a row of bricks or shelves
            if len({round(o, 2) for o, a, b in along
                    if abs(o - middle) < GLASS_INSIDE * depth and min(b, hi) - max(a, lo) > 0.1}) > MAX_LINES:
                continue
            if any(_covered([(a, b) for o, a, b in along if abs(o - face) <= 0.03], lo, hi) < FACE_COVER * (hi - lo)
                   for face in box):
                continue
            x, y = w[0] + ux * (lo + hi) / 2, w[1] + uy * (lo + hi) / 2
            if any(math.hypot(o["x"] - x, o["y"] - y) < (o["width"] + hi - lo) / 2 for o in openings + added):
                continue
            added.append({"type": "window", "x": x, "y": y, "width": hi - lo})
    return openings + added


def _box(marks, side, lo, hi):
    """The two sides of the box whose end marks hold this glass line near their middle, or None."""
    for m, o0, o1 in marks:
        if abs(m - lo) <= END_TOL and abs(side - (o0 + o1) / 2) < GLASS_INSIDE * (o1 - o0):
            if any(abs(n - hi) <= END_TOL and abs(p0 - o0) <= 0.03 and abs(p1 - o1) <= 0.03 for n, p0, p1 in marks):
                return o0, o1
    return None


def _covered(spans, lo, hi):
    total, end = 0.0, lo
    for a, b in sorted(spans):
        a, b = max(a, end), min(b, hi)
        if b > a:
            total, end = total + b - a, b
    return total
