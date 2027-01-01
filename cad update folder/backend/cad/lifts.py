"""Lift doors. They are drawn as thin lines in the shaft's wall, just like glass, and come out as windows. Metres.

A lift car is a box with a double outline that fills its shaft: a wall stands close to it on all four sides. A table
under a window has the double outline too, but no walls around it.
"""
import math

CAR = (0.9, 2.6)           # m, sides of a lift car
OUTLINE = 0.15             # m, at most between its two outlines
SHAFT = 0.45               # m, at most from the car to the wall around it
DOOR = (0.6, 1.6)          # m, width of a lift door


def is_box(record):
    """Is it one closed line with four sides, straight up and across?"""
    return (record.kind in ("LWPOLYLINE", "POLYLINE") and record.segs is not None and len(record.segs) == 4
            and all(min(abs(s[2] - s[0]), abs(s[3] - s[1])) <= 0.01 * max(abs(s[2] - s[0]), abs(s[3] - s[1])) for s in record.segs))


def cars(boxes):
    """boxes: (x0, y0, x1, y1) of closed rectangles. Those with a second outline just inside."""
    boxes = [b for b in boxes if all(CAR[0] <= s <= CAR[1] for s in (b[2] - b[0], b[3] - b[1]))]
    return [a for a in boxes if any(all(0.005 <= d <= OUTLINE for d in (b[0] - a[0], b[1] - a[1], a[2] - b[2], a[3] - b[3]))
                                    for b in boxes)]


def lift_doors(boxes, walls, openings, outside):
    """Turns windows between a lift car and the inside of the building into doors, in place. Returns how many.
    outside: tells whether an opening is in an outside wall."""
    changed = 0
    for car in cars(boxes):
        if not all(_wall_beside(car, side, walls) for side in range(4)):
            continue
        for o in openings:
            if o["type"] == "window" and DOOR[0] <= o["width"] <= DOOR[1] and _faces(car, o) and not outside(o):
                o.update(type="door", sliding=True, panels=2, panel_steps=1)
                changed += 1
    return changed


def _wall_beside(car, side, walls):
    """Is there a wall along most of this side of the car? Sides: left, bottom, right, top."""
    k = side % 2                                             # 0: a wall running up, 1: a wall running across
    lo, hi = car[1 - k], car[3 - k]
    covered = []
    for w in walls:
        if abs(w[k] - w[k + 2]) > 0.05:
            continue
        gap = (car[side] - w[k]) * (1 if side < 2 else -1) - w[4] / 2
        if -0.05 <= gap <= SHAFT:
            a, b = sorted((w[1 - k], w[3 - k]))
            covered.append((max(a, lo), min(b, hi)))
    return sum(max(0.0, b - a) for a, b in covered) >= 0.6 * (hi - lo)


def _faces(car, o):
    """Does the opening stand right in front of the car?"""
    dx = max(car[0] - o["x"], 0.0, o["x"] - car[2])
    dy = max(car[1] - o["y"], 0.0, o["y"] - car[3])
    return math.hypot(dx, dy) <= SHAFT and (dx == 0.0 or dy == 0.0)
