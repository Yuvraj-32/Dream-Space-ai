"""Furniture drawn on the wall layer: its lines must not be paired into walls. Metres.

Walls are drawn straight into the plan. A hob, a sink, a bed or a car is a small block placed in it, whatever layer
its lines are on. Columns and lift shafts can be blocks too, and stay.
"""
import bisect
import math

SMALL = (0.25, 1.5)         # m, shorter side from, longer side to: a fitting such as a sink
SMALL_INSIDE = 0.025        # ... with something drawn inside its outline, clear of it (a column has only a cross)
LARGE = 6.0                 # m, longest side of a bed, a sofa or a car
LARGE_BENDS = 12            # ... which has this many curved or slanted lines; a lift shaft has the two of its cross
LARGE_SHARE = 0.3           # ... making up this share of all its lines
CUPBOARD = ((0.45, 0.8), (0.8, 4.0))         # m, its depth and its length
STROKE, STROKES = (0.2, 0.7), 8              # m, lengths of the strokes inside, and how many
SLAT = (0.06, 1.0)         # m, sides of a closed slat: a hanger, a louvre, a baluster; no wall is that small


def furniture_lines(records, members, inserts, taken, scale):
    """Numbers of the records that are furniture. taken: those of door and window symbols; scale: metres per unit."""
    members, found = set(members), set()
    for ins in inserts:
        own = [i for i in range(ins.start, ins.end) if i in members and records[i].segs and records[i].kind != "HATCH"]
        if own and not any(i in taken for i in own) and _is_furniture([records[i] for i in own], scale):
            found.update(own)
    found.update(i for i in members if i not in taken and _is_slat(records[i], scale))
    return found | _cupboards(records, members - taken, scale)


def _cupboards(records, members, scale):
    """A closed box as deep as a cupboard, full of short strokes: clothes on a rail. The box and all inside it."""
    boxes, parts = [], []
    for i in members:
        r = records[i]
        if not r.segs or r.kind == "HATCH":
            continue
        size = max(r.bbox[2] - r.bbox[0], r.bbox[3] - r.bbox[1]) * scale
        if size <= CUPBOARD[1][1]:
            parts.append((r.bbox[0], i, size))
            sides = _rectangle(r, scale)
            if sides and all(lo <= s <= hi for s, (lo, hi) in zip(sides, CUPBOARD)):
                boxes.append(i)
    parts.sort()
    found, edge = set(), 0.01 / scale
    for b in boxes:
        x0, y0, x1, y1 = records[b].bbox
        inside, strokes = [], 0
        for k in range(bisect.bisect_left(parts, (x0 - edge,)), len(parts)):
            x, i, size = parts[k]
            if x > x1:
                break
            o = records[i].bbox
            if i != b and o[1] >= y0 - edge and o[2] <= x1 + edge and o[3] <= y1 + edge:
                inside.append(i)
                strokes += STROKE[0] <= size <= STROKE[1]
        if strokes >= STROKES:
            found.update(inside + [b])
    return found


def _is_furniture(recs, scale):
    x0, y0 = min(r.bbox[0] for r in recs), min(r.bbox[1] for r in recs)
    x1, y1 = max(r.bbox[2] for r in recs), max(r.bbox[3] for r in recs)
    short, long = sorted(((x1 - x0) * scale, (y1 - y0) * scale))
    if long > LARGE or short < SMALL[0]:
        return False
    if long <= SMALL[1]:
        edge = SMALL_INSIDE / scale
        if any(r.bbox[0] > x0 + edge and r.bbox[1] > y0 + edge and r.bbox[2] < x1 - edge and r.bbox[3] < y1 - edge
               for r in recs):
            return True
    lines = [(math.hypot(s[2] - s[0], s[3] - s[1]), math.degrees(math.atan2(s[3] - s[1], s[2] - s[0])) % 90.0)
             for r in recs for s in r.segs]
    along = {}
    for length, angle in lines:                              # the block may be placed at any angle
        key = round(angle) % 90
        along[key] = along.get(key, 0.0) + length
    main = max(along, key=along.get)
    bent = [length for length, angle in lines if 5.0 < abs((angle - main + 45.0) % 90.0 - 45.0)]
    return len(bent) >= LARGE_BENDS and sum(bent) >= LARGE_SHARE * sum(length for length, _ in lines)


def _rectangle(r, scale):
    """(short side, long side) in metres of a closed shape with four sides, or None."""
    if r.kind not in ("LWPOLYLINE", "POLYLINE") or not r.segs or len(r.segs) != 4:
        return None
    first, last = r.segs[0], r.segs[-1]
    if math.hypot(first[0] - last[2], first[1] - last[3]) * scale > 0.005:
        return None
    sides = sorted(math.hypot(s[2] - s[0], s[3] - s[1]) * scale for s in r.segs)
    return sides[1], sides[3]


def _is_slat(r, scale):
    sides = _rectangle(r, scale)
    return sides is not None and sides[0] <= SLAT[0] and sides[1] <= SLAT[1]
