"""Rooms: enclosed spaces between the walls, named from the drawing's own labels. Metres, Y up.

Walls are painted at their real thickness onto a 2 cm raster, small gaps are
closed, and every enclosed empty region that doesn't touch the outside is a
room — so room areas are net (inside the walls), which is also what plan labels
like "BED ROOM - 3 12'-3\"X14'-0\"" state. That makes the labels a free accuracy
check: `label_dim_ft` vs the geometry's `computed_dim_ft`.
"""
import math
import os
import re
import sys

import cv2
import numpy as np

from .spaces import boxes, join_pieces, outlined_room
from .vocab import names_furniture, room_type_for

RES = 50                 # px per metre (2 cm)
CLOSE_M = 0.20           # close wall gaps up to this (not doorways)
MIN_ROOM_M2 = 1.0
MARGIN_M = 1.0

_METRIC_RE = re.compile(r"(\d+(?:\.\d+)?)\s*[xX×]\s*(\d+(?:\.\d+)?)")


def _parse_feet_pair(text):
    backend = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "backend")
    if backend not in sys.path:
        sys.path.insert(0, backend)
    from measurements import _parse_dim_token  # reuse the image pipeline's feet-inches parser
    vals = _parse_dim_token(text)
    return vals if len(vals) == 2 else None


def parse_label_dims_ft(text):
    """'BED ROOM - 3 12'-3\"X14'-0\"' -> [12.25, 14.0]; '3600 X 3000' -> [11.81, 9.84]."""
    if "'" in text:
        return _parse_feet_pair(text)
    m = _METRIC_RE.search(text)
    if not m:
        return None
    a, b = float(m.group(1)), float(m.group(2))
    scale = 0.001 if min(a, b) >= 100 else (1.0 if max(a, b) <= 30 else None)  # mm or m
    if scale is None:
        return None
    return [round(a * scale / 0.3048, 2), round(b * scale / 0.3048, 2)]


SEAL_COLLINEAR_M = (0.2, 2.0)   # doorway / window gap between two wall ends on one line
SEAL_RAY_M = (0.2, 1.6)         # door at a wall end, closing onto a perpendicular wall


def _unit(w):
    dx, dy = w[2] - w[0], w[3] - w[1]
    L = math.hypot(dx, dy)
    return L, dx / L, dy / L


def seal_gaps(walls):
    """Virtual lines across doorways/window gaps, used only to split rooms (never
    output as walls). Without them every unbridged doorway connects a room to
    the outside and the room is lost."""
    seals = []
    info = [_unit(w) for w in walls]
    for i, w in enumerate(walls):
        L, ux, uy = info[i]
        for end, (px, py), (dx, dy) in ((0, (w[0], w[1]), (-ux, -uy)), (1, (w[2], w[3]), (ux, uy))):
            best = None
            for j, v in enumerate(walls):
                if j == i:
                    continue
                Lv, vx, vy = info[j]
                parallel = abs(dx * vy - dy * vx) < math.sin(math.radians(3.0))
                if parallel:
                    off = abs((v[0] - px) * -dy + (v[1] - py) * dx)
                    if off > (w[4] + v[4]) / 2.0 + 0.05:
                        continue
                    t1 = (v[0] - px) * dx + (v[1] - py) * dy
                    t2 = (v[2] - px) * dx + (v[3] - py) * dy
                    near = min(t1, t2)
                    if SEAL_COLLINEAR_M[0] <= near <= SEAL_COLLINEAR_M[1]:
                        q = (v[0], v[1]) if t1 <= t2 else (v[2], v[3])
                        if best is None or near < best[0]:
                            best = (near, q)
                    continue
                if abs(dx * vy - dy * vx) < math.sin(math.radians(20.0)):
                    continue
                denom = dx * vy - dy * vx
                s = ((v[0] - px) * vy - (v[1] - py) * vx) / denom
                u = ((v[0] - px) * dy - (v[1] - py) * dx) / denom
                if SEAL_RAY_M[0] <= s <= SEAL_RAY_M[1] and -v[4] / 2.0 <= u <= Lv + v[4] / 2.0:
                    if best is None or s < best[0]:
                        best = (s, (px + dx * s, py + dy * s))
            if best is None:
                best = _corner_gap(walls, info, i, px, py)
            if best is not None:
                seals.append((px, py, best[1][0], best[1][1]))
    return seals


CORNER_GAP_M = 0.5      # two perpendicular wall ends this close are one corner left open


def _corner_gap(walls, info, i, px, py):
    """Nearest end of a perpendicular wall within CORNER_GAP_M of this wall end (a corner whose
    two walls stop short of each other, e.g. beside a door), as (distance, point) or None."""
    best = None
    _, ux, uy = info[i]
    for j, v in enumerate(walls):
        if j == i:
            continue
        _, vx, vy = info[j]
        if abs(ux * vy - uy * vx) < math.sin(math.radians(20.0)):
            continue
        for qx, qy in ((v[0], v[1]), (v[2], v[3])):
            d = math.hypot(qx - px, qy - py)
            if 0.05 < d <= CORNER_GAP_M and (best is None or d < best[0]):
                best = (d, (qx, qy))
    return best


LABEL_REACH_M = 0.8      # a name's text starts on or behind a wall: look this far along it for its room


def _label_pixels(texts, labels, to_px):
    """[(px, py, x, y, text)] for each room name: where its room is. The drawing gives the point a text starts
    at, which can lie on the wall beside the room; the text itself runs into it."""
    H, W = labels.shape
    out = []
    for x, y, text in texts:
        if not room_type_for(text):
            continue
        for d in [0.0] + [s * k * 0.1 for s in (1, -1) for k in range(1, int(LABEL_REACH_M * 10) + 1)]:
            px, py = to_px(x + d, y)
            if 0 <= px < W and 0 <= py < H and labels[py, px] > 0:
                out.append((px, py, x, y, text))
                break
    return out


def find_rooms(walls, texts, width_m, height_m, openings=(), lines=()):
    """walls: [(x1,y1,x2,y2,t)] m; texts: [(x, y, text)] m; openings: doors and windows; lines: every line
    of the drawing (for rooms without walls, see spaces.outlined_room).
    Returns rooms with polygons in metres."""
    W = int(math.ceil((width_m + 2 * MARGIN_M) * RES))
    H = int(math.ceil((height_m + 2 * MARGIN_M) * RES))
    to_px = lambda x, y: (int(round((x + MARGIN_M) * RES)), int(round((height_m + MARGIN_M - y) * RES)))
    to_m = lambda px, py: (px / RES - MARGIN_M, height_m + MARGIN_M - py / RES)

    canvas = np.zeros((H, W), np.uint8)
    for x1, y1, x2, y2, t in walls:
        cv2.line(canvas, to_px(x1, y1), to_px(x2, y2), 255, max(2, int(round(t * RES))))
    k = max(3, int(round(CLOSE_M * RES)) | 1)
    box = cv2.getStructuringElement(cv2.MORPH_RECT, (k, k))
    open_plan = cv2.morphologyEx(canvas, cv2.MORPH_CLOSE, box)
    for x1, y1, x2, y2 in seal_gaps(walls):
        cv2.line(canvas, to_px(x1, y1), to_px(x2, y2), 255, 3)
    closed = cv2.morphologyEx(canvas, cv2.MORPH_CLOSE, box)

    _, labels, stats, _ = cv2.connectedComponentsWithStats(cv2.bitwise_not(closed), connectivity=4)
    names = [(px, py, room_type_for(t)) for px, py, _, _, t in _label_pixels(texts, labels, to_px)
             if not names_furniture(t)]
    around = [(dx, dy) for dx in (-0.35, 0, 0.35) for dy in (-0.35, 0, 0.35)]
    doors = [[to_px(o["x"] + dx, o["y"] + dy) for dx, dy in around] for o in openings if o["type"] == "door"]
    labels = join_pieces(labels, stats, (closed > 0) & (open_plan == 0), names, doors, RES, MIN_ROOM_M2)
    _add_outlined(labels, closed, walls, texts, lines, to_px)
    named_at = _label_pixels(texts, labels, to_px)

    rooms = []
    for lb, (rows, cols) in boxes(labels).items():
        mask = (labels[rows, cols] == lb).astype(np.uint8)
        y, x, (h, w) = rows.start, cols.start, mask.shape
        area_m2 = int(mask.sum()) / (RES * RES)
        if area_m2 < MIN_ROOM_M2:
            continue
        cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE, offset=(int(x), int(y)))
        cnt = max(cnts, key=cv2.contourArea)
        approx = cv2.approxPolyDP(cnt, 0.03 * RES, True)
        if len(approx) < 3:
            continue
        ys, xs = np.nonzero(mask)
        cx_m, cy_m = to_m(float(xs.mean()) + x, float(ys.mean()) + y)
        named = []
        for px, py, tx, ty, text in named_at:
            if labels[py, px] == lb:
                has_dims = parse_label_dims_ft(text) is not None
                named.append((names_furniture(text), not has_dims, math.hypot(tx - cx_m, ty - cy_m), text))
        # A bedroom may also contain "DRESSER"/"WARDROBE" labels: prefer the name
        # that carries the room's size, then the one nearest the room's centre.
        label = min(named)[3] if named else None
        rooms.append({
            "polygon_m": [to_m(int(p[0][0]), int(p[0][1])) for p in approx],
            "area_m2": round(area_m2, 2),
            "bbox_m": (x / RES - MARGIN_M, height_m + MARGIN_M - (y + h) / RES, w / RES, h / RES),
            "centroid_m": (cx_m, cy_m),
            "type": room_type_for(label) if label else "undefined",
            "label": label,
            "label_dim_ft": parse_label_dims_ft(label) if label else None,
        })
    _name_shower_stalls(rooms)
    _name_main_space(rooms)
    rooms.sort(key=lambda r: r["area_m2"], reverse=True)
    return rooms


OUTLINE_MIN_M = 0.3      # shorter lines (planting, tiles, symbols) don't bound a room


def _across_walls(lines, walls, past=0.3):
    """Which lines run straight through a wall and on: grid, section and roof lines, not edges of a floor."""
    out = np.zeros(len(lines), bool)
    if not len(lines) or not walls:
        return out
    S = np.asarray(lines, float)
    d = S[:, 2:] - S[:, :2]
    L = np.hypot(*d.T)
    for x1, y1, x2, y2, t in walls:
        ex, ey = x2 - x1, y2 - y1
        W = math.hypot(ex, ey)
        cross = d[:, 0] * ey - d[:, 1] * ex
        ok = np.abs(cross) > 0.2 * L * W                   # not running along the wall
        c = np.where(ok, cross, 1.0)
        s = ((x1 - S[:, 0]) * ey - (y1 - S[:, 1]) * ex) / c * L        # metres along the line
        u = ((x1 - S[:, 0]) * d[:, 1] - (y1 - S[:, 1]) * d[:, 0]) / c * W
        out |= ok & (s > t / 2 + past) & (s < L - t / 2 - past) & (u > 0) & (u < W)
    return out


def _add_outlined(labels, closed, walls, texts, lines, to_px):
    """Rooms the walls don't close but the drawing's lines do, for names that have no room yet. In place."""
    H, W = labels.shape
    want = [(x, y, t) for x, y, t in texts if room_type_for(t) and not names_furniture(t)]
    want = [w for w in want if not _label_pixels([w], labels, to_px)]
    if not want or not lines or not labels.any():          # walls that close no room at all: not read right
        return
    blocked = closed.copy()
    lines = [s[:4] for s in lines if math.hypot(s[2] - s[0], s[3] - s[1]) >= OUTLINE_MIN_M]
    for s, over in zip(lines, _across_walls(lines, walls)):
        if not over:
            cv2.line(blocked, to_px(s[0], s[1]), to_px(s[2], s[3]), 255, 2)
    for x, y, _ in want:
        for d in (0.0, 0.1, 0.2, 0.4, 0.6, 0.8):
            px, py = to_px(x + d, y)
            if 0 <= px < W and 0 <= py < H and labels[py, px]:
                break                                      # a name before this one already gave it
            room = outlined_room(blocked, labels > 0, px, py, RES)
            if room is not None:
                labels[room > 0] = labels.max() + 1
                break


MAIN_SPACE_MIN_M2 = 20.0   # the big unlabelled room of a plan with no living room is its living room


def _name_main_space(rooms):
    if any(r["type"] == "living_room" for r in rooms):
        return
    big = [r for r in rooms if r["type"] == "undefined" and r["area_m2"] >= MAIN_SPACE_MIN_M2]
    if big:
        max(big, key=lambda r: r["area_m2"])["type"] = "living_room"


SHOWER_MAX_M2 = 3.0      # an unlabelled cubicle this small beside a bathroom is its shower
SHOWER_TOUCH_M = 0.35


def _name_shower_stalls(rooms):
    changed = True
    while changed:                       # a stall beside a stall beside a bathroom
        changed = _name_shower_pass(rooms)


def _name_shower_pass(rooms):
    changed = False
    baths = [r for r in rooms if r["type"] == "bath"]
    for r in rooms:
        if r["type"] != "undefined" or r["area_m2"] > SHOWER_MAX_M2:
            continue
        x, y, w, h = r["bbox_m"]
        for b in baths:
            if b is r:
                continue
            bx, by, bw, bh = b["bbox_m"]
            gap_x = max(bx - (x + w), x - (bx + bw), 0.0)
            gap_y = max(by - (y + h), y - (by + bh), 0.0)
            if gap_x <= SHOWER_TOUCH_M and gap_y <= SHOWER_TOUCH_M:
                r["type"] = "bath"
                changed = True
                break
    return changed


STAIR_TREAD_M = (0.18, 0.40)    # spacing of stair treads
STAIR_MIN_TREADS = 6
STAIR_MIN_WIDTH_M = 0.9


def _longest_tread_run(pos, tol=0.04):
    """Most lines in an evenly spaced run (spacing within STAIR_TREAD_M), ignoring stray lines."""
    best = 1
    for i, p0 in enumerate(pos):
        for q in pos[i + 1:]:
            d = q - p0
            if d > STAIR_TREAD_M[1]:
                break
            if d < STAIR_TREAD_M[0]:
                continue
            n = 1
            while any(abs(p0 + n * d - x) <= tol for x in pos):
                n += 1
            best = max(best, n)
    return best


def name_stair_rooms(rooms, segs):
    """An unlabelled room holding a run of evenly spaced parallel lines (stair treads) is a
    staircase; it is typed "entry" (circulation) with the label "STAIRS"."""
    for r in rooms:
        if r["type"] != "undefined":
            continue
        x, y, w, h = r["bbox_m"]
        inside = [s for s in segs if x <= (s[0] + s[2]) / 2 <= x + w and y <= (s[1] + s[3]) / 2 <= y + h]
        for horizontal in (True, False):
            pos = []
            for s in inside:
                dx, dy = abs(s[2] - s[0]), abs(s[3] - s[1])
                length = dx if horizontal else dy
                across = dy if horizontal else dx
                if across < 0.02 and length >= STAIR_MIN_WIDTH_M:
                    pos.append(round((s[1] + s[3]) / 2 if horizontal else (s[0] + s[2]) / 2, 2))
            pos = sorted(set(pos))
            best = _longest_tread_run(pos)
            if best >= STAIR_MIN_TREADS:
                r["type"], r["label"] = "entry", "STAIRS"
                break
