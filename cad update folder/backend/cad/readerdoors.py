"""Doors the rules missed, from what the line reader says each line is. Metres, Y up.

The rules find a door by its exact swing and the wall around it. Toilet cubicles, shafts and cupboards often
have no wall on the wall layer, and some doors have no swing drawn at all. linereader.py recognises their lines
anyway. This turns those lines into doors, only where no door or window was found, and never touches what the
rules did find. Every door added here is flagged "to check".
"""
import math

from .leaves import _is_leaf
from .sliding import _direction, _line_up, _span, put_door, same_opening
from .swings import _beside, _opposed, _unit

SURE = 0.5                           # the reader's own certainty that a line belongs to a door
R_MIN, R_MAX = 0.25, 1.8             # m, width of a leaf that swings
R_ALONE = 0.35                       # m, and of one that is a whole door by itself
TURN_MIN, TURN_MAX = 20.0, 110.0     # degrees
LINK = 0.08                          # m, lines this close belong to one door
THIN = 0.35                          # m, a door drawn without a swing is no deeper than this
FLAT_MIN, FLAT_MAX = 0.6, 5.0        # m, and this wide
FREE_WALL = 0.1                      # m, thickness of the wall piece a door without a wall brings
CLEAR = 0.25                         # m, an opening this close to the door's lines is the same door


def _box(points):
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def _taken(box, openings, pad=CLEAR):
    return any(box[0] - pad <= o["x"] <= box[2] + pad and box[1] - pad <= o["y"] <= box[3] + pad for o in openings)


def _wall_in_line(u, wall_lines):
    """How many ends of the doorway (0-2) have wall lines or walls carrying on in line with it."""
    half, ends = u["width"] / 2, [False, False]
    for w in wall_lines:
        if math.hypot(w[2] - w[0], w[3] - w[1]) < 0.05 or not _line_up(u, _direction(w)):
            continue
        off = -((w[0] + w[2]) / 2 - u["x"]) * u["uy"] + ((w[1] + w[3]) / 2 - u["y"]) * u["ux"]
        if abs(off) > 0.2:
            continue
        lo, hi = _span(u, w)
        ends[0] = ends[0] or (lo < -half - 0.03 and -half - 0.25 <= hi <= -half + 0.1)
        ends[1] = ends[1] or (hi > half + 0.03 and half - 0.1 <= lo <= half + 0.25)
    return sum(ends)


def _swinging(arcs, straight, walls, wall_lines):
    """Leaves with a swing: the doorway is the arc's closed end, so the one no leaf is drawn to, or else
    the one in line with the wall."""
    out, seen = [], set()
    for a, p in arcs:
        if not (R_MIN <= a[2] <= R_MAX and TURN_MIN <= a[3] <= TURN_MAX):
            continue
        key = tuple(round(v / 0.05) for v in (a[0], a[1], a[2], *sorted((a[4], a[6])), *sorted((a[5], a[7]))))
        if key in seen:
            continue
        seen.add(key)
        hinge, tips = (a[0], a[1]), ((a[4], a[5]), (a[6], a[7]))
        near = [s for s in straight if min(math.hypot(s[0] - a[0], s[1] - a[1]), math.hypot(s[2] - a[0], s[3] - a[1])) < 0.3]
        best = None
        for k in (0, 1):
            u = {**_unit(hinge, tips[1 - k]), "hinge": hinge, "closed": tips[1 - k], "tip": tips[k], "r": a[2], "p": p}
            leaf = any(_is_leaf(s, hinge, tips[k], a[2]) for s in near)
            level = max(abs(u["ux"]), abs(u["uy"])) > 0.999
            wall = _wall_in_line(u, wall_lines) + (_beside(u, walls)[0] is not None)
            if best is None or 2 * leaf + wall + 0.5 * level > best[0]:
                best = (2 * leaf + wall + 0.5 * level, leaf or wall, u)
        if best[1]:                                  # no leaf and no wall: a fold in a bedspread, not a door
            out.append(best[2])
    units, used = [], set()
    for i, a in enumerate(out):
        if i in used:
            continue
        mate = next((j for j in range(i + 1, len(out)) if j not in used and _opposed(a, out[j])), None)
        if mate is None:
            if a["r"] >= R_ALONE:
                units.append({**a, "leaves": 1})
        else:
            used.add(mate)
            units.append({**a, **_unit(a["hinge"], out[mate]["hinge"]), "leaves": 2, "p": (a["p"] + out[mate]["p"]) / 2})
    return units


def _groups(lines):
    """Lines that touch or almost touch, together."""
    parent = list(range(len(lines)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def gap(s, t):
        def to(px, py, w):
            dx, dy = w[2] - w[0], w[3] - w[1]
            l2 = dx * dx + dy * dy
            k = max(0.0, min(1.0, ((px - w[0]) * dx + (py - w[1]) * dy) / l2)) if l2 else 0.0
            return math.hypot(px - w[0] - k * dx, py - w[1] - k * dy)
        return min(to(s[0], s[1], t), to(s[2], s[3], t), to(t[0], t[1], s), to(t[2], t[3], s))

    order = sorted(range(len(lines)), key=lambda i: min(lines[i][0], lines[i][2]))
    for n, i in enumerate(order):
        a, right = lines[i], max(lines[i][0], lines[i][2]) + LINK
        for j in order[n + 1:]:
            b = lines[j]
            if min(b[0], b[2]) > right:
                break
            if (min(b[1], b[3]) <= max(a[1], a[3]) + LINK and max(b[1], b[3]) >= min(a[1], a[3]) - LINK
                    and root(i) != root(j) and gap(a, b) <= LINK):
                parent[root(j)] = root(i)
    out = {}
    for i in range(len(lines)):
        out.setdefault(root(i), []).append(lines[i])
    return list(out.values())


def _flat(lines, wall_lines):
    """Doors without a swing: sliding or folding ones, drawn along their own doorway."""
    out = []
    for g in _groups(lines):
        if len(g) < 2:
            continue
        long = max(g, key=lambda s: math.hypot(s[2] - s[0], s[3] - s[1]))
        best = None
        for ux, uy in {_direction(long), (1.0, 0.0), (0.0, 1.0)}:
            t = [s[k] * ux + s[k + 1] * uy for s in g for k in (0, 2)]
            o = [-s[k] * uy + s[k + 1] * ux for s in g for k in (0, 2)]
            w, d = max(t) - min(t), max(o) - min(o)
            if best is None or d < best[0]:
                best = (d, w, (max(t) + min(t)) / 2, (max(o) + min(o)) / 2, ux, uy)
        d, w, t, o, ux, uy = best
        if d > THIN or not FLAT_MIN <= w <= FLAT_MAX or d > 0.6 * w:
            continue
        u = {"x": t * ux - o * uy, "y": t * uy + o * ux, "ux": ux, "uy": uy, "width": w, "leaves": 1,
             "p": sum(s[4] for s in g) / len(g)}
        # a bare open leaf looks the same but stands across the wall: it has no wall in line at both ends
        if _wall_in_line(u, wall_lines) == 2:
            out.append(u)
    return out


def add_doors(walls, openings, lines, arcs):
    """lines: [(x1, y1, x2, y2, p_wall, p_door)]; arcs: [((cx, cy, r, turn, sx, sy, ex, ey), p_door)].
    Returns (walls, openings, how many were added)."""
    straight = [(*s[:4], s[5]) for s in lines if s[5] >= SURE]
    wall_lines = [s[:4] for s in lines if s[4] >= SURE] + [w[:4] for w in walls]
    swings = [(a, p) for a, p in arcs if p >= SURE]
    units = []
    for u in _swinging(swings, straight, walls, wall_lines):
        units.append((u, _box([u["hinge"], u["closed"], u["tip"], (u["x"], u["y"])])))
    near = [b for a, _ in swings for b in [_box([(a[0], a[1]), (a[4], a[5]), (a[6], a[7])])]]
    loose = [s for s in straight if not any(b[0] - .1 <= (s[0] + s[2]) / 2 <= b[2] + .1 and b[1] - .1 <= (s[1] + s[3]) / 2 <= b[3] + .1
                                            for b in near)]
    for u in _flat(loose, wall_lines):
        half = u["width"] / 2
        units.append((u, _box([(u["x"] - u["ux"] * half, u["y"] - u["uy"] * half), (u["x"] + u["ux"] * half, u["y"] + u["uy"] * half)])))
    count = 0
    for u, box in units:
        if _taken(box, openings) or same_opening(u, openings):
            continue
        turned, host = _beside(u, walls)
        if turned is None:
            turned, host = u, (0.0, FREE_WALL)
        door = {"reader": round(u["p"], 3), "leaves": u["leaves"]}
        if "hinge" in u:
            door.update(part_swing=True, chord=(*u["hinge"], *u["closed"]), leaf_end=u["tip"])
        walls, openings = put_door(turned, host, door, walls, openings, [])
        count += 1
    return walls, openings, count
