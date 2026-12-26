"""How sure are we about each detected door and window? Metres, Y up.

Detection decides what it sees; this looks again at the drawing around every opening and
measures the evidence for it. detect.py then keeps the likely ones in the plan (flagging the
doubtful) and returns the unlikely ones separately, as suggestions for the designer.
"""
import math
import re

PAR_TOL = math.sin(math.radians(3.0))
BAND_SLACK = 0.06          # lines this far outside the wall's faces still belong to the opening
OFFSET_STEP = 0.015        # lines closer together than this count as one drawn line
TAG_M = 1.2                # a schedule tag (D1, W2) this close belongs to the opening
_TAG = re.compile(r"^\W*(?:(?P<door>(?:[DM]|SD|FD|GD|MD|TLM|FM)\W?\d+)|(?P<window>(?:[WCV]|SW|FW|GW|KW)\W?\d+))\w{0,2}\W*$", re.I)
SIDE_M = 0.35              # how far beyond the wall face to look for a room on each side


class Scene:
    """What the evidence is read from.

    lines      [(x1, y1, x2, y2, source)]  source: "window" | "door" | "wall" | "other"
    arcs       [(cx, cy, r, sweep, sx, sy, ex, ey, source, open_end or None)]
    raw_walls  walls as drawn, before openings joined the pieces around their gaps
    walls      final walls; rooms: find_rooms output
    texts      [(x, y, text)]
    """

    def __init__(self, lines, arcs, raw_walls, walls, rooms, texts=()):
        self.lines, self.arcs = lines, arcs
        self.raw_walls, self.walls, self.rooms = raw_walls, walls, rooms
        self.has_window_lines = any(s[4] == "window" for s in lines)
        self.shared_layer = any(_quarter(a) and a[8] == "window" for a in arcs)   # doors drawn on the window layer
        self.tags = [(x, y, m.lastgroup) for x, y, t in texts for m in [_TAG.match(t or "")] if m]
        self._cells = {}
        for i, s in enumerate(lines):
            for c in _cells_of(min(s[0], s[2]), min(s[1], s[3]), max(s[0], s[2]), max(s[1], s[3])):
                self._cells.setdefault(c, []).append(i)

    def lines_near(self, x, y, r):
        ids = {i for c in _cells_of(x - r, y - r, x + r, y + r) for i in self._cells.get(c, ())}
        return [self.lines[i] for i in ids]

    def room_at(self, x, y):
        for k, room in enumerate(self.rooms):
            if _in_polygon(x, y, room["polygon_m"]):
                return k
        return None


def _cells_of(x0, y0, x1, y1, size=2.0):
    return [(i, j) for i in range(math.floor(x0 / size), math.floor(x1 / size) + 1)
            for j in range(math.floor(y0 / size), math.floor(y1 / size) + 1)]


def _in_polygon(x, y, poly):
    inside, j = False, len(poly) - 1
    for i in range(len(poly)):
        (xi, yi), (xj, yj) = poly[i], poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def _union(spans):
    total, end = 0.0, -math.inf
    for lo, hi in sorted(spans):
        lo = max(lo, end)
        if hi > lo:
            total += hi - lo
            end = hi
    return total


def _dist_seg(px, py, w):
    dx, dy = w[2] - w[0], w[3] - w[1]
    l2 = dx * dx + dy * dy
    u = max(0.0, min(1.0, ((px - w[0]) * dx + (py - w[1]) * dy) / l2)) if l2 else 0.0
    return math.hypot(px - (w[0] + u * dx), py - (w[1] + u * dy))


def _face_dist(px, py, walls):
    """Distance from a point to the nearest wall's face (0 inside a wall)."""
    return min((max(0.0, _dist_seg(px, py, w) - w[4] / 2.0) for w in walls), default=9.0)


def _quarter(a):
    return 80.0 <= a[3] <= 100.0 and 0.5 <= a[2] <= 1.3


def evidence(op, scene, others=()):
    """One opening -> the measurements the score is built from (plain numbers)."""
    width = max(op["width"], 0.05)
    wall = scene.walls[op["wall_index"]] if op.get("wall_index") is not None else None
    if op["type"] == "door" and op.get("chord"):       # a door's own doorway line is exact
        c = op["chord"]
        dx, dy = c[2] - c[0], c[3] - c[1]
    else:
        dx, dy = wall[2] - wall[0], wall[3] - wall[1]
    n = math.hypot(dx, dy) or 1.0
    ux, uy = dx / n, dy / n
    thick = wall[4] if wall else 0.15
    x, y, half = op["x"], op["y"], width / 2.0
    band = thick / 2.0 + BAND_SLACK

    # Lines running along the opening, grouped by how far off the centre line they are.
    along, caps = {}, [False, False]
    over = mid = 0
    for s in scene.lines_near(x, y, half + 0.3):
        sx, sy = s[2] - s[0], s[3] - s[1]
        L = math.hypot(sx, sy)
        if L < 0.03:
            continue
        t1, t2 = (s[0] - x) * ux + (s[1] - y) * uy, (s[2] - x) * ux + (s[3] - y) * uy
        o1, o2 = -(s[0] - x) * uy + (s[1] - y) * ux, -(s[2] - x) * uy + (s[3] - y) * ux
        if abs(ux * sy - uy * sx) <= PAR_TOL * L:
            off = (o1 + o2) / 2.0
            lo, hi = max(-half, min(t1, t2)), min(half, max(t1, t2))
            if abs(off) > band or hi - lo < 0.05:
                continue
            along.setdefault(round(off / OFFSET_STEP), []).append((lo, hi, s[4]))
            if min(t1, t2) < -half - 0.3 and max(t1, t2) > half + 0.3:
                over += 1
        elif abs(ux * sx + uy * sy) <= PAR_TOL * L:      # a jamb line across the wall at one end
            if min(o1, o2) < 0.02 and max(o1, o2) > -0.02 and L <= thick + 0.3:
                t = (t1 + t2) / 2.0
                for k, end in enumerate((-half, half)):
                    if abs(t - end) <= 0.08:
                        caps[k] = True
                mid += abs(t) < half - 0.1                # a panel's end or a mullion inside the opening
    cover = {k: _union([(a, b) for a, b, _ in v]) / width for k, v in along.items()}
    by_source = {}
    for v in along.values():
        for a, b, src in v:
            by_source.setdefault(src, []).append((a, b))
    src_cover = {src: _union(v) / width for src, v in by_source.items()}

    raw = []
    for w in scene.raw_walls:
        L = math.hypot(w[2] - w[0], w[3] - w[1])
        if L < 1e-6 or abs(ux * (w[3] - w[1]) - uy * (w[2] - w[0])) > 0.05 * L:
            continue
        off = -((w[0] + w[2]) / 2.0 - x) * uy + ((w[1] + w[3]) / 2.0 - y) * ux
        if abs(off) > w[4] / 2.0 + 0.05:
            continue
        t1, t2 = (w[0] - x) * ux + (w[1] - y) * uy, (w[2] - x) * ux + (w[3] - y) * uy
        lo, hi = max(-half, min(t1, t2)), min(half, max(t1, t2))
        if hi > lo:
            raw.append((lo, hi))

    reach = thick / 2.0 + SIDE_M
    sides = [scene.room_at(x - uy * d, y + ux * d) for d in (reach, -reach)]
    jambs = [_face_dist(x + ux * t, y + uy * t, scene.raw_walls) for t in (-half, half)]

    swings = [a for a in scene.arcs if _quarter(a)]
    own = [a for a in swings if min(
        math.hypot((a[0] + a[4]) / 2 - x, (a[1] + a[5]) / 2 - y),
        math.hypot((a[0] + a[6]) / 2 - x, (a[1] + a[7]) / 2 - y)) <= max(0.35, half * 0.75)]
    if op.get("part_swing"):                            # swings.py read it from an arc that isn't a quarter circle
        hinge = op["chord"][:2]
        own = [(*a[:9], 0) for a in scene.arcs if a[3] >= 25 and math.hypot(a[0] - hinge[0], a[1] - hinge[1]) <= 0.02]
    swing_near = min((math.hypot(a[0] - x, a[1] - y) for a in swings), default=9.0)
    best = min(own, key=lambda a: math.hypot(a[0] - x, a[1] - y)) if own else None

    tag = min(((math.hypot(tx - x, ty - y), kind) for tx, ty, kind in scene.tags), default=(9.0, None))

    return {
        "type": op["type"], "sliding": bool(op.get("sliding")), "panel_steps": op.get("panel_steps", 0), "width": round(width, 3), "thick": round(thick, 3), "leaves": op.get("leaves", 1),
        "lines": len(cover), "full_lines": sum(c >= 0.9 for c in cover.values()),
        "part_lines": sum(0.3 <= c <= 0.8 for c in cover.values()),
        "inner_lines": sum(c >= 0.3 and abs(k * OFFSET_STEP) < thick / 2.0 - 0.02 for k, c in cover.items()),
        "cover_window": round(src_cover.get("window", 0.0), 2), "cover_door": round(src_cover.get("door", 0.0), 2),
        "cover_wall": round(src_cover.get("wall", 0.0), 2), "cover_other": round(src_cover.get("other", 0.0), 2),
        "run_past": over, "caps": sum(caps), "cross_mid": mid, "plan_windows": scene.has_window_lines, "shared_layer": scene.shared_layer,
        "tag": tag[1] if tag[0] <= TAG_M + half else None, "wall_under": round(_union(raw) / width, 2),
        "jamb_near": round(min(jambs), 2), "jamb_far": round(max(jambs), 2),
        "rooms": len({s for s in sides if s is not None}),
        "same_room": sides[0] is not None and sides[0] == sides[1],
        "swings": len(own), "swing_near": round(swing_near, 2),
        "swing_source": best[8] if best else None, "leaf_drawn": bool(best and best[9] is not None),
        "hinge_off_wall": round(_face_dist(best[0], best[1], scene.raw_walls), 2) if best else None,
        "near_opening": round(min((math.hypot(o["x"] - x, o["y"] - y) for o in others), default=9.0), 2),
    }


def evidence_for(openings, scene):
    return [evidence(o, scene, [p for p in openings if p is not o]) for o in openings]


# ── the score ─────────────────────────────────────────────────────────────
# Every check is worth points for or against (log-odds). The points are not chosen by hand:
# benchmark/fit_confidence.py measures them on practice drawings plus our own labelled plans.
# name: (test, what to tell the designer when it is true, ... when it is false)
WINDOW_CHECKS = {
    "window_layer": (lambda e: e["cover_window"] >= 0.5, None, "its lines aren't on the window layer"),
    "window_tag": (lambda e: e["tag"] == "window", None, None),
    "door_tag": (lambda e: e["tag"] == "door", "a door number is written next to it", None),
    "five_lines": (lambda e: e["full_lines"] >= 5, None, None),
    "four_lines": (lambda e: e["full_lines"] == 4 and e["inner_lines"] >= 2, None, None),
    "glass_inside": (lambda e: e["inner_lines"] >= 1, None, "no glass line inside the wall"),
    "panel_lines": (lambda e: e["full_lines"] in (3, 4) and e["inner_lines"] <= 1, "drawn like sliding panels", None),
    "both_jambs": (lambda e: e["caps"] == 2, None, "the opening's ends aren't closed"),
    "no_jamb": (lambda e: e["caps"] == 0, "the opening's ends aren't closed", None),
    "swing_here": (lambda e: e["swings"] > 0, "a door swing is drawn here", None),
    "swing_close": (lambda e: e["swing_near"] < 1.2, "a door swing is right next to it", None),
    "crowded": (lambda e: e["near_opening"] < 0.6, "very close to another opening", None),
    "between_rooms": (lambda e: e["rooms"] == 2, "it is between two rooms, not on an outside wall", None),
    "solid_wall": (lambda e: e["wall_under"] >= 0.5, "the wall isn't cut here", None),
    "narrow": (lambda e: e["width"] < 0.45, "very narrow", None),
}
# Drawings come in three styles, and the same evidence is worth different points in each:
#   shared    doors and windows share one layer, so a line on it may be either
#   separate  windows have a layer of their own
#   plain     no window layer anywhere: only the shape of the lines can tell
SEPARATE_WINDOW_CHECKS = {k: v for k, v in WINDOW_CHECKS.items() if k not in ("five_lines", "four_lines")}
PLAIN_WINDOW_CHECKS = {k: WINDOW_CHECKS[k] for k in (
    "glass_inside", "both_jambs", "no_jamb", "swing_here", "swing_close", "crowded", "solid_wall", "narrow")}
DOOR_CHECKS = {
    "both_jambs": (lambda e: e["caps"] == 2, None, "the doorway's ends aren't drawn"),
    "no_jamb": (lambda e: e["caps"] == 0, "the doorway's ends aren't drawn", None),
    "leaf": (lambda e: e["leaf_drawn"], None, "no door leaf is drawn"),
    "opening_layer": (lambda e: e["swing_source"] in ("door", "window"), None, "its swing isn't on a door layer"),
    "door_tag": (lambda e: e["tag"] == "door", None, None),
    "window_tag": (lambda e: e["tag"] == "window", "a window number is written next to it", None),
    "narrow": (lambda e: e["width"] < 0.6, "very narrow for a door", None),
    "solid_wall": (lambda e: e["wall_under"] >= 0.1, "the wall isn't cut here", None),
    "many_lines": (lambda e: e["lines"] >= 4, "other lines run through the doorway", None),
    "off_wall": (lambda e: e["hinge_off_wall"] is None or e["hinge_off_wall"] > 0.3, "its hinge isn't on a wall", None),
    "far_jamb": (lambda e: e["jamb_far"] > 0.4, "its far side doesn't reach a wall", None),
    "same_room": (lambda e: e["same_room"], "the same room is on both sides", None),
    "crowded": (lambda e: e["near_opening"] < 0.6, "very close to another opening", None),
}
# A sliding door has no swing or leaf; it was recognised by its panels (sliding.py).
SLIDING_CHECKS = {
    "opening_layer": (lambda e: max(e["cover_window"], e["cover_door"]) >= 0.5, None, "it isn't on a door or window layer"),
    "both_jambs": (lambda e: e["caps"] == 2, None, "the opening's ends aren't closed"),
    "far_jamb": (lambda e: e["jamb_far"] > 0.4, "one side doesn't reach a wall", None),
    "narrow": (lambda e: e["width"] < 0.75, "very narrow for a sliding door", None),
}

# Points, from `python fit_confidence.py fit`. "base" is where every opening starts.
DOOR_POINTS = {       # 2902 doors, 2787 yes
    "base": 1.34, "both_jambs": 1.82, "no_jamb": -1.12, "leaf": 1.0, "opening_layer": 1.47,
    "door_tag": 0.32, "window_tag": -0.82, "narrow": -0.6, "solid_wall": 0.32, "many_lines": -1.32,
    "off_wall": 0.2, "far_jamb": -0.9, "same_room": 0.08, "crowded": -1.77}
SLIDING_POINTS = {       # 579 doors, 550 yes
    "base": 0.64, "opening_layer": 2.54, "both_jambs": 0.56, "far_jamb": -0.51, "narrow": -0.46}
SHARED_POINTS = {       # 1814 windows, 1048 yes
    "base": -4.44, "window_layer": 3.46, "window_tag": 2.15, "door_tag": -0.91, "five_lines": 2.88,
    "four_lines": 1.09, "glass_inside": 0.94, "panel_lines": -0.08, "both_jambs": 0.69, "no_jamb": -0.09,
    "swing_here": -0.94, "swing_close": -0.54, "crowded": -0.18, "between_rooms": -0.63,
    "solid_wall": -1.24, "narrow": 0.1}
SEPARATE_POINTS = {       # 354 windows, 197 yes
    "base": -1.14, "window_layer": 2.67, "window_tag": -0.59, "door_tag": -0.38, "glass_inside": 0.77,
    "panel_lines": -0.07, "both_jambs": 0.78, "no_jamb": -0.06, "swing_here": -0.71, "swing_close": -1.55,
    "crowded": -1.16, "between_rooms": -0.16, "solid_wall": -0.98, "narrow": -1.17}
PLAIN_POINTS = {       # 208 windows, 29 yes
    "base": -2.92, "glass_inside": 1.88, "both_jambs": 2.83, "no_jamb": -1.04, "swing_here": -0.04,
    "swing_close": -1.52, "crowded": -1.06, "solid_wall": -0.19, "narrow": -0.33}
REALLY_DOOR_POINTS = {       # 2376 windows, 262 yes
    "base": -2.86, "window_layer": 0.3, "window_tag": -1.25, "door_tag": 0.83, "five_lines": -2.46,
    "four_lines": -1.19, "glass_inside": -0.19, "panel_lines": -0.82, "both_jambs": 0.18, "no_jamb": 0.63,
    "swing_here": 1.65, "swing_close": 2.16, "crowded": 0.32, "between_rooms": 0.23, "solid_wall": -0.13,
    "narrow": 0.45}      # for a "window": is it a door after all?

HIGH = 0.8                   # at least this: sure, nothing to check
# Below this an opening is only suggested, not put in the plan. Gentler where windows have their own
# layer: our own plans are like that, and hold a few real windows drawn with only two plain lines.
LOW = {"door": 0.2, "shared": 0.2, "separate": 0.14, "plain": 0.2}
MAYBE_DOOR, MAYBE_BELOW = 0.5, 0.3      # say "may be a door" only when the window itself is this unlikely


def style(e):
    return "plain" if not e["plan_windows"] else "shared" if e["shared_layer"] else "separate"


def _tables(e):
    if e["type"] == "door":
        return (SLIDING_CHECKS, SLIDING_POINTS) if e.get("sliding") else (DOOR_CHECKS, DOOR_POINTS)
    return {"shared": (WINDOW_CHECKS, SHARED_POINTS), "separate": (SEPARATE_WINDOW_CHECKS, SEPARATE_POINTS),
            "plain": (PLAIN_WINDOW_CHECKS, PLAIN_POINTS)}[style(e)]


def _probability(e, checks, points):
    total = points["base"] + sum(points[k] for k, (test, *_) in checks.items() if test(e))
    return 1.0 / (1.0 + math.exp(-total))


def reader_score(p, kind="door"):
    """A door or window only the line reader saw (readerdoors.py, readerwindows.py). Never sure: it always asks for a look."""
    return {"confidence": round(min(p, HIGH - 0.01), 2), "confidence_level": "medium",
            "reasons": [f"read from its lines by the trained reader; the usual {kind} marks are missing"]}


def score(e):
    """Evidence -> {"confidence": 0..1, "confidence_level", "reasons": [...], "maybe": "door"?}.
    `confidence` is the share of openings like this one that were right in the labelled drawings."""
    checks, points = _tables(e)
    p = _probability(e, checks, points)
    low = LOW["door" if e["type"] == "door" else style(e)]
    out = {"confidence": round(p, 2), "confidence_level": "high" if p >= HIGH else "low" if p < low else "medium",
           "reasons": []}
    if out["confidence_level"] == "high":
        return out
    against = []
    for k, (test, if_true, if_false) in checks.items():
        hit, w = test(e), points[k]
        if hit and w < 0 and if_true:
            against.append((-w, if_true))
        elif not hit and w > 0 and if_false:
            against.append((w, if_false))
    out["reasons"] = list(dict.fromkeys(t for _, t in sorted(against, key=lambda r: -r[0])))[:3]
    if e["type"] == "window" and p < MAYBE_BELOW:
        d = _probability(e, WINDOW_CHECKS, REALLY_DOOR_POINTS)
        if d >= MAYBE_DOOR:
            out["maybe"] = "door"
    return out
