"""Hinged doors whose swing isn't the usual quarter circle. Metres, Y up.

openings.py reads a door from a 90 degree arc of 0.5-1.3 m. Many drawings show the leaf half
open instead (45 or 60 degrees), or have leaves narrower than that: shaft and cupboard doors,
and the small leaf of an unequal double door. Those were read as windows, because the doorway's
own lines were all that was left.

The proof asked for is the leaf itself: a line from the arc's centre (the hinge) to one end of
the arc. The other end is where the door closes, so hinge -> that end is the doorway. Round
furniture and stair arrows have no such line.
"""
import math

from .leaves import _has_slab_partner, _is_exact_leaf, _is_leaf
from .sliding import FACE_TOL, _direction, _line_up, _span, _wall_beside, _wall_share, put_door, same_opening

SWEEP_MIN, SWEEP_MAX = 25.0, 100.0
LEAF_MIN, LEAF_MAX = 0.25, 1.3       # m, width of one leaf
WIDE_MAX = 1.8                       # m, a wider leaf than LEAF_MAX is kept only with wall on both sides
SMALL = 0.5                          # m, a leaf narrower than this needs a partner or a door layer
SASH = 0.6                           # m, a lone leaf this narrow in a window twice its width is a sash
MEET = 0.12                          # m, two leaves of a double door close this near each other
CELL = 0.25


def _usual(a):
    """The swings openings.py already reads."""
    return 80.0 <= a[3] <= 100.0 and 0.5 <= a[2] <= 1.3


def find_leaves(arcs, lines):
    """arcs: [(cx, cy, r, sweep, sx, sy, ex, ey, ..)] -> [{"hinge", "ends": [(closed, tip), ..], "r"}].
    Two entries in "ends" when a line runs to both: then the wall has to tell which is the doorway."""
    arcs = [a for a in arcs if SWEEP_MIN <= a[3] <= SWEEP_MAX and LEAF_MIN <= a[2] <= WIDE_MAX and not _usual(a)]
    if not arcs:
        return []
    at = {}
    for s in lines:
        if math.hypot(s[2] - s[0], s[3] - s[1]) < 0.6 * LEAF_MIN:
            continue
        for x, y in ((s[0], s[1]), (s[2], s[3])):
            at.setdefault((math.floor(x / CELL), math.floor(y / CELL)), []).append(s)
    out, seen = [], set()
    for a in arcs:
        key = tuple(round(v / 0.02) for v in (a[0], a[1], *sorted((a[4], a[6])), *sorted((a[5], a[7]))))
        if key in seen:                              # the same door drawn twice
            continue
        seen.add(key)
        i, j = math.floor(a[0] / CELL), math.floor(a[1] / CELL)
        near = [s for di in (-1, 0, 1) for dj in (-1, 0, 1) for s in at.get((i + di, j + dj), ())]
        hinge, tips = (a[0], a[1]), ((a[4], a[5]), (a[6], a[7]))
        ends = [(tips[1 - k], tips[k]) for k in (0, 1) if any(
            _is_leaf(s, hinge, tips[k], a[2]) and (_is_exact_leaf(s, hinge, [tips[k]], a[2]) or _has_slab_partner(s, near))
            for s in near)]
        if ends:
            out.append({"hinge": hinge, "ends": ends, "r": a[2]})
    return out


def _unit(hinge, closed):
    L = math.hypot(closed[0] - hinge[0], closed[1] - hinge[1]) or 1.0
    return {"x": (hinge[0] + closed[0]) / 2, "y": (hinge[1] + closed[1]) / 2, "width": L,
            "ux": (closed[0] - hinge[0]) / L, "uy": (closed[1] - hinge[1]) / L}


def _beside(u, walls):
    """The unit turned to run exactly along the wall it stands in (arcs are seldom drawn to the degree, and a
    door must not tilt its wall), and that wall as _wall_beside gives it. (None, None) without a wall."""
    along = [w for w in walls if _line_up(u, _direction(w))]
    host = _wall_beside(u, along)
    if host is None:
        return None, None
    vx, vy = host[2]
    sign = 1 if vx * u["ux"] + vy * u["uy"] > 0 else -1
    u = {**u, "ux": sign * vx, "uy": sign * vy}
    host = _wall_beside(u, along)
    return (u, host) if host else (None, None)


def _both_jambs(u, walls, reach=0.1):
    """Wall in line with the door just past both ends of its doorway? Asked of leaves wider than LEAF_MAX:
    a wide arc in open floor is more often a curved counter or a planter than a door."""
    half, ends = u["width"] / 2, [False, False]
    for w in walls:
        if not _line_up(u, _direction(w)):
            continue
        off = -((w[0] + w[2]) / 2 - u["x"]) * u["uy"] + ((w[1] + w[3]) / 2 - u["y"]) * u["ux"]
        if abs(off) > w[4] / 2 + FACE_TOL:
            continue
        lo, hi = _span(u, w)
        for k, out in enumerate((-half - reach, half + reach)):
            ends[k] = ends[k] or lo <= out <= hi
    return all(ends)


def _opposed(a, b):
    """Two leaves closing against each other from opposite sides?"""
    return (math.hypot(a["closed"][0] - b["closed"][0], a["closed"][1] - b["closed"][1]) <= MEET
            and a["ux"] * b["ux"] + a["uy"] * b["uy"] <= -0.99)


def place_swings(walls, openings, raw_walls, arcs, lines, opening_lines=()):
    """Turn windows that are really such doors into doors, and add the ones nothing was found for.
    A small leaf closing against a door found already makes that one a double door.
    opening_lines: those on a door or window layer or in such a symbol. A lone small leaf must be one of them:
    rounded corners of platforms and counters look the same. Returns (walls, openings, how many)."""
    leaves, named = [], [leaf["hinge"] for leaf in find_leaves(arcs, opening_lines)]
    for leaf in find_leaves(arcs, lines):
        fits = []
        for closed, tip in leaf["ends"]:
            u = {**_unit(leaf["hinge"], closed), "hinge": leaf["hinge"], "closed": closed, "tip": tip, "r": leaf["r"]}
            if _beside(u, walls)[0] and (u["r"] <= LEAF_MAX or _both_jambs(_beside(u, walls)[0], walls)):
                fits.append(u)
        if len(fits) == 1:
            leaves.append(fits[0])
    units, used = [], set()
    for i, a in enumerate(leaves):
        if i in used:
            continue
        mate = min((j for j in range(i + 1, len(leaves)) if j not in used and _opposed(a, leaves[j])), default=None,
                   key=lambda j: math.hypot(a["closed"][0] - leaves[j]["closed"][0], a["closed"][1] - leaves[j]["closed"][1]))
        if mate is None:
            units.append({**a, "leaves": 1})
        else:
            used.add(mate)
            units.append({**a, **_unit(a["hinge"], leaves[mate]["hinge"]), "leaves": 2})
    count = 0
    for u in units:
        if u["leaves"] == 1 and _complete_double(u, openings):
            count += 1
            continue
        if u["leaves"] == 1 and u["width"] < SMALL and u["hinge"] not in named:
            continue
        same = same_opening(u, openings)
        if any(o["type"] == "door" for o in same):
            continue
        if u["leaves"] == 1 and u["width"] < SASH and any(o["width"] > 2 * u["width"] for o in same):
            continue                                 # the opening part of a window
        u, host = _beside(u, walls)
        if u is None or (not same and _wall_share(u, raw_walls) > 0.3):
            continue
        door = {"part_swing": True, "leaves": u["leaves"], "chord": (*u["hinge"], *u["closed"]), "leaf_end": u["tip"]}
        walls, openings = put_door(u, host, door, walls, openings, same)
        count += 1
    return walls, openings, count


def _complete_double(u, openings):
    """Is this the small leaf of a door whose large leaf was found? Then widen that door over both."""
    for o in openings:
        c = o.get("chord")
        if o["type"] != "door" or not c or o.get("leaves", 1) != 1 or o.get("part_swing"):
            continue
        big = {**_unit(c[:2], c[2:]), "closed": c[2:]}
        if _opposed(u, big):
            full = _unit(c[:2], u["hinge"])
            o.update(x=o["x"] + full["x"] - big["x"], y=o["y"] + full["y"] - big["y"], width=full["width"], leaves=2)
            openings[:] = [p for p in openings if p is o or p["type"] == "door" or p not in same_opening(full, openings)]
            return True
    return False
