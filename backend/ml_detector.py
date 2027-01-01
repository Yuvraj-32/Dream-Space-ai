"""
ml_detector.py — CubiCasa5k-based floor-plan detection.

Runs the pretrained CubiCasa5k segmentation model (CPU) and returns the SAME
JSON schema as detector.detect_floor_plan, so the API / frontend / 3D stages
need no changes.

Strategy (primary path — junction-based):
  - Rotation-averaged inference (4×90°) → full 44-channel prediction.
  - WALLS: CubiCasa's native post-processor (get_polygons) reads the model's
    wall-JUNCTION heatmaps and builds walls as a graph between those junctions,
    so walls share junctions and are gap-free by construction.
  - ROOMS: connected components of the room segmentation — NOT get_polygons'
    room output, whose junction-spanned rectangle grid reaches the image border
    and unions per class across the whole plan (see _postprocess for what that
    produced on real plans).
  - OPENINGS: snapped onto their host walls, then deduplicated and filtered by
    the model's own evidence score.
  - Rooms outside the building (logos/legends/title blocks) are dropped using
    the filled wall footprint.

Fallback path (skeleton): if post-processing fails or finds no walls, the wall
mask is skeletonized and vectorized (less accurate, but robust).

Both paths emit the SAME JSON schema as detector.detect_floor_plan (plus a
per-room `type` label), so the API / frontend / 3D stages need no changes.

Model is loaded once (module singleton). Import is lazy-friendly: if torch or
the weights are missing, load_ml_model() raises and the API falls back to the
classical engine.
"""
import os
import sys
import math
from typing import Any

import cv2
import numpy as np

# Reuse the classical line-vectorization + wall classification helpers.
from detector import (
    _detect_lines, _merge_lines, _snap_endpoints, _final_angle_snap,
    _coaxial_merge, _remove_isolated, _get_wall_widths, _classify_wall_types,
    _len, _angle_deg,
)

_BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
_CUBI_DIR = os.path.join(_BACKEND_DIR, "ml", "CubiCasa5k")
_WEIGHTS = os.path.join(_BACKEND_DIR, "ml", "weights", "model_best_val_loss_var.pkl")

# CubiCasa output layout: 44 channels = 21 heatmaps + 12 rooms + 11 icons.
_N_CLASSES = 44
_ROOM_OFFSET = 21
_ICON_OFFSET = 21 + 12
_WALL_CLASS = 2          # in the room channel group
_ICON_WINDOW = 1         # in the icon channel group
_ICON_DOOR = 2
# Fixture symbols in the icon group that hint at a room's use (see
# _room_evidence). 7 "sauna bench" is left out: on real plans it fires on
# floor-tile hatching and bathtubs alike, so it says nothing reliable.
_ICON_HINTS = {3: "closet", 4: "appliance", 5: "toilet", 6: "sink", 9: "bathtub"}

# Human-readable room labels (rooms channel), bonus over the classical path.
_ROOM_NAMES = [
    "background", "outdoor", "wall", "kitchen", "living_room", "bedroom",
    "bath", "entry", "railing", "storage", "garage", "undefined",
]
# Classes that count as real enclosed rooms (exclude bg/outdoor/wall/railing).
_ROOM_CLASSES = {3, 4, 5, 6, 7, 9, 10, 11}
# "undefined" is the model's catch-all; a named class is preferred whenever it
# holds a meaningful share of the region (see _dominant_room_class).
_UNDEFINED_CLASS = 11

# Test-time rotation averaging: 4 forward passes (the model's best-quality
# mode) vs 1. Override with the DREAMSPACE_ML_ROTATIONS env var.
_N_ROTATIONS = int(os.environ.get("DREAMSPACE_ML_ROTATIONS", "4"))

# Openings below this evidence score are noise — the extractor emits candidates
# with prob ~0.004 on blank wall.
_OPENING_MIN_PROB = 0.05
# ...and an opening further than this (px, at working resolution) from its
# nearest wall is not a hole in that wall.
_OPENING_MAX_WALL_DIST = 14.0

_model = None  # singleton


def load_ml_model():
    """Load the CubiCasa model once. Raises if torch or weights are missing."""
    global _model
    if _model is not None:
        return _model

    if not os.path.exists(_WEIGHTS):
        raise FileNotFoundError(
            f"CubiCasa weights not found at {_WEIGHTS}. "
            f"Download them into backend/ml/weights/ (see ML_UPGRADE_PLAN.md)."
        )
    import torch
    if _CUBI_DIR not in sys.path:
        sys.path.insert(0, _CUBI_DIR)
    from floortrans.models import get_model

    # get_model → init_weights() loads its backbone via a path relative to the
    # CubiCasa repo root, so build the model with that as the working dir.
    prev_cwd = os.getcwd()
    try:
        os.chdir(_CUBI_DIR)
        model = get_model("hg_furukawa_original", 51)
    finally:
        os.chdir(prev_cwd)

    model.conv4_ = torch.nn.Conv2d(256, _N_CLASSES, bias=True, kernel_size=1)
    model.upsample = torch.nn.ConvTranspose2d(
        _N_CLASSES, _N_CLASSES, kernel_size=4, stride=4
    )
    # torch 2.6+ defaults weights_only=True, which rejects this 2019 checkpoint.
    checkpoint = torch.load(_WEIGHTS, map_location="cpu", weights_only=False)
    model.load_state_dict(checkpoint["model_state"])
    model.eval()
    _model = model
    return _model


# ══════════════════════════════════════════════════════════════════════
#  PRIMARY PATH — junction-based vectorization (CubiCasa post-processing)
#  The model predicts wall-junction heatmaps; CubiCasa's post-processor
#  builds walls as a graph between those junctions, so walls share
#  junctions and are gap-free by construction. Rotation-averaged inference
#  (4×90°) is the model's best-quality mode.
# ══════════════════════════════════════════════════════════════════════

_rotate = None
_scipy_patched = False


def _patch_scipy_mode():
    """CubiCasa's 2019 post-processing calls stats.mode(x).mode[0]; modern
    scipy returns a scalar mode. Restore the old array behavior."""
    global _scipy_patched
    if _scipy_patched:
        return
    import scipy.stats as sps
    _orig = sps.mode
    def _compat(a, *args, **kwargs):
        kwargs.setdefault("keepdims", True)
        return _orig(a, *args, **kwargs)
    sps.mode = _compat
    _scipy_patched = True


class _RotateNTurns:
    """Vendored from CubiCasa5k (augmentations.py) — rotates the image tensor
    and permutes the directional heatmap channels for test-time rotation
    averaging. Vendored to avoid the training-only loaders dependency chain."""
    def rot_tensor(self, t, n):
        if n == 1: t = t.flip(2).transpose(3, 2)
        elif n == -1: t = t.transpose(3, 2).flip(2)
        elif n == 2: t = t.flip(2).flip(3)
        return t

    def rot_points(self, t, n):
        s = t.clone().detach()
        if n == 1:
            s[:, 1]=t[:, 0]; s[:, 2]=t[:, 1]; s[:, 3]=t[:, 2]; s[:, 0]=t[:, 3]
            s[:, 5]=t[:, 4]; s[:, 6]=t[:, 5]; s[:, 7]=t[:, 6]; s[:, 4]=t[:, 7]
            s[:, 9]=t[:, 8]; s[:, 10]=t[:, 9]; s[:, 11]=t[:, 10]; s[:, 8]=t[:, 11]
            s[:, 15]=t[:, 13]; s[:, 16]=t[:, 14]; s[:, 14]=t[:, 15]; s[:, 13]=t[:, 16]
            s[:, 18]=t[:, 17]; s[:, 20]=t[:, 18]; s[:, 17]=t[:, 19]; s[:, 19]=t[:, 20]
        elif n == -1:
            s[:, 3]=t[:, 0]; s[:, 0]=t[:, 1]; s[:, 1]=t[:, 2]; s[:, 2]=t[:, 3]
            s[:, 7]=t[:, 4]; s[:, 4]=t[:, 5]; s[:, 5]=t[:, 6]; s[:, 6]=t[:, 7]
            s[:, 11]=t[:, 8]; s[:, 8]=t[:, 9]; s[:, 9]=t[:, 10]; s[:, 10]=t[:, 11]
            s[:, 16]=t[:, 13]; s[:, 15]=t[:, 14]; s[:, 13]=t[:, 15]; s[:, 14]=t[:, 16]
            s[:, 19]=t[:, 17]; s[:, 17]=t[:, 18]; s[:, 20]=t[:, 19]; s[:, 18]=t[:, 20]
        elif n == 2:
            s[:, 2]=t[:, 0]; s[:, 3]=t[:, 1]; s[:, 0]=t[:, 2]; s[:, 4]=t[:, 3]
            s[:, 6]=t[:, 4]; s[:, 7]=t[:, 5]; s[:, 4]=t[:, 6]; s[:, 5]=t[:, 7]
            s[:, 10]=t[:, 8]; s[:, 11]=t[:, 9]; s[:, 8]=t[:, 10]; s[:, 9]=t[:, 11]
            s[:, 14]=t[:, 13]; s[:, 13]=t[:, 14]; s[:, 16]=t[:, 15]; s[:, 15]=t[:, 16]
            s[:, 20]=t[:, 17]; s[:, 19]=t[:, 18]; s[:, 18]=t[:, 19]; s[:, 17]=t[:, 20]
        return s

    def __call__(self, x, kind, n):
        return self.rot_tensor(x, n) if kind == "tensor" else self.rot_points(x, n)


def _predict_full(img_bgr, max_dim=1024, n_rotations=None):
    """Rotation-averaged forward pass → full (1,44,H,W) prediction tensor and
    the working size (nw, nh).

    n_rotations: how many of the 4x90° test-time rotations to average. 4 is the
    model's best-quality mode and costs 4 forward passes; 1 is ~4x faster.
    Defaults to _N_ROTATIONS.
    """
    import torch
    import torch.nn.functional as F
    global _rotate
    if _rotate is None:
        _rotate = _RotateNTurns()

    model = load_ml_model()
    h, w = img_bgr.shape[:2]
    # Normalize toward the model's working resolution: UPSCALE small images up
    # to it (a low-res plan fed at native size under-detects), DOWNSCALE large
    # ones down to it. Experiments show ~1024px is the model's sweet spot —
    # going higher over-detects (false walls/openings) and is much slower.
    scale = max_dim / max(h, w)
    nw = max(32, int(round(w * scale / 32)) * 32)
    nh = max(32, int(round(h * scale / 32)) * 32)
    interp = cv2.INTER_CUBIC if scale > 1.0 else cv2.INTER_AREA
    rgb = cv2.cvtColor(cv2.resize(img_bgr, (nw, nh), interpolation=interp),
                       cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
    rgb = rgb * 2.0 - 1.0
    image = torch.from_numpy(np.moveaxis(rgb, -1, 0))[None]

    k = n_rotations if n_rotations is not None else _N_ROTATIONS
    rotations = [(0, 0), (1, -1), (2, 2), (-1, 1)][:max(1, min(4, k))]
    preds = torch.zeros([len(rotations), _N_CLASSES, nh, nw])
    with torch.no_grad():
        for i, (fwd, back) in enumerate(rotations):
            r = _rotate(image, "tensor", fwd)
            p = model(r)
            p = _rotate(p, "tensor", back)
            p = _rotate(p, "points", back)
            p = F.interpolate(p, size=(nh, nw), mode="bilinear", align_corners=True)
            preds[i] = p[0]
    return torch.mean(preds, 0, True), (nw, nh)


def _wall_centerline(p):
    """4-corner wall polygon → (x1,y1,x2,y2, thickness) centerline."""
    xs = p[:, 0].astype(float); ys = p[:, 1].astype(float)
    if (xs.max() - xs.min()) >= (ys.max() - ys.min()):
        y = int(round((ys.min() + ys.max()) / 2))
        return int(xs.min()), y, int(xs.max()), y, float(ys.max() - ys.min())
    x = int(round((xs.min() + xs.max()) / 2))
    return x, int(ys.min()), x, int(ys.max()), float(xs.max() - xs.min())


def _postprocess(prediction, nw, nh):
    """Run CubiCasa's junction post-processing → (walls, rooms, openings) as
    legacy-schema dicts at the working resolution. Raises on failure so the
    caller can fall back to the skeleton path."""
    _patch_scipy_mode()
    if _CUBI_DIR not in sys.path:
        sys.path.insert(0, _CUBI_DIR)
    from floortrans.post_prosessing import split_prediction, get_polygons

    heatmaps, rooms_seg, icons_seg = split_prediction(prediction, (nh, nw), [21, 12, 11])
    # get_polygons zeroes the wall/railing channels of rooms_seg in place, so
    # snapshot the room class map BEFORE calling it.
    rooms_pred = np.argmax(rooms_seg, axis=0).astype(np.int32)
    icons_pred = np.argmax(icons_seg, axis=0).astype(np.int32)
    polygons, types, _room_polys, _room_types = get_polygons(
        (heatmaps, rooms_seg, icons_seg), 0.2, [_ICON_WINDOW, _ICON_DOOR]
    )

    # ── Walls (centerlines + thickness), classified main/partition ──
    raw = [(_wall_centerline(polygons[i]), t.get("class"))
           for i, t in enumerate(types) if t["type"] == "wall"]
    raw = [r for r in raw if _len(r[0][0], r[0][1], r[0][2], r[0][3]) > 3]
    thicknesses = [r[0][4] for r in raw]
    seglist = [(r[0][0], r[0][1], r[0][2], r[0][3]) for r in raw]
    _, wall_types = _classify_wall_types(seglist, thicknesses) if seglist else ([], [])
    walls = []
    for idx, (seg, _cls) in enumerate(raw):
        x1, y1, x2, y2, th = seg
        walls.append({
            "id": f"wall_{idx}",
            "x1": x1, "y1": y1, "x2": x2, "y2": y2,
            "length": round(_len(x1, y1, x2, y2), 1),
            "angle": round(_angle_deg(x1, y1, x2, y2), 1),
            "wall_type": wall_types[idx] if idx < len(wall_types) else "partition",
            "thickness": round(th, 2),
        })
    walls = _drop_sheet_border(walls, nw, nh)

    # ── Rooms ────────────────────────────────────────────────────────
    # NOT from get_polygons: its rooms come from a rectangle grid spanned by
    # wall junctions, unioned per class over the WHOLE image. That grid reaches
    # the image border (so logos/legends outside the building become "rooms"),
    # and the per-class union glues every same-class region into one polygon
    # that snakes across the plan — measured on the 2BHK sample it produced a
    # single 762k-px "undefined" blob covering most of the floor. Connected
    # components of the room segmentation respect the wall pixels that separate
    # rooms, so each enclosed space comes out as its own polygon.
    rooms = _rooms_from_pred(rooms_pred, nw, nh)
    rooms = _drop_outside_building(rooms, walls, nw, nh)
    for rid, rm in enumerate(rooms):
        rm["id"] = f"room_{rid}"
    _room_evidence(rooms, rooms_pred, icons_pred, nw, nh)

    # ── Openings (window=1, door=2) → nearest wall ──
    openings = _openings_from_polygons(polygons, types, walls, nw, nh)

    return walls, rooms, openings


_BORDER_SHARE = 0.03         # of the page: a sheet border keeps at least this far from the building
_BORDER_MIN_WALLS = 4        # walls left inside it, or it is the building itself
_BORDER_JOIN = 12            # px at working resolution: walls this close meet


def _drop_sheet_border(walls, w, h):
    """Remove the rectangle printed around the whole sheet, which the model
    reads as four long walls with the building standing free inside them.

    A house's own outer wall is never mistaken for it: rooms are built against
    that wall, while nothing touches a sheet border."""
    def box(ids):
        xs = [walls[i][k] for i in ids for k in ("x1", "x2")]
        ys = [walls[i][k] for i in ids for k in ("y1", "y2")]
        return min(xs), min(ys), max(xs), max(ys)

    # Walls that meet, directly or through others, form one group.
    left, groups = set(range(len(walls))), []
    while left:
        group, todo = set(), [left.pop()]
        while todo:
            i = todo.pop()
            group.add(i)
            a = walls[i]
            near = {j for j in left if min(
                *(_point_seg_dist(walls[j][f"x{e}"], walls[j][f"y{e}"], a["x1"], a["y1"], a["x2"], a["y2"]) for e in (1, 2)),
                *(_point_seg_dist(a[f"x{e}"], a[f"y{e}"], walls[j]["x1"], walls[j]["y1"], walls[j]["x2"], walls[j]["y2"]) for e in (1, 2)),
            ) <= _BORDER_JOIN}
            left -= near
            todo += near
        groups.append(group)
    building = max(groups, key=len, default=set())
    if len(building) < _BORDER_MIN_WALLS:
        return walls
    x0, y0, x1, y1 = box(building)
    gap = _BORDER_SHARE * max(w, h)

    def beside(wl):
        """Is this line outside the building, clear of it, and longer than it?"""
        if abs(wl["x2"] - wl["x1"]) >= abs(wl["y2"] - wl["y1"]):
            at, lo, hi, along = (wl["y1"] + wl["y2"]) / 2, y0, y1, x1 - x0
            long = abs(wl["x2"] - wl["x1"])
        else:
            at, lo, hi, along = (wl["x1"] + wl["x2"]) / 2, x0, x1, y1 - y0
            long = abs(wl["y2"] - wl["y1"])
        return (at <= lo - gap or at >= hi + gap) and long > along

    # The model may see only one or two sides of the border, so each group is
    # judged by itself.
    border = {i for g in groups if g is not building and all(beside(walls[i]) for i in g) for i in g}
    return [wl for i, wl in enumerate(walls) if i not in border]


def _building_mask(walls, w, h):
    """Filled mask of the building footprint, from the detected wall graph.

    Used to reject "rooms" the segmentation finds outside the plan — title
    blocks, legends, and company logos are big flat regions that the model
    happily classifies as living_room. A bounding box around the walls does not
    catch those (a logo in the top-right corner sits inside the box); the
    filled outer wall loop does.
    """
    if not walls:
        return None
    m = np.zeros((h, w), np.uint8)
    thick = max(3, int(round(min(w, h) * 0.006)))
    for wl in walls:
        cv2.line(m, (wl["x1"], wl["y1"]), (wl["x2"], wl["y2"]), 255, thick)
    # Close doorway-sized breaks so the outer loop is continuous before filling.
    k = int(max(5, round(min(w, h) * 0.02))) | 1
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE,
                         cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        return None
    filled = np.zeros((h, w), np.uint8)
    cv2.drawContours(filled, [max(cnts, key=cv2.contourArea)], -1, 255, -1)
    return filled


def _drop_outside_building(rooms, walls, w, h, min_inside=0.55):
    """Keep only rooms that lie mostly inside the building footprint."""
    building = _building_mask(walls, w, h)
    if building is None:
        return rooms
    kept = []
    for rm in rooms:
        poly = np.array(rm["polygon"], dtype=np.int32)
        if len(poly) < 3:
            continue
        rmask = np.zeros((h, w), np.uint8)
        cv2.fillPoly(rmask, [poly], 255)
        total = int(np.count_nonzero(rmask))
        if total == 0:
            continue
        inside = int(np.count_nonzero(cv2.bitwise_and(rmask, building)))
        if inside / total >= min_inside:
            kept.append(rm)
    return kept


def _openings_from_polygons(polygons, types, walls, w, h):
    """Door/window polygons → opening dicts, filtered and deduplicated.

    CubiCasa's opening extractor emits several near-identical candidates for
    one physical door (same wall, overlapping spans) plus occasional
    no-evidence detections, so both are cleaned up here.
    """
    cands = []
    for i, t in enumerate(types):
        if t["type"] != "icon" or int(t.get("class", -1)) not in (_ICON_WINDOW, _ICON_DOOR):
            continue
        prob = float(t.get("prob", 0.0))
        if prob < _OPENING_MIN_PROB:
            continue
        p = polygons[i]
        cx, cy = int(p[:, 0].mean()), int(p[:, 1].mean())
        span = float(max(p[:, 0].max() - p[:, 0].min(), p[:, 1].max() - p[:, 1].min()))
        wall = _nearest_wall(cx, cy, walls)
        if wall is None:
            continue
        # An opening belongs ON its wall. Anything further away than a wall
        # thickness plus slack is a stray icon, not a hole in this wall.
        gap = _point_seg_dist(cx, cy, wall["x1"], wall["y1"], wall["x2"], wall["y2"])
        if gap > max(_OPENING_MAX_WALL_DIST, wall.get("thickness", 0)) :
            continue
        cands.append({
            "wall": wall,
            "x": cx, "y": cy,
            "width_px": span,
            "prob": prob,
            "type": "door" if int(t["class"]) == _ICON_DOOR else "window",
        })

    kept = _dedup_openings(cands)
    openings = []
    for oid, c in enumerate(kept):
        openings.append({
            "id": f"opening_{oid}",
            "wall_id": c["wall"]["id"],
            "x": c["x"], "y": c["y"],
            "width_px": round(c["width_px"], 1),
            "type": c["type"],
            "confidence": round(c["prob"], 3),
        })
    return openings


def _dedup_openings(cands, overlap_frac=0.4):
    """Collapse candidates that overlap along the same wall, keeping the most
    confident of each cluster."""
    by_wall = {}
    for c in cands:
        by_wall.setdefault(c["wall"]["id"], []).append(c)

    kept = []
    for wall_id, group in by_wall.items():
        wall = group[0]["wall"]
        dx, dy = wall["x2"] - wall["x1"], wall["y2"] - wall["y1"]
        n = math.hypot(dx, dy) or 1.0
        ux, uy = dx / n, dy / n
        # Project each candidate onto the wall axis → [start, end] interval.
        for c in group:
            t = (c["x"] - wall["x1"]) * ux + (c["y"] - wall["y1"]) * uy
            c["_t0"] = t - c["width_px"] / 2
            c["_t1"] = t + c["width_px"] / 2
        group.sort(key=lambda c: c["_t0"])

        cluster = [group[0]]
        for c in group[1:]:
            prev = cluster[-1]
            overlap = min(prev["_t1"], c["_t1"]) - max(prev["_t0"], c["_t0"])
            shorter = min(prev["_t1"] - prev["_t0"], c["_t1"] - c["_t0"]) or 1.0
            if overlap > 0 and overlap / shorter >= overlap_frac:
                cluster.append(c)
            else:
                kept.append(max(cluster, key=lambda k: k["prob"]))
                cluster = [c]
        kept.append(max(cluster, key=lambda k: k["prob"]))

    for c in kept:
        c.pop("_t0", None)
        c.pop("_t1", None)
    return kept


def _predict_masks(img_bgr, max_dim=1024):
    """Run the model and return (rooms_pred, icons_pred) at the working scale,
    plus the scale factor back to original coordinates."""
    import torch
    import torch.nn.functional as F

    model = load_ml_model()
    h, w = img_bgr.shape[:2]
    # Normalize toward the working resolution (upscale small, downscale large).
    scale = max_dim / max(h, w)
    # Multiple of 32 for the hourglass down/up-sampling.
    nw = max(32, int(round(w * scale / 32)) * 32)
    nh = max(32, int(round(h * scale / 32)) * 32)

    resized = cv2.resize(img_bgr, (nw, nh),
                         interpolation=cv2.INTER_CUBIC if scale > 1.0 else cv2.INTER_AREA)
    rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
    rgb = rgb * 2.0 - 1.0
    tensor = torch.from_numpy(np.moveaxis(rgb, -1, 0))[None]

    with torch.no_grad():
        pred = model(tensor)
        pred = F.interpolate(pred, size=(nh, nw), mode="bilinear", align_corners=True)

    rooms = F.softmax(pred[0, _ROOM_OFFSET:_ROOM_OFFSET + 12], 0).numpy()
    icons = F.softmax(pred[0, _ICON_OFFSET:], 0).numpy()
    rooms_pred = np.argmax(rooms, axis=0).astype(np.int32)
    icons_pred = np.argmax(icons, axis=0).astype(np.int32)
    return rooms_pred, icons_pred, (nw, nh)


def _heal_junctions(lines, tol=16):
    """Close T-junction and corner gaps by extending axis-aligned wall
    endpoints to meet nearby perpendicular walls.

    Floor-plan walls are horizontal/vertical after angle-snapping, so a
    horizontal wall's endpoint is snapped in X to a nearby vertical wall
    (when the vertical wall's Y-span reaches the endpoint), and a vertical
    wall's endpoint is snapped in Y to a nearby horizontal wall. This turns
    "almost touching" endpoints into exact junctions without moving walls
    off-axis.
    """
    L = [list(l) for l in lines]

    def orient(l):
        return 'h' if abs(l[3] - l[1]) <= abs(l[2] - l[0]) else 'v'

    hor = [i for i, l in enumerate(L) if orient(l) == 'h']
    ver = [i for i, l in enumerate(L) if orient(l) == 'v']

    # Horizontal endpoints → snap X to a nearby vertical wall.
    for i in hor:
        l = L[i]
        for ex in (0, 2):  # x1 at index 0, x2 at index 2
            px, py = l[ex], l[ex + 1]
            best, bd = None, tol
            for j in ver:
                vx = (L[j][0] + L[j][2]) / 2.0
                y0, y1 = min(L[j][1], L[j][3]), max(L[j][1], L[j][3])
                if abs(vx - px) <= bd and (y0 - tol) <= py <= (y1 + tol):
                    bd = abs(vx - px); best = vx
            if best is not None:
                l[ex] = int(round(best))

    # Vertical endpoints → snap Y to a nearby horizontal wall.
    for i in ver:
        l = L[i]
        for ey in (1, 3):  # y1 at index 1, y2 at index 3
            px, py = l[ey - 1], l[ey]
            best, bd = None, tol
            for j in hor:
                hy = (L[j][1] + L[j][3]) / 2.0
                x0, x1 = min(L[j][0], L[j][2]), max(L[j][0], L[j][2])
                if abs(hy - py) <= bd and (x0 - tol) <= px <= (x1 + tol):
                    bd = abs(hy - py); best = hy
            if best is not None:
                l[ey] = int(round(best))

    return [tuple(l) for l in L]


def _walls_from_mask(wall_mask, w, h):
    """Vectorize the clean wall mask into legacy wall dicts.

    The mask has thick filled wall strokes; running edge+Hough on those yields
    a double line per wall and loses interior partitions when merged. Instead
    we skeletonize to 1px centerlines (one line per wall, interior included),
    then run Hough + light merging/snapping. Thickness is recovered from the
    distance transform of the original filled mask.
    """
    from skimage.morphology import skeletonize

    mask = (wall_mask > 0).astype(np.uint8)
    # Close small gaps so strokes are continuous before thinning.
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE,
                            cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5)))

    skel = skeletonize(mask > 0).astype(np.uint8) * 255
    min_len = max(12, min(w, h) // 30)
    raw = cv2.HoughLinesP(skel, rho=1, theta=np.pi / 180, threshold=15,
                          minLineLength=min_len, maxLineGap=12)
    if raw is None:
        return []
    lines = [tuple(int(v) for v in s.flatten()) for s in raw]

    # Light consolidation — the skeleton lines are already thin & single.
    merged = _merge_lines(lines, angle_thresh=6, dist_thresh=10)
    snapped = _snap_endpoints(merged, snap_radius=12)
    snapped = _final_angle_snap(snapped, thresh=12)
    snapped = _coaxial_merge(snapped, axis_tolerance=8, gap_tolerance=25)
    # Close T-junction / corner gaps: extend endpoints to meet perpendicular
    # walls. Two passes at a slightly wider tolerance catch junctions that only
    # line up after a first round of extension.
    heal_tol = max(14, min(w, h) // 40)
    snapped = _heal_junctions(snapped, tol=heal_tol)
    snapped = _heal_junctions(snapped, tol=heal_tol)
    # Bridge collinear wall pieces separated by a gap (a wall broken into two
    # segments on the same line), then re-heal perpendicular junctions.
    snapped = _coaxial_merge(snapped, axis_tolerance=10, gap_tolerance=heal_tol * 2)
    snapped = _heal_junctions(snapped, tol=heal_tol)
    snapped = _snap_endpoints(snapped, snap_radius=12)

    dist = cv2.distanceTransform(mask, cv2.DIST_L2, 5)
    widths = _get_wall_widths(snapped, dist)
    _, wall_types = _classify_wall_types(snapped, widths)

    walls = []
    for idx, (x1, y1, x2, y2) in enumerate(snapped):
        walls.append({
            "id": f"wall_{idx}",
            "x1": int(x1), "y1": int(y1), "x2": int(x2), "y2": int(y2),
            "length": round(_len(x1, y1, x2, y2), 1),
            "angle": round(_angle_deg(x1, y1, x2, y2), 1),
            "wall_type": wall_types[idx] if idx < len(wall_types) else "partition",
            "thickness": round(widths[idx], 2) if idx < len(widths) else 0,
        })
    return walls


def _dominant_room_class(pixels, named_share=0.25):
    """Majority room class in a region, preferring a NAMED class over the
    model's "undefined" catch-all.

    On plans whose drawing style the model is unsure about, "undefined" wins
    the raw majority in most rooms while a correct label (bedroom, bath, …)
    sits just behind it. Taking the strongest named class whenever it covers a
    meaningful share turns "undefined ×7" into usable room names, which the 3D
    stage shows as captions.
    """
    classes, counts = np.unique(pixels, return_counts=True)
    tally = dict(zip(classes.tolist(), counts.tolist()))
    total = int(counts.sum()) or 1
    named = {c: n for c, n in tally.items()
             if c in _ROOM_CLASSES and c != _UNDEFINED_CLASS}
    if named:
        best = max(named, key=named.get)
        if named[best] / total >= named_share:
            return int(best)
    room_only = {c: n for c, n in tally.items() if c in _ROOM_CLASSES}
    if room_only:
        return int(max(room_only, key=room_only.get))
    return int(max(tally, key=tally.get))


def _rooms_from_pred(rooms_pred, w, h):
    """Connected components of room-class pixels → labeled room polygons.

    The segmentation's wall band already separates adjacent rooms, so no extra
    doorway sealing is needed here: rasterizing the detected wall graph as a
    separator was measured to split nothing on the sample plans (it only shaved
    1-2% off each room's area). Regions that do span several named spaces are
    genuinely open-plan.
    """
    room_area_min = w * h * 0.002
    room_mask = np.isin(rooms_pred, list(_ROOM_CLASSES)).astype(np.uint8)
    n, labels, stats, cents = cv2.connectedComponentsWithStats(room_mask, connectivity=8)

    rooms = []
    for lb in range(1, n):
        area = float(stats[lb, cv2.CC_STAT_AREA])
        if area < room_area_min:
            continue
        x = int(stats[lb, cv2.CC_STAT_LEFT]); y = int(stats[lb, cv2.CC_STAT_TOP])
        rw = int(stats[lb, cv2.CC_STAT_WIDTH]); rh = int(stats[lb, cv2.CC_STAT_HEIGHT])

        region = labels == lb
        dominant = _dominant_room_class(rooms_pred[region])
        label_name = _ROOM_NAMES[dominant] if dominant < len(_ROOM_NAMES) else "room"

        mask = region.astype(np.uint8) * 255
        cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not cnts:
            continue
        cnt = max(cnts, key=cv2.contourArea)
        # Simplify enough to drop pixel staircase noise, but cap the tolerance:
        # a proportional-only epsilon scales with perimeter, so a large or
        # L-shaped room gets a tolerance big enough to cut its corners off.
        eps = min(0.01 * cv2.arcLength(cnt, True), max(3.0, min(w, h) * 0.006))
        approx = cv2.approxPolyDP(cnt, eps, True)
        polygon = [[int(p[0][0]), int(p[0][1])] for p in approx]

        rooms.append({
            "id": f"room_{lb}",
            "type": label_name,
            "area": round(area, 1),
            "bbox": {"x": x, "y": y, "w": rw, "h": rh},
            "centroid": {"x": int(cents[lb][0]), "y": int(cents[lb][1])},
            "polygon": polygon,
        })
    rooms.sort(key=lambda r: r["area"], reverse=True)
    return rooms


def _nearest_wall(cx, cy, walls):
    best, best_d = None, float("inf")
    for wall in walls:
        d = _point_seg_dist(cx, cy, wall["x1"], wall["y1"], wall["x2"], wall["y2"])
        if d < best_d:
            best_d, best = d, wall
    return best


def _nearest_wall_id(cx, cy, walls):
    wall = _nearest_wall(cx, cy, walls)
    return wall["id"] if wall else None


def _point_seg_dist(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    if dx == 0 and dy == 0:
        return math.hypot(px - x1, py - y1)
    t = ((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy)
    t = max(0.0, min(1.0, t))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def _openings_from_masks(icons_pred, walls, w, h):
    """Door/window blobs → opening dicts attached to the nearest wall."""
    openings = []
    min_area = max(20, w * h * 0.00005)
    gid = 0
    for icon_class, otype in ((_ICON_DOOR, "door"), (_ICON_WINDOW, "window")):
        mask = (icons_pred == icon_class).astype(np.uint8)
        n, labels, stats, cents = cv2.connectedComponentsWithStats(mask, connectivity=8)
        for lb in range(1, n):
            area = stats[lb, cv2.CC_STAT_AREA]
            if area < min_area:
                continue
            cx, cy = int(cents[lb][0]), int(cents[lb][1])
            bw = int(stats[lb, cv2.CC_STAT_WIDTH]); bh = int(stats[lb, cv2.CC_STAT_HEIGHT])
            openings.append({
                "id": f"opening_{gid}",
                "wall_id": _nearest_wall_id(cx, cy, walls),
                "x": cx, "y": cy,
                "width_px": float(max(bw, bh)),
                "type": otype,
            })
            gid += 1
    return openings


def _reclassify_wardrobes(rooms, openings, w, h):
    """Retag small, windowless rooms entered by 2+ doors as walk-in wardrobes.

    On a plan, a walk-in wardrobe is a small enclosed space with two folding-
    door symbols ('v v') and no window — CubiCasa detects it as a generic
    (undefined/storage) room. Size + door/window counts separate it cleanly
    from a small bathroom or store (which have a single door), so those keep
    their type.
    """
    area_cap = w * h * 0.025          # wardrobes are small
    margin = max(10, min(w, h) // 40)  # opening-to-room proximity
    doors = [o for o in openings if o["type"] == "door"]
    wins = [o for o in openings if o["type"] == "window"]

    def count_near(pts, b):
        return sum(
            1 for o in pts
            if (b["x"] - margin) <= o["x"] <= (b["x"] + b["w"] + margin)
            and (b["y"] - margin) <= o["y"] <= (b["y"] + b["h"] + margin)
        )

    for rm in rooms:
        if rm["type"] not in ("undefined", "storage", "other"):
            continue
        if rm["area"] > area_cap:
            continue
        b = rm["bbox"]
        if count_near(doors, b) >= 2 and count_near(wins, b) == 0:
            rm["type"] = "wardrobe"
    return rooms


def _room_evidence(rooms, rooms_pred, icons_pred, w, h):
    """Attach what the model saw inside each room, for room_naming.py.

    rm["evidence"] = {
      "classes": {room class: share of the room's pixels},
      "icons":   {fixture symbol: share of the room's pixels},
      "zones":   {room class: [x, y, share]}  centroid of that class's pixels,
    }
    Shares, not pixel counts, so the thresholds don't depend on resolution.
    The zone centroids let an open-plan space (living + kitchen with no wall
    between) say where each part is.
    """
    ys, xs = np.mgrid[0:h, 0:w]
    for rm in rooms:
        poly = np.array(rm["polygon"], dtype=np.int32)
        if len(poly) < 3:
            continue
        mask = np.zeros((h, w), np.uint8)
        cv2.fillPoly(mask, [poly], 1)
        inside = mask > 0
        total = int(inside.sum())
        if not total:
            continue
        rc = rooms_pred[inside]
        classes, zones = {}, {}
        for c in _ROOM_CLASSES:
            sel = rc == c
            n = int(sel.sum())
            if not n:
                continue
            name = _ROOM_NAMES[c]
            classes[name] = round(n / total, 3)
            if n / total >= 0.05:
                zones[name] = [int(xs[inside][sel].mean()), int(ys[inside][sel].mean()), round(n / total, 3)]
        ic = icons_pred[inside]
        icons = {}
        for c, name in _ICON_HINTS.items():
            n = int((ic == c).sum())
            if n:
                icons[name] = round(n / total, 4)
        rm["evidence"] = {"classes": classes, "icons": icons, "zones": zones}
    return rooms


def _scale_results(walls, rooms, openings, inv):
    """Scale all coordinates from working resolution back to original image."""
    if inv == 1.0:
        return walls, rooms, openings
    for wl in walls:
        wl["x1"] = int(wl["x1"] * inv); wl["y1"] = int(wl["y1"] * inv)
        wl["x2"] = int(wl["x2"] * inv); wl["y2"] = int(wl["y2"] * inv)
        wl["length"] = round(wl["length"] * inv, 1)
        wl["thickness"] = round(wl["thickness"] * inv, 2)
    for rm in rooms:
        rm["area"] = round(rm["area"] * inv * inv, 1)
        rm["bbox"] = {k: int(v * inv) for k, v in rm["bbox"].items()}
        rm["centroid"] = {k: int(v * inv) for k, v in rm["centroid"].items()}
        rm["polygon"] = [[int(x * inv), int(y * inv)] for x, y in rm["polygon"]]
        for z in rm.get("evidence", {}).get("zones", {}).values():
            z[0] = int(z[0] * inv); z[1] = int(z[1] * inv)
    for op in openings:
        op["x"] = int(op["x"] * inv); op["y"] = int(op["y"] * inv)
        op["width_px"] = round(op["width_px"] * inv, 1)
    return walls, rooms, openings


def _detect_skeleton(img):
    """Fallback: mask-based skeleton vectorization (used if junction
    post-processing fails or returns nothing)."""
    rooms_pred, icons_pred, (pw, ph) = _predict_masks(img)
    opening_pixels = np.isin(icons_pred, [_ICON_WINDOW, _ICON_DOOR])
    wall_mask = ((rooms_pred == _WALL_CLASS) | opening_pixels).astype(np.uint8)
    walls = _walls_from_mask(wall_mask, pw, ph)
    rooms = _rooms_from_pred(rooms_pred, pw, ph)
    _room_evidence(rooms, rooms_pred, icons_pred, pw, ph)
    openings = _openings_from_masks(icons_pred, walls, pw, ph)
    return walls, rooms, openings, pw, ph


def detect_floor_plan_ml(image_path: str) -> dict[str, Any]:
    """CubiCasa-based detection. Returns the same schema as
    detector.detect_floor_plan (plus a per-room `type` label).

    Primary path uses the model's wall-junction heatmaps (get_polygons) for
    topologically-connected, gap-free walls. Falls back to the skeleton
    vectorizer if post-processing fails or finds no walls.
    """
    img = cv2.imread(image_path)
    if img is None:
        raise ValueError(f"Cannot read image: {image_path}")
    orig_h, orig_w = img.shape[:2]

    method = "junction"
    try:
        prediction, (pw, ph) = _predict_full(img)
        walls, rooms, openings = _postprocess(prediction, pw, ph)
        if not walls:
            raise ValueError("junction post-processing found no walls")
    except Exception as exc:
        method = f"skeleton_fallback ({type(exc).__name__})"
        walls, rooms, openings, pw, ph = _detect_skeleton(img)

    inv = orig_w / pw  # aspect preserved by multiple-of-32 rounding
    rooms = _reclassify_wardrobes(rooms, openings, pw, ph)
    walls, rooms, openings = _scale_results(walls, rooms, openings, inv)

    stats = {
        "engine": "ml_cubicasa",
        "method": method,
        "image_size": {"width": orig_w, "height": orig_h},
        "processing_size": {"width": pw, "height": ph},
        "walls_final": len(walls),
        "rooms_detected": len(rooms),
        "openings_detected": len(openings),
        "doors": sum(1 for o in openings if o["type"] == "door"),
        "windows": sum(1 for o in openings if o["type"] == "window"),
        "wardrobes": sum(1 for r in rooms if r["type"] == "wardrobe"),
    }
    return {
        "image_size": {"width": orig_w, "height": orig_h},
        "walls": walls,
        "rooms": rooms,
        "openings": openings,
        "door_arcs": [],
        "stats": stats,
    }
