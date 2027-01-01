"""Windows with open shutters in pictures of plans. The image model sees their swinging leaves and calls them doors.

The drawing itself shows the difference: a doorway is clear, a window has its glass and sill lines running through
the wall. A sliding door has such lines too, but no leaf standing out from the wall.
"""
import math

import cv2
import numpy as np

from snap_openings import clean_drawing

CLEAR = 0.5              # share of the gap's middle where at least two lines cross: below it the gap is a doorway
SWING = 0.9              # share of a leaf's swing that is drawn (furniture beside a sliding door reaches about 0.8)


def shuttered_windows(result, image_path):
    """Turns doors that are windows with shutters into windows, in place. Returns how many."""
    dark = clean_drawing(result, image_path)
    if dark is None:
        return 0
    walls, changed = {w["id"]: w for w in result.get("walls", [])}, 0
    for o in result.get("openings", []):
        wall = walls.get(o.get("wall_id"))
        if o.get("type") != "door" or o.get("door_style") or wall is None:
            continue
        crossed, swing = look(dark, wall, o["x"], o["y"], float(o.get("width_px") or 0))
        if crossed >= CLEAR and swing >= SWING:
            o["type"] = "window"
            changed += 1
    return changed


def look(dark, wall, x, y, width):
    """(share of the gap's middle with two or more lines across, how much of a leaf's swing is drawn: 0 to 1)."""
    length = math.hypot(wall["x2"] - wall["x1"], wall["y2"] - wall["y1"])
    if length < 1 or width < 8:
        return 0.0, 0.0
    ux, uy = (wall["x2"] - wall["x1"]) / length, (wall["y2"] - wall["y1"]) / length
    t = (x - wall["x1"]) * ux + (y - wall["y1"]) * uy
    x, y = wall["x1"] + ux * t, wall["y1"] + uy * t
    reach = max(6.0, 0.9 * (wall.get("thickness") or 10))

    def row(along, offsets):
        px = np.clip(np.rint(x + ux * along - uy * offsets).astype(int), 0, dark.shape[1] - 1)
        py = np.clip(np.rint(y + uy * along + ux * offsets).astype(int), 0, dark.shape[0] - 1)
        return dark[py, px]

    across = np.arange(-reach, reach + 0.5, 0.5)
    lines = []
    for along in np.linspace(-0.3, 0.3, 25) * width:
        v = row(along, across)
        lines.append(int((v[1:] & ~v[:-1]).sum() + v[0]))
    crossed = float(np.mean(np.array(lines) >= 2))

    if crossed < CLEAR:
        return crossed, 0.0                                  # a doorway: no need to look for the leaf

    # The swing: part of a circle around a hinge at one end of the gap, standing out on one side of the wall.
    turn = np.radians(np.arange(25, 76, 2.5))
    near = cv2.dilate(dark.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    hinge, depth, radius = (v.ravel()[:, None] for v in np.meshgrid(
        np.arange(0.35, 0.75, 0.025) * width, np.linspace(0, 1.5 * reach, 9), np.arange(0.3, 1.1, 0.02) * width))
    best = 0.0
    for side in (-1, 1):
        for end in (-1, 1):
            along, off = end * (hinge - radius * np.cos(turn)), side * (depth + radius * np.sin(turn))
            px = np.rint(x + ux * along - uy * off).astype(int)
            py = np.rint(y + uy * along + ux * off).astype(int)
            inside = (px >= 0) & (py >= 0) & (px < dark.shape[1]) & (py < dark.shape[0])
            hit = near[np.clip(py, 0, dark.shape[0] - 1), np.clip(px, 0, dark.shape[1] - 1)] & inside
            best = max(best, float(hit.mean(axis=1).max()))
    return crossed, best
