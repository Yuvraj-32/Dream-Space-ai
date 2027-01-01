"""Sliding doors, told from windows by how they are drawn. Metres.

A window's lines run the full width of its opening. A sliding door is drawn as two or more thin
closed panels, each covering only part of the width and standing at different depths, so that one
can slide past the other:

        ┌──────────────┐
        └──────────────┼──────────────┐
                       └──────────────┘

Another common way shows the two panels end to end with a small gap, beside their track:

        ┌────────────┐  ┌────────────┐
        └────────────┘  └────────────┘
          ──────────────────────────
"""
import math

from .openings import _place

PANEL_MIN, PANEL_MAX = 0.30, 2.6     # m, length of one panel
THIN_MIN, THIN_MAX = 0.010, 0.09     # m, how thick a panel is drawn
END_TOL = 0.02                       # a panel's two long lines start and stop together
STEP_MIN = 0.45                      # panels step sideways by at least this share of their thickness
STEP_MAX = 0.14                      # m between the centre lines of two neighbouring panels
OVERLAP_MAX = 0.7                    # panels may overlap by this share of the shorter one
GAP_MAX = 0.06                       # or leave this much between them
GAP_MIN, INSET_MIN = 0.02, 0.01      # the track style: a real gap (m), and a track that stops short (share)
TRACK_NEAR, TRACK_FAR = 0.012, 0.11   # m from the panels' centre line to their track
TRACK_INSET = 0.07                   # the track stops this share of the width short of each end, at most
DOOR_MIN, DOOR_MAX = 0.6, 5.0         # m, width of a whole sliding door
FACE_TOL = 0.15                       # m, how far outside the wall's face the panels may stand (lift doors do)
SAME_LINE = 0.35                      # m, an opening this close beside the panels is the same one
NICHE = 0.9                           # m, a wall this close behind the panels makes them a wardrobe's
END_REACH = 0.35                      # m, from the end of the door to the wall piece beside it
PAR_TOL = math.sin(math.radians(1.0))


def _panels(lines):
    """Thin closed rectangles: [(ux, uy, lo, hi, offset, thickness)], lo..hi measured along (ux, uy)."""
    longs, ends = {}, {}
    for s in lines:
        dx, dy = s[2] - s[0], s[3] - s[1]
        L = math.hypot(dx, dy)
        if THIN_MIN - 0.002 <= L <= THIN_MAX + 0.005:
            for x, y in ((s[0], s[1]), (s[2], s[3])):
                ends.setdefault((round(x / 0.05), round(y / 0.05)), []).append((s, L))
        if not PANEL_MIN <= L <= PANEL_MAX:
            continue
        if dx < -1e-3 * L or (dx <= 1e-3 * L and dy < 0):
            s, dx, dy = (s[2], s[3], s[0], s[1]), -dx, -dy
        longs.setdefault((round(s[0] / 0.1), round(s[1] / 0.1)), []).append((s[0], s[1], s[2], s[3], dx / L, dy / L, L))

    def closed(ax, ay, bx, by):
        """Is a short line drawn from one long line's end to the other's?"""
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                for s, _ in ends.get((round(ax / 0.05) + i, round(ay / 0.05) + j), ()):
                    for (px, py), (qx, qy) in (((s[0], s[1]), (s[2], s[3])), ((s[2], s[3]), (s[0], s[1]))):
                        if math.hypot(px - ax, py - ay) <= END_TOL and math.hypot(qx - bx, qy - by) <= END_TOL:
                            return True
        return False

    out = {}
    for (i, j), here in longs.items():
        near = [b for di in (-1, 0, 1) for dj in (-1, 0, 1) for b in longs.get((i + di, j + dj), ())]
        for a in here:
            ux, uy = a[4], a[5]
            for b in near:
                if a is b or abs(ux * b[5] - uy * b[4]) > PAR_TOL:
                    continue
                t0, t1 = (b[0] - a[0]) * ux + (b[1] - a[1]) * uy, (b[2] - a[0]) * ux + (b[3] - a[1]) * uy
                off = -(b[0] - a[0]) * uy + (b[1] - a[1]) * ux
                if not THIN_MIN <= off <= THIN_MAX or abs(t0) > END_TOL or abs(t1 - a[6]) > END_TOL:
                    continue
                if not (closed(a[0], a[1], b[0], b[1]) or closed(a[2], a[3], b[2], b[3])):
                    continue
                lo = a[0] * ux + a[1] * uy
                mid = -a[0] * uy + a[1] * ux + off / 2.0
                key = (round(ux, 1), round(uy, 1), round(lo / 0.04), round((lo + a[6]) / 0.04), round(mid / 0.01))
                if key not in out or off < out[key][5]:
                    out[key] = (ux, uy, lo, lo + a[6], mid, off)
    return list(out.values())


def _track_pairs(panels, lines):
    """Two equal panels end to end with one track line beside them: [(i, j)]."""
    by_start = {}
    for i, p in enumerate(panels):
        by_start.setdefault(round(p[4] / 0.05), []).append(i)
    pairs = []
    for i, (ux, uy, lo, hi, mid, th) in enumerate(panels):
        for k in (-1, 0, 1):
            for j in by_start.get(round(mid / 0.05) + k, ()):
                vx, vy, lo2, hi2, mid2, _ = panels[j]
                gap = lo2 - hi
                if (i == j or abs(ux * vy - uy * vx) > PAR_TOL or abs(mid2 - mid) > 0.005
                        or not GAP_MIN <= gap <= 0.15 * (hi - lo) or abs((hi2 - lo2) - (hi - lo)) > 0.03):
                    continue
                w = hi2 - lo
                cx, cy = (lo + hi2) / 2 * ux - mid * uy, (lo + hi2) / 2 * uy + mid * ux
                for s in lines.near(cx, cy):
                    t0, t1 = sorted(((s[0] * ux + s[1] * uy), (s[2] * ux + s[3] * uy)))
                    o0, o1 = -s[0] * uy + s[1] * ux - mid, -s[2] * uy + s[3] * ux - mid
                    if (abs(o0 - o1) <= 0.005 and TRACK_NEAR <= abs(o0) <= TRACK_FAR and abs(o0) > 0.6 * th
                            and INSET_MIN * w <= t0 - lo <= TRACK_INSET * w
                            and INSET_MIN * w <= hi2 - t1 <= TRACK_INSET * w):
                        pairs.append((i, j))
                        break
    return pairs


class _Near:
    """Lines by where their middle is."""

    def __init__(self, lines):
        self.cells = {}
        for s in lines:
            if abs(s[2] - s[0]) + abs(s[3] - s[1]) > PANEL_MIN:
                self.cells.setdefault((round((s[0] + s[2]) / 0.4), round((s[1] + s[3]) / 0.4)), []).append(s)

    def near(self, x, y):
        i, j = round(x / 0.2), round(y / 0.2)
        return [s for a in (-1, 0, 1) for b in (-1, 0, 1) for s in self.cells.get((i + a, j + b), ())]


def find_sliding(lines):
    """lines: [(x1, y1, x2, y2, ...)] -> [{"x", "y", "ux", "uy", "width", "depth", "panels", "steps"}]"""
    panels = _panels(lines)
    parent = list(range(len(panels)))

    def root(i):
        while parent[i] != i:
            i = parent[i]
        return i

    steps = []
    order = sorted(range(len(panels)), key=lambda i: panels[i][2])
    for n, i in enumerate(order):
        ux, uy, lo, hi, mid, th = panels[i]
        for j in order[n + 1:]:
            vx, vy, lo2, hi2, mid2, th2 = panels[j]
            if lo2 > hi + GAP_MAX:
                break
            if abs(ux * vy - uy * vx) > PAR_TOL or abs(mid2 - mid) > STEP_MAX:
                continue
            short, over = min(hi - lo, hi2 - lo2), hi - lo2
            if over > OVERLAP_MAX * short or short < 0.45 * max(hi - lo, hi2 - lo2):
                continue
            if abs(mid2 - mid) >= STEP_MIN * min(th, th2):
                steps.append((i, j))
            elif abs(over) > GAP_MAX:          # level with each other: only end to end
                continue
            parent[root(j)] = root(i)
    tracked = _track_pairs(panels, _Near(lines))
    for i, j in tracked:
        parent[root(j)] = root(i)
    groups = {}
    for i in range(len(panels)):
        groups.setdefault(root(i), []).append(i)
    stepped = {root(i): 0 for i, _ in steps + tracked}
    for i, _ in steps:
        stepped[root(i)] += 1
    out = []
    for r, n in stepped.items():
        g = [panels[i] for i in groups[r]]
        ux, uy = g[0][0], g[0][1]
        lo, hi = min(p[2] for p in g), max(p[3] for p in g)
        a, b = min(p[4] - p[5] / 2 for p in g), max(p[4] + p[5] / 2 for p in g)
        t, o = (lo + hi) / 2, (a + b) / 2
        out.append({"x": t * ux - o * uy, "y": t * uy + o * ux, "ux": ux, "uy": uy, "width": hi - lo,
                    "depth": b - a, "panels": len(g), "steps": n})
    return out


def _line_up(u, v, tol=0.05):
    return abs(u["ux"] * v[1] - u["uy"] * v[0]) <= tol


def same_opening(u, openings):
    """The openings already found where this unit stands: on its line and sharing half its width."""
    out = []
    for o in openings:
        t = (o["x"] - u["x"]) * u["ux"] + (o["y"] - u["y"]) * u["uy"]
        off = abs(-(o["x"] - u["x"]) * u["uy"] + (o["y"] - u["y"]) * u["ux"])
        shared = min(u["width"], 2 * t + o["width"]) / 2 - max(-u["width"], 2 * t - o["width"]) / 2
        if off <= SAME_LINE and shared > 0.5 * min(u["width"], o["width"]):
            out.append(o)
    return out


def put_door(u, host, door, walls, openings, same):
    """Put a door with these extra fields in the wall beside it (host, from _wall_beside) instead of the
    openings in `same`. Returns (walls, openings)."""
    ux, uy, half = u["ux"], u["uy"], u["width"] / 2
    off, thick = host[:2]
    x, y = u["x"] - off * uy, u["y"] + off * ux                    # on that wall's centre line
    along = [w for w in walls if _line_up(u, _direction(w))]
    across = [w for w in walls if not _line_up(u, _direction(w))]
    along.append([x - ux * half, y - uy * half, x + ux * half, y + uy * half, thick])
    joined, placed = _place({"type": "door", "x": x, "y": y, "width": u["width"]}, along)
    openings = [o for o in openings if not any(o is s for s in same)] + [{**placed, **door}]
    return across + [tuple(w) for w in joined], openings


def place_sliding(walls, openings, raw_walls, lines, opening_lines=(), windows=None):
    """Turn windows that are drawn as sliding doors into doors, and add sliding doors standing in a
    wall gap nothing was found in. raw_walls: the walls before openings joined the pieces around
    their gaps. opening_lines: those on a door or window layer; a door that brings its own wall must be drawn
    there, or every shower screen would split its bathroom. Doors with a swing are never touched.
    windows: tells which units are sliding windows, by their numbers (windowsigns.py); those are left alone.
    Returns (walls, openings, how many)."""
    count, named = 0, find_sliding(opening_lines)
    units = sorted(find_sliding(lines), key=lambda s: -s["width"])
    skip = windows(units, openings) if windows else ()
    for i, u in enumerate(units):
        if i in skip or not DOOR_MIN <= u["width"] <= DOOR_MAX:
            continue
        same_line = same_opening(u, openings)
        if any(o["type"] == "door" for o in same_line):
            continue
        along = [w for w in walls if _line_up(u, _direction(w))]
        host = _wall_beside(u, along)
        if host is None and any(math.hypot(u["x"] - n["x"], u["y"] - n["y"]) <= 0.05 for n in named):
            host = _partition(u, walls)
        if host is None:
            continue
        if not same_line and _wall_share(u, raw_walls) > 0.3 and not _inside_wall(u, host):
            continue                         # a wardrobe or a TV unit against a solid wall
        door = {"sliding": True, "panels": u["panels"], "panel_steps": u["steps"]}
        walls, openings = put_door(u, host, door, walls, openings, same_line)
        count += 1
    return walls, openings, count


def _wall_beside(u, walls):
    """The wall the door stands in, or that it continues: (its centre line's offset from the panels, its
    thickness, its direction). None when no wall reaches the door."""
    best, half = None, u["width"] / 2
    for w in walls:
        off = -((w[0] + w[2]) / 2 - u["x"]) * u["uy"] + ((w[1] + w[3]) / 2 - u["y"]) * u["ux"]
        lo, hi = _span(u, w)
        gap = max(0.0, lo - half, -half - hi)
        if abs(off) <= w[4] / 2 + FACE_TOL and gap <= END_REACH and (best is None or abs(off) + gap < best[0]):
            best = (abs(off) + gap, off, w[4], _direction(w))
    return best and best[1:]


def _inside_wall(u, host):
    """Do the panels stand between the wall's two faces? Furniture stands in front of a wall, never in it; a
    doorway's threshold lines, drawn where the faces would be, can make it look like solid wall."""
    off, thick = host[:2]
    return abs(off) + u["depth"] / 2 <= thick / 2 + 0.01


def _partition(u, walls):
    """A door that itself closes the space between two cross walls (a kitchen or balcony partition), as
    _wall_beside gives it. None when an end is free, or when it is the front of a built-in wardrobe."""
    half, ends = u["width"] / 2, [False, False]
    for w in walls:
        off = sorted(-(w[i] - u["x"]) * u["uy"] + (w[i + 1] - u["y"]) * u["ux"] for i in (0, 2))
        lo, hi = _span(u, w)
        if _line_up(u, _direction(w)):
            if min(abs(off[0]), abs(off[1])) <= NICHE and min(half, hi) - max(-half, lo) > 0.5 * u["width"]:
                return None
        elif hi - lo < 0.1 * (off[1] - off[0]) and off[0] <= FACE_TOL and off[1] >= -FACE_TOL:
            for k, end in enumerate((-half, half)):
                ends[k] = ends[k] or abs((lo + hi) / 2 - end) <= w[4] / 2 + FACE_TOL
    return (0.0, max(0.1, u["depth"])) if all(ends) else None


def _span(u, w):
    """Where a wall starts and ends along the door, measured from its middle."""
    return sorted(((w[0] - u["x"]) * u["ux"] + (w[1] - u["y"]) * u["uy"], (w[2] - u["x"]) * u["ux"] + (w[3] - u["y"]) * u["uy"]))


def _direction(w):
    L = math.hypot(w[2] - w[0], w[3] - w[1]) or 1.0
    return (w[2] - w[0]) / L, (w[3] - w[1]) / L


def _wall_share(u, walls):
    """Share of the unit's width with a wall drawn through it."""
    half, total = u["width"] / 2, 0.0
    for w in walls:
        if not _line_up(u, _direction(w)):
            continue
        off = -((w[0] + w[2]) / 2 - u["x"]) * u["uy"] + ((w[1] + w[3]) / 2 - u["y"]) * u["ux"]
        if abs(off) > w[4] / 2 + FACE_TOL:
            continue
        t = _span(u, w)
        total += max(0.0, min(half, t[1]) - max(-half, t[0]))
    return total / u["width"]
