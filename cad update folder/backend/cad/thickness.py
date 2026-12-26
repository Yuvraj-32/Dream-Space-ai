"""How thick each wall is drawn.

Joining wall pieces (walls.py, gaps.py) keeps the largest thickness on the way, which is right for
deciding what belongs together, but lets one short thick stretch thicken a whole wall. Once the doors
and windows are known, this looks again at the pieces each wall was drawn with and takes the thickness
of most of its solid length. All in metres."""
import math

FLANK = 0.3            # m of thicker wall on both sides: what is between is a window or a niche, not the wall
SOLID_MIN = 0.3        # m of drawn wall needed to say anything
THIN = 0.09            # m: thinner than a built wall, so inner lines of one, or window sashes: not believed
PARALLEL = 0.035       # sine of 2 degrees


def _profile(wall, pieces, holes):
    """[(length, thickness)] along the wall, holes left out. Where pieces lie over each other the thickest
    counts: a thinner one is a finish line inside the wall."""
    x1, y1, x2, y2, t = wall
    L = math.hypot(x2 - x1, y2 - y1)
    if L < 1e-6:
        return []
    ux, uy = (x2 - x1) / L, (y2 - y1) / L
    spans = []
    for ax, ay, bx, by, pt in pieces:
        d = math.hypot(bx - ax, by - ay)
        if d < 1e-6 or pt > t + 0.01 or abs((bx - ax) * uy - (by - ay) * ux) > PARALLEL * d:
            continue
        if abs(((ay + by) / 2 - y1) * ux - ((ax + bx) / 2 - x1) * uy) > t / 2 + 0.02:
            continue
        s = sorted(((ax - x1) * ux + (ay - y1) * uy, (bx - x1) * ux + (by - y1) * uy))
        if min(s[1], L) - max(s[0], 0.0) > 1e-3:
            spans.append((max(s[0], 0.0), min(s[1], L), pt))
    cuts = [((x - x1) * ux + (y - y1) * uy - w / 2, (x - x1) * ux + (y - y1) * uy + w / 2) for x, y, w in holes]
    at = sorted({v for s in spans for v in s[:2]} | {v for c in cuts for v in c})
    out = []
    for lo, hi in zip(at, at[1:]):
        mid = (lo + hi) / 2.0
        over = [pt for a, b, pt in spans if a < mid < b]
        if over and not any(a < mid < b for a, b in cuts):
            out.append((hi - lo, max(over)))
    return out


def solid_thickness(wall, pieces, holes=()):
    """wall: (x1, y1, x2, y2, t); pieces: the same shape, as drawn; holes: (x, y, width) of its openings."""
    prof = _profile(wall, pieces, holes)
    solid = []
    for i, (d, t) in enumerate(prof):
        thicker = lambda part: sum(e for e, u in part if u > t + 0.015)                       # noqa: E731
        if thicker(prof[:i]) < FLANK or thicker(prof[i + 1:]) < FLANK:
            solid.append((t, d))
    total = sum(d for _, d in solid)
    if total < SOLID_MIN:
        return wall[4]
    done = 0.0
    for t, d in sorted(solid, reverse=True):
        done += d
        if done >= total / 2.0:
            return t if t >= THIN else wall[4]


def redraw(walls, pieces, openings):
    """The walls with the thickness they are drawn with; openings carry wall_index (attach_indices)."""
    holes = {}
    for o in openings:
        holes.setdefault(o["wall_index"], []).append((o["x"], o["y"], o["width"]))
    return [(*w[:4], solid_thickness(tuple(w[:5]), pieces, holes.get(i, ())), *w[5:]) for i, w in enumerate(walls)]
