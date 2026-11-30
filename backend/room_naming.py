"""
room_naming.py — decide what each detected room is used for.

The ML model draws room boundaries well, but its per-pixel room class is often
"undefined" on plans unlike its training set (a marketing 2BHK came out with
both bedrooms unnamed). Furniture, captions and the tour all follow the room
type, so this module names rooms from every clue the plan offers, strongest
first. A room keeps the first name it gets:

  1. printed name   OCR text inside the room ("Bedroom 1", "Toilet"),
                    fuzzy-matched so a blurry "Bedroam" still counts
  2. symbols        fixture symbols the model saw inside the room: a toilet or
                    bathtub means a bathroom; appliances mean a kitchen (or a
                    utility room when small)
  3. model          the model's own named class (kept as it was)
  4. layout         plain floor-plan logic for rooms still unnamed: the
                    biggest space is the living room; a mid-sized room with a
                    window is a bedroom; small one-door rooms make up the
                    missing bathrooms (homes have roughly one per bedroom)

Open-plan spaces (living + dining + kitchen with no wall between) are one
room geometrically, so they get `zones`: where each part is, from the model's
per-pixel classes or from several printed names in one room.

Adds to each room: `type`, `type_source`, and `zones` when open-plan
([{"type", "x", "y"}] in image pixels). Removes the model's raw `evidence`.
"""
from difflib import SequenceMatcher
from typing import Optional

import cv2
import numpy as np

UNKNOWN = {"undefined", "other", "room", None, ""}

# Printed word -> room type. Indian and Western plan vocabulary.
_WORDS = {
    "bedroom": "bedroom", "bed": "bedroom", "master": "bedroom", "guest": "bedroom",
    "kitchen": "kitchen", "pantry": "kitchen",
    "living": "living_room", "drawing": "living_room", "lounge": "living_room",
    "family": "living_room", "hall": "living_room",
    "dining": "dining",
    "toilet": "bath", "bath": "bath", "bathroom": "bath", "washroom": "bath", "wc": "bath",
    "powder": "bath",
    "wash": "utility", "utility": "utility", "laundry": "utility",
    "store": "storage", "storage": "storage", "closet": "storage",
    "balcony": "balcony", "terrace": "balcony", "verandah": "balcony", "veranda": "balcony",
    "sitout": "balcony", "deck": "balcony", "patio": "balcony",
    "pooja": "puja", "puja": "puja", "mandir": "puja",
    "study": "study", "office": "study", "library": "study",
    "lobby": "entry", "passage": "entry", "foyer": "entry", "vestibule": "entry",
    "entrance": "entry", "corridor": "entry", "staircase": "entry", "stairs": "entry",
    "garage": "garage", "parking": "garage",
}
_MATCH = 0.75          # fuzzy similarity needed for a word of 4+ letters


def match_name(text: str) -> Optional[str]:
    """Room type for a printed label, tolerant of OCR misreads; None if none."""
    words = ["".join(c for c in w if c.isalpha()).lower() for w in text.replace("/", " ").split()]
    for w in words:
        if not w:
            continue
        if w in _WORDS:
            return _WORDS[w]
        if len(w) < 4:
            continue
        best, score = None, 0.0
        for key, kind in _WORDS.items():
            if len(key) < 4:
                continue
            s = SequenceMatcher(None, w, key).ratio()
            if s > score:
                best, score = kind, s
        if score >= _MATCH:
            return best
    return None


def _contour(room):
    return np.array(room["polygon"], dtype=np.float32).reshape(-1, 1, 2)


def _inside(room, x, y) -> bool:
    return len(room.get("polygon") or []) >= 3 and cv2.pointPolygonTest(_contour(room), (float(x), float(y)), False) >= 0


def attach_printed_names(result: dict, raw: list) -> dict:
    """Record OCR'd room names inside each room as room["printed_names"]."""
    rooms = result.get("rooms", [])
    for box, text, conf in raw or []:
        kind = match_name(text)
        if not kind:
            continue
        x = sum(p[0] for p in box) / 4
        y = sum(p[1] for p in box) / 4
        for rm in rooms:
            if _inside(rm, x, y):
                rm.setdefault("printed_names", []).append(
                    {"text": text.strip(), "type": kind, "x": int(x), "y": int(y), "conf": round(float(conf), 2)})
                # Show the printed text as the room's label only when it was
                # read cleanly; a fuzzy match ("Bedroam") names the type only.
                exact = any("".join(c for c in w if c.isalpha()).lower() in _WORDS for w in text.split())
                if exact and not rm.get("label"):
                    rm["label"] = text.strip()
                break
    return result


# ── geometry ────────────────────────────────────────────────────────────────
def _ft_per_px(result) -> float:
    s = (result.get("stats") or {}).get("scale_ft_per_px")
    if s:
        return float(s)
    xs = [v for w in result.get("walls", []) for v in (w["x1"], w["x2"])]
    ys = [v for w in result.get("walls", []) for v in (w["y1"], w["y2"])]
    long_px = max((max(xs) - min(xs)) if xs else 0, (max(ys) - min(ys)) if ys else 0) or 1000
    return 39.4 / long_px          # same fallback as the 3D stage: a 12 m home


def _sqft(room, ftpx) -> float:
    return float(room.get("area_sqft") or room.get("area", 0) * ftpx * ftpx)


def _aspect(room) -> float:
    pts = np.array(room["polygon"], dtype=np.float32)
    (_, _), (w, h), _ = cv2.minAreaRect(pts)
    return max(w, h) / max(min(w, h), 1.0)


def _openings_on(room, openings, kind, ftpx) -> int:
    """Doors/windows lying on this room's outline."""
    if len(room.get("polygon") or []) < 3:
        return 0
    c = _contour(room)
    n = 0
    for o in openings:
        if o.get("type") != kind:
            continue
        tol = max(0.5 * (o.get("width_px") or 0), 1.0 / ftpx)
        if abs(cv2.pointPolygonTest(c, (float(o["x"]), float(o["y"])), True)) <= tol:
            n += 1
    return n


def _set(room, kind, source):
    room["type"] = kind
    room["type_source"] = source


# ── the rules ───────────────────────────────────────────────────────────────
def name_rooms(result: dict) -> dict:
    rooms = result.get("rooms", [])
    if not rooms:
        return result
    ftpx = _ft_per_px(result)
    openings = result.get("openings", [])
    named = set()                                      # ids that keep their type

    for rm in rooms:
        rm["type_source"] = "model" if rm.get("type") not in UNKNOWN else None

    # 1. Printed names. Several different names in one room = open plan.
    for rm in rooms:
        names = rm.get("printed_names") or []
        kinds = []
        for n in names:
            if n["type"] not in kinds:
                kinds.append(n["type"])
        if not kinds:
            continue
        icons = (rm.get("evidence") or {}).get("icons", {})
        if kinds == ["bath"] and icons.get("appliance", 0) >= 0.006 and icons.get("toilet", 0) < 0.002:
            kinds = ["utility"]          # "washroom" with a washer/dryer and no WC is a laundry
        if len(kinds) == 1:
            _set(rm, kinds[0], "printed name")
        else:
            main = next((k for k in ("living_room", "dining", "kitchen") if k in kinds), kinds[0])
            _set(rm, main, "printed name")
            rm["zones"] = [{"type": n["type"], "x": n["x"], "y": n["y"]} for n in names]
        named.add(rm["id"])

    # 2. Fixture symbols.
    for rm in rooms:
        if rm["id"] in named:
            continue
        ev = rm.get("evidence") or {}
        icons = ev.get("icons", {})
        sq = _sqft(rm, ftpx)
        bathy = icons.get("toilet", 0) >= 0.004 or icons.get("bathtub", 0) >= 0.01
        if bathy and sq <= 120 and (rm["type"] in UNKNOWN | {"storage", "entry", "wardrobe"}
                                    or (rm["type"] == "bedroom" and sq < 70)):
            _set(rm, "bath", "symbols")
            named.add(rm["id"])
        elif not bathy and icons.get("appliance", 0) >= 0.006 and rm["type"] in UNKNOWN:
            _set(rm, "utility" if sq < 55 else "kitchen", "symbols")
            named.add(rm["id"])

    # 3. Open plan from the model's per-pixel classes: a big space that is
    #    part kitchen, part living (or unsure) is a living room with a kitchen.
    for rm in rooms:
        if rm.get("zones"):
            continue
        ev = rm.get("evidence") or {}
        cls, zones = ev.get("classes", {}), ev.get("zones", {})
        sq = _sqft(rm, ftpx)
        if sq < 150 or rm["type"] not in UNKNOWN | {"living_room", "kitchen"}:
            continue
        if rm["id"] in named and rm["type"] not in ("living_room", "kitchen"):
            continue
        if cls.get("kitchen", 0) >= 0.10 and "kitchen" in zones and cls.get("kitchen", 0) <= 0.6:
            kx, ky, _ = zones["kitchen"]
            out = [{"type": "kitchen", "x": kx, "y": ky}]
            # The living part: the model's living pixels, else the far side of
            # the room from the kitchen.
            if "living_room" in zones:
                lx, ly, _ = zones["living_room"]
            else:
                cx, cy = rm["centroid"]["x"], rm["centroid"]["y"]
                lx, ly = 2 * cx - kx, 2 * cy - ky
            out.append({"type": "living_room", "x": int(lx), "y": int(ly)})
            if sq >= 230:                         # room for a dining table between them
                out.append({"type": "dining", "x": int((kx + lx) / 2), "y": int((ky + ly) / 2)})
            _set(rm, "living_room", "model zones")
            rm["zones"] = out
            named.add(rm["id"])

    # 4. Layout. The biggest unnamed space is the living room when there is none.
    unknown = [r for r in rooms if r["type"] in UNKNOWN and len(r.get("polygon") or []) >= 3]
    if not any(r["type"] == "living_room" for r in rooms):
        big = [r for r in unknown if _sqft(r, ftpx) >= 120]
        if big:
            lr = max(big, key=lambda r: (_openings_on(r, openings, "door", ftpx) >= 2, _sqft(r, ftpx)))
            _set(lr, "living_room", "layout")
            unknown.remove(lr)

    # Bedrooms: mid-sized, not a corridor, with a window (or a wardrobe symbol).
    for rm in list(unknown):
        sq = _sqft(rm, ftpx)
        windows = _openings_on(rm, openings, "window", ftpx)
        closet = (rm.get("evidence") or {}).get("icons", {}).get("closet", 0) >= 0.002
        if 70 <= sq <= 260 and _aspect(rm) <= 2.6 and (windows >= 1 or closet):
            _set(rm, "bedroom", "layout")
            unknown.remove(rm)

    # Missing bathrooms: homes have about one per bedroom. Small rooms with a
    # single door make up the shortfall, biggest first.
    beds = sum(1 for r in rooms if r["type"] == "bedroom")
    baths = sum(1 for r in rooms if r["type"] == "bath")
    if baths < beds:
        cands = [r for r in unknown
                 if 20 <= _sqft(r, ftpx) <= 65 and _aspect(r) <= 3.0
                 and _openings_on(r, openings, "door", ftpx) == 1]
        for rm in sorted(cands, key=lambda r: -_sqft(r, ftpx))[: beds - baths]:
            _set(rm, "bath", "layout")
            unknown.remove(rm)

    for rm in rooms:
        rm.pop("evidence", None)
        if rm.get("type_source") is None:
            rm["type_source"] = "unknown"
    return result
