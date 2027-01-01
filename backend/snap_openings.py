"""Puts the openings the image model found exactly where the picture draws them.

The model knows that there is a window, but often puts it half a metre off, makes it far too wide, or sees one wide
sliding window as two. In a clean drawing the ends are plain to see: the wall stops at a line (or a filled end) right
across it, glass lines run between two such ends, and a doorway is empty between them. Where the drawing does not
show that clearly (photos, rough scans), nothing is changed.
"""
import math

import cv2
import numpy as np

DARK = 235              # a drawn line is darker than this in its darkest colour (thin coloured lines are pale)
SHARP = 1200            # px, the longer side of a picture whose single lines can be read
INK = 0.3               # share of a drawing that is drawn on; more is a photo or a coloured plan
FACE = 0.25            # share of the wall's length along which its outer lines are drawn
END = 0.9               # share of the wall's thickness a line across it covers where the wall stops
GLASS = 0.85            # share of each third of a window along which a glass line is drawn
PANE = 0.45             # ... and by one and the same line
EDGE = 0.2             # share of the thickness at either side that belongs to the wall's own lines, not to glass
CLEAN = 0.1             # between glass and wall lines the paper shows; in a wall filled with a pattern it never does
OPEN = 0.9             # share of a doorway with nothing drawn in it
REACH = 1.5            # wall thicknesses to either side in which the wall's real place is looked for
NARROWEST = 2.0       # an opening is at least this many wall thicknesses wide
WIDEST = 1.3            # a window the model missed is at most this much wider or narrower than those it found


def clean_drawing(result, image_path):
    """Where the picture is drawn on (True) or blank paper (False), or None if it is no sharp drawing on white paper:
    in a small, shaded or photographed plan single lines can't be told apart."""
    img = cv2.imread(image_path)
    size = result.get("image_size") or {}
    if img is None or (size.get("width"), size.get("height")) != (img.shape[1], img.shape[0]) or max(img.shape) < SHARP:
        return None
    dark = img.min(axis=2) < DARK
    return dark if dark.mean() <= INK else None


def snap_openings(result, image_path):
    """Moves, resizes, joins and completes the openings in place. Returns how many were changed, joined or added."""
    dark = clean_drawing(result, image_path)
    if dark is None:
        return 0
    openings, gone, spare, sure, changed = result.get("openings", []), set(), [], [], 0
    for wall in result.get("walls", []):
        strip = _strip(dark, wall)
        if strip is None:
            continue
        glazed, empty = _stretches(strip)
        place = _placer(wall)
        mine = [(n, *place(o)) for n, o in enumerate(openings) if o.get("wall_id") == wall["id"] and not o.get("door_style")]
        taken = {}
        for n, a, b in mine:
            kinds = glazed if openings[n]["type"] == "window" else glazed + empty
            best = max(kinds, key=lambda s: min(b, s[1]) - max(a, s[0]), default=None)
            if best and min(b, best[1]) - max(a, best[0]) >= 0.5 * min(b - a, best[1] - best[0]):
                taken.setdefault(best, []).append(n)
        for stretch, found in taken.items():
            keep = max(found, key=lambda n: openings[n].get("confidence") or 0)
            if stretch in glazed:
                windows = [n for n in found if openings[n]["type"] == "window"]
                keep = max(windows or found, key=lambda n: openings[n].get("confidence") or 0)
                sure.append(stretch[1] - stretch[0])
            gone.update(n for n in found if n != keep)
            _move(openings[keep], wall, stretch)
            changed += len(found)
        for s in glazed:
            if s not in taken and not any(min(b, s[1]) > max(a, s[0]) for _, a, b in mine):
                spare.append((wall, s))
    for wall, s in spare:
        if len(sure) >= 2 and min(sure) / WIDEST <= s[1] - s[0] <= WIDEST * max(sure):
            o = {"id": "", "wall_id": wall["id"], "type": "window", "confidence": 0.5}
            _move(o, wall, s)
            if not any(math.hypot(o["x"] - p["x"], o["y"] - p["y"]) < (o["width_px"] + (p.get("width_px") or 0)) / 2
                       for n, p in enumerate(openings) if n not in gone):
                openings.append(o)
                changed += 1
    if changed:
        openings[:] = [o for n, o in enumerate(openings) if n not in gone]
        for n, o in enumerate(openings):
            o["id"] = f"opening_{n}"
    return changed


def _axis(wall):
    length = math.hypot(wall["x2"] - wall["x1"], wall["y2"] - wall["y1"])
    return length, (wall["x2"] - wall["x1"]) / (length or 1), (wall["y2"] - wall["y1"]) / (length or 1)


def _placer(wall):
    _, ux, uy = _axis(wall)

    def place(o):
        t, half = (o["x"] - wall["x1"]) * ux + (o["y"] - wall["y1"]) * uy, (o.get("width_px") or 0) / 2
        return t - half, t + half
    return place


def _move(o, wall, stretch):
    _, ux, uy = _axis(wall)
    t = (stretch[0] + stretch[1]) / 2
    o["x"], o["y"] = int(round(wall["x1"] + ux * t)), int(round(wall["y1"] + uy * t))
    o["width_px"] = round(float(stretch[1] - stretch[0]), 1)


def _strip(dark, wall):
    """The picture along the wall, straightened and cut to its thickness: one row per offset, one column per pixel."""
    length, ux, uy = _axis(wall)
    reach = max(8.0, REACH * (wall.get("thickness") or 10))
    if length < 3 * reach:
        return None
    along, off = np.arange(0, int(length) + 1), np.arange(-math.ceil(reach), math.ceil(reach) + 1)[:, None]
    px = np.rint(wall["x1"] + ux * along - uy * off).astype(int)
    py = np.rint(wall["y1"] + uy * along + ux * off).astype(int)
    inside = (px >= 0) & (py >= 0) & (px < dark.shape[1]) & (py < dark.shape[0])
    strip = dark[np.clip(py, 0, dark.shape[0] - 1), np.clip(px, 0, dark.shape[1] - 1)] & inside
    faces = _faces(strip)
    return None if faces is None else strip[faces[0]:faces[1] + 1]


def _faces(strip):
    """(first, last) row of the wall itself, without the furniture, sills and dimension lines beside it: where the
    lines across its ends start and stop, which are also long lines along it."""
    height = strip.shape[0]
    along = strip.mean(axis=1)
    along = np.maximum(along, np.maximum(np.r_[along[1:], 0], np.r_[0, along[:-1]]))          # a slightly tilted line
    edges = np.diff(np.pad(strip.astype(np.int8), ((1, 1), (0, 0))), axis=0)
    count = {}
    starts, ends = np.nonzero(edges.T == 1), np.nonzero(edges.T == -1)                        # run by run, column by column
    for a, b in zip(starts[1], ends[1] - 1):
        if b - a >= 4 and a > 0 and b < height - 1:                                           # else a wall crossing this one
            count[(a, b)] = count.get((a, b), 0) + 1
    good = [(b - a, a, b) for (a, b) in count if along[a] >= FACE and along[b] >= FACE
            and sum(n for (c, d), n in count.items() if abs(c - a) <= 1 and abs(d - b) <= 1) >= 2]
    return max(good)[1:] if good else None


def _runs_on(strip, row, a, b):
    """Does the line in this row go on past the ends? Then it is a line of the wall, or of something beside it."""
    for beyond in (strip[:, max(0, a - 14):max(0, a - 5)], strip[:, b + 6:b + 15]):
        if beyond.shape[1] >= 5 and beyond[row].mean() >= OPEN and beyond.mean(axis=1).min() < CLEAN:
            return True
    return False


def _stretches(strip):
    """(glazed, empty): the stretches between two wall ends with glass lines, and with nothing, as (start, end)."""
    thick = strip.shape[0]
    across = cv2.dilate(strip.astype(np.uint8), np.ones((1, 3), np.uint8)).mean(axis=0) >= END
    ends = np.flatnonzero(across)
    glazed, empty = [], []
    for a, b in zip(ends, ends[1:]):
        if b - a < NARROWEST * thick:
            continue
        part = strip[:, a + 3:b - 2]
        edge = max(3, round(EDGE * thick))
        inner = part[edge:-edge]
        if not inner.size:
            continue
        # Sliding panes lie side by side: where one line stops the next goes on, a little beside it.
        if part[1:-1].mean(axis=1).min() < CLEAN and all(
                t.size and t.any(axis=0).mean() >= GLASS and t.mean(axis=1).max() >= PANE
                for t in np.array_split(inner, 3, axis=1)):
            if not _runs_on(strip, edge + inner.mean(axis=1).argmax(), a, b):
                glazed.append((int(a), int(b)))
        elif (~part.any(axis=0)).mean() >= OPEN:
            empty.append((int(a), int(b)))
    return glazed, empty
