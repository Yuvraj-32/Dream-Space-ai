"""Windows that are drawn like doors. Metres, Y up.

A sliding window has the same stepped panels as a sliding door, and a window with open sashes has the same
leaf and swing as a hinged door. What tells them apart is what the drawing says around them:

- the layer or symbol name, when the drawing keeps doors somewhere else. An office that puts everything on one
  "WINDOW" layer says nothing by it, so the name counts only when there is a door layer or symbol with doors in it
- the frame: a small block at each jamb, which the glass or the sashes stand between
- for a swing, the glass line: it crosses the opening inside the wall, where most doorways are clear

The name is the strong sign. The others are only believed when the same drawing shows its doors another way.
"""
import math

from .openings import _place
from .sliding import _direction, _line_up, _wall_beside, find_sliding, same_opening

NEAR_END = 0.11                     # m, how far from the jamb its frame block may lie
BLOCK_MIN, BLOCK_MAX = 0.015, 0.10  # m, size of a frame block along the wall
BAND = 0.20                         # m, how far from the opening's line its frame may lie
COVER = 0.8                         # share of a leaf's width the glass line must cross
SAME = 0.05                         # m, two readings of one unit
PLAIN_MIN = 3                       # swings drawn as plain doors, before others may be called sashes
MEET = 0.12                        # m, two sashes close this near each other
WINDOW_MIN, WINDOW_MAX = 0.3, 4.0   # m, width of a window
WIDTH_TOL = 0.3                     # m, a window found here already is about as wide
CELL = 0.5


class Lines:
    """Lines by place, to ask for those around a point."""

    def __init__(self, lines):
        self.short, self.long = {}, {}
        for s in lines:
            L = math.hypot(s[2] - s[0], s[3] - s[1])
            if BLOCK_MIN <= L <= BLOCK_MAX:
                self.short.setdefault(self._cell((s[0] + s[2]) / 2, (s[1] + s[3]) / 2), []).append(s)
            elif L > BLOCK_MAX:
                n = max(1, math.ceil(L / CELL))
                for c in {self._cell(s[0] + (s[2] - s[0]) * k / n, s[1] + (s[3] - s[1]) * k / n) for k in range(n + 1)}:
                    self.long.setdefault(c, []).append(s)

    @staticmethod
    def _cell(x, y):
        return math.floor(x / CELL), math.floor(y / CELL)

    def near(self, x, y, short):
        i, j = self._cell(x, y)
        cells = self.short if short else self.long
        return [s for a in (-1, 0, 1) for b in (-1, 0, 1) for s in cells.get((i + a, j + b), ())]


def _along(u, s):
    """A line seen from the opening: (from, to, distance to its side), or None when it isn't parallel to it."""
    L = math.hypot(s[2] - s[0], s[3] - s[1])
    if not L or not _line_up(u, ((s[2] - s[0]) / L, (s[3] - s[1]) / L)):
        return None
    t = sorted((s[i] - u["x"]) * u["ux"] + (s[i + 1] - u["y"]) * u["uy"] for i in (0, 2))
    off = -((s[0] + s[2]) / 2 - u["x"]) * u["uy"] + ((s[1] + s[3]) / 2 - u["y"]) * u["ux"]
    return t[0], t[1], off


def jamb_blocks(u, lines):
    """At how many of its two ends does the opening have a frame block? Its two sides along the wall are counted."""
    ends = 0
    for end in (-u["width"] / 2, u["width"] / 2):
        sides = set()
        for s in lines.near(u["x"] + end * u["ux"], u["y"] + end * u["uy"], True):
            a = _along(u, s)
            if a and abs(a[2]) <= BAND and a[0] >= end - NEAR_END and a[1] <= end + NEAR_END:
                sides.add(round(a[2] / 0.01))
        ends += len(sides) >= 2
    return ends


def window_units(units, window_lines, lines, openings, separate):
    """Which of these sliding units (from find_sliding) are windows: their numbers.
    separate: the drawing keeps its doors on another layer than its windows.
    Where the name says nothing, the units must be framed and be what this office draws for most of its windows."""
    named = find_sliding(window_lines) if separate else []
    out = {i for i, u in enumerate(units) if any(math.hypot(u["x"] - n["x"], u["y"] - n["y"]) <= SAME for n in named)}
    framed = {i for i, u in enumerate(units) if i not in out and jamb_blocks(u, lines) == 2}
    if framed:
        plain = sum(1 for o in openings if o["type"] == "window"
                    and not any(math.hypot(o["x"] - u["x"], o["y"] - u["y"]) <= u["width"] / 2 for u in units))
        if len(framed) >= 2 and len(framed) >= plain:
            out |= framed
    return out


def in_outside_wall(o, walls):
    """Is there nothing but open air on one side of this opening? A desk or a cupboard read as a window stands
    between other walls."""
    def beside(w):
        L = math.hypot(w[2] - w[0], w[3] - w[1]) or 1.0
        ux, uy = (w[2] - w[0]) / L, (w[3] - w[1]) / L
        t = min(max((o["x"] - w[0]) * ux + (o["y"] - w[1]) * uy, 0.0), L)
        return math.hypot(o["x"] - w[0] - t * ux, o["y"] - w[1] - t * uy), ux, uy

    if not walls:
        return True
    _, ux, uy = min(map(beside, walls))
    hit = set()
    for w in walls:
        dx, dy = w[2] - w[0], w[3] - w[1]
        turn = -uy * dy - ux * dx                         # the way out is (-uy, ux)
        if abs(turn) < 1e-9:
            continue
        out = ((w[0] - o["x"]) * dy - (w[1] - o["y"]) * dx) / turn
        at = ((w[0] - o["x"]) * ux + (w[1] - o["y"]) * uy) / turn
        if 0 <= at <= 1 and abs(out) > 0.4:
            hit.add(out > 0)
    return len(hit) < 2


def _leaf(arc, end):
    """A swing's opening when it closes at this end of its arc."""
    dx, dy = arc[end] - arc[0], arc[end + 1] - arc[1]
    L = math.hypot(dx, dy) or 1.0
    return {"x": arc[0] + dx / 2, "y": arc[1] + dy / 2, "ux": dx / L, "uy": dy / L, "width": L}


def _glass(u, lines, walls):
    """Does a line cross this leaf's opening inside the wall, clear of both faces?"""
    for w in walls:
        L = math.hypot(w[2] - w[0], w[3] - w[1])
        if not L or not _line_up(u, ((w[2] - w[0]) / L, (w[3] - w[1]) / L)):
            continue
        centre = _along(u, w)[2]
        if abs(centre) > w[4] / 2 + 0.05:
            continue
        for s in lines.near(u["x"], u["y"], False):
            a = _along(u, s)
            if (a and abs(a[2] - centre) <= 0.35 * w[4]
                    and min(a[1], u["width"] / 2) - max(a[0], -u["width"] / 2) >= COVER * u["width"]):
                return True
    return False


def sash_swings(arcs, window_arcs, lines, walls, separate):
    """The swings that belong to a window's open sash: {arc cut to 8 numbers: the sash's opening}.
    Each has the window's glass behind it, and is on a window layer or has the window's frame at its hinge.
    Some offices draw a door just so, with its frame and its closed leaf. So without a layer name the drawing
    must show both kinds: plain swings as well (its doors), and sashes that mostly close in pairs."""
    named = {a[:8] for a in window_arcs} if separate else set()
    out, unnamed = {}, {}
    for a in arcs:
        for end in (4, 6):
            if len(a) > 8 and a[8] == (end - 4) // 2:      # the leaf stands open at this end: it doesn't close here
                continue
            u = _leaf(a, end)
            if _glass(u, lines, walls):
                if a[:8] in named:
                    out[a[:8]] = u
                elif _framed_hinge(u, lines):
                    unnamed[a[:8]] = u
    plain = len({a[:8] for a in arcs} - set(out) - set(unnamed))
    paired = 2 * (len(unnamed) - len(sash_windows(list(unnamed.values()))))
    if plain >= max(PLAIN_MIN, len(unnamed) / 3) and paired >= len(unnamed) / 2:
        out.update(unnamed)
    return out


def sash_windows(sashes):
    """The windows these sashes belong to: two that close against each other are one window."""
    out, used = [], set()
    for i, a in enumerate(sashes):
        if i in used:
            continue
        tip = [(u["x"] + u["ux"] * u["width"] / 2, u["y"] + u["uy"] * u["width"] / 2) for u in sashes]
        mate = next((j for j in range(i + 1, len(sashes)) if j not in used and math.dist(tip[i], tip[j]) <= MEET
                     and a["ux"] * sashes[j]["ux"] + a["uy"] * sashes[j]["uy"] < -0.99), None)
        if mate is None:
            out.append(a)
            continue
        used.add(mate)
        b = sashes[mate]
        shift = (b["width"] - a["width"]) / 2
        out.append({**a, "x": tip[i][0] + shift * a["ux"], "y": tip[i][1] + shift * a["uy"], "width": a["width"] + b["width"]})
    return out


def place_windows(units, walls, openings):
    """Put these windows in the wall beside them, so that no later rule takes their gap for a door. One found
    there already stays when it is about as wide; otherwise the drawn unit is the better reading.
    Returns (walls, openings)."""
    for u in units:
        if not WINDOW_MIN <= u["width"] <= WINDOW_MAX:
            continue
        same = same_opening(u, openings)
        if any(o["type"] == "door" or abs(o["width"] - u["width"]) <= WIDTH_TOL for o in same):
            continue
        host = _wall_beside(u, [w for w in walls if _line_up(u, _direction(w))])
        if host is None:
            continue
        off = host[0]
        walls, placed = _place({"type": "window", "x": u["x"] - off * u["uy"], "y": u["y"] + off * u["ux"],
                                "width": u["width"]}, [list(w) for w in walls])
        walls = [tuple(w) for w in walls]
        if placed:
            openings = [o for o in openings if not any(o is s for s in same)] + [placed]
    return walls, openings


def _framed_hinge(u, lines):
    """A frame block just behind the hinge, inside the wall (an open door's own thickness is a single line there)."""
    sides, end = set(), -u["width"] / 2
    for s in lines.near(u["x"] + end * u["ux"], u["y"] + end * u["uy"], True):
        a = _along(u, s)
        if a and abs(a[2]) <= 2 * BAND and end - NEAR_END <= a[0] and a[1] <= end + 0.01:
            sides.add(round(a[2] / 0.01))
    return len(sides) >= 2
