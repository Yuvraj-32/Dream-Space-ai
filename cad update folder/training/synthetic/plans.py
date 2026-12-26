"""Twelve hand-planned layouts for training drawings. Only the design lives here: build.py draws it.

Rooms are (name, type, x0, y0, x1, y1[, kind]) on wall centre lines, y up, the road or main view at the bottom.
kind: "in" (default), "rail" (balcony, wash yard: railing), "slab" (parking, otla: edge line only), "duct" (open to sky).
open:    pairs of rooms with no wall between them.
doors:   (room it swings into, other room or side N/S/E/W of the building, width m, where, style)
         where = "lo" / "hi" (hinged beside that end of the shared wall: low or high x/y) or "mid"
windows: (room, side, width m, where)
"""


def plan(slug, title, unit, rooms, doors, windows, open=(), plot=None):
    f = 0.3048 if unit == "ft" else 1.0
    return {"slug": slug, "title": title, "unit": unit, "open": [frozenset(p) for p in open],
            "rooms": [{"name": r[0], "type": r[1], "box": [v * f for v in r[2:6]], "kind": r[6] if len(r) > 6 else "in"}
                      for r in rooms],
            "doors": [(*d, "single") if len(d) == 4 else d for d in doors], "windows": windows,
            "plot": [v * f for v in plot] if plot else None}


PLANS = [
    # ── Indian flats ─────────────────────────────────────────────
    plan("flat_1rk", "1 RK STUDIO FLAT", "ft", [
        ("LIVING / BED ROOM", "living_room", 0, 4, 12, 20), ("BALCONY", "outdoor", 0, 0, 12, 4, "rail"),
        ("KITCHEN", "kitchen", 12, 12, 20, 20), ("TOILET", "bath", 12, 7, 20, 12)],
        [("LIVING / BED ROOM", "N", 1.0, "lo"), ("KITCHEN", "LIVING / BED ROOM", 0.8, "lo"),
         ("TOILET", "LIVING / BED ROOM", 0.75, "hi"), ("LIVING / BED ROOM", "BALCONY", 1.8, "mid", "sliding")],
        [("KITCHEN", "E", 1.2, "mid"), ("TOILET", "E", 0.6, "mid"), ("LIVING / BED ROOM", "W", 1.5, "mid")]),

    plan("flat_1bhk", "1 BHK FLAT", "ft", [
        ("LIVING / DINING", "living_room", 0, 5, 11, 23), ("BALCONY", "outdoor", 0, 1, 11, 5, "rail"),
        ("BED ROOM", "bedroom", 11, 1, 22, 11.5), ("PASSAGE", "entry", 11, 11.5, 15, 16),
        ("TOILET", "bath", 15, 11.5, 22, 16), ("KITCHEN", "kitchen", 11, 16, 18.5, 23),
        ("UTILITY", "storage", 18.5, 16, 22, 23, "rail")],
        [("LIVING / DINING", "N", 1.0, "lo"), ("BED ROOM", "PASSAGE", 0.9, "lo"), ("TOILET", "PASSAGE", 0.75, "lo"),
         ("KITCHEN", "LIVING / DINING", 0.8, "lo"), ("UTILITY", "KITCHEN", 0.75, "lo"),
         ("LIVING / DINING", "BALCONY", 1.8, "mid", "sliding")],
        [("BED ROOM", "S", 1.5, "mid"), ("BED ROOM", "E", 1.2, "mid"), ("TOILET", "E", 0.6, "mid"),
         ("KITCHEN", "N", 1.2, "mid"), ("LIVING / DINING", "W", 1.5, "mid")],
        open=[("LIVING / DINING", "PASSAGE")]),

    plan("flat_2bhk", "2 BHK FLAT", "ft", [
        ("LIVING ROOM", "living_room", 0, 4, 11.5, 20), ("BALCONY", "outdoor", 0, 0, 11.5, 4, "rail"),
        ("DINING", "dining", 0, 20, 11.5, 29), ("KITCHEN", "kitchen", 11.5, 20, 20, 29),
        ("WASH AREA", "storage", 11.5, 29, 20, 33, "rail"), ("PASSAGE", "entry", 11.5, 16, 25.5, 20),
        ("BED ROOM 2", "bedroom", 11.5, 4, 21.5, 16), ("MASTER BED ROOM", "bedroom", 21.5, 4, 33, 16),
        ("ATT. TOILET", "bath", 25.5, 16, 33, 21), ("COMMON TOILET", "bath", 20, 20, 25.5, 27.5)],
        [("DINING", "N", 1.05, "lo"), ("KITCHEN", "DINING", 0.85, "lo"), ("WASH AREA", "KITCHEN", 0.75, "hi"),
         ("BED ROOM 2", "PASSAGE", 0.9, "lo"), ("MASTER BED ROOM", "PASSAGE", 0.9, "lo"),
         ("ATT. TOILET", "MASTER BED ROOM", 0.75, "lo"), ("COMMON TOILET", "PASSAGE", 0.75, "lo"),
         ("LIVING ROOM", "BALCONY", 2.1, "mid", "sliding")],
        [("BED ROOM 2", "S", 1.5, "mid"), ("MASTER BED ROOM", "S", 1.8, "mid"), ("MASTER BED ROOM", "E", 1.2, "mid"),
         ("ATT. TOILET", "E", 0.6, "mid"), ("COMMON TOILET", "N", 0.6, "mid"), ("KITCHEN", "N", 1.0, "lo"),
         ("DINING", "W", 1.2, "mid"), ("LIVING ROOM", "W", 1.5, "mid")],
        open=[("LIVING ROOM", "DINING"), ("LIVING ROOM", "PASSAGE")]),

    plan("flat_3bhk", "3 BHK FLAT", "ft", [
        ("BALCONY", "outdoor", 13, 0, 27, 5, "rail"), ("LIVING ROOM", "living_room", 13, 5, 27, 20),
        ("DINING", "dining", 13, 20, 27, 31), ("FOYER", "entry", 13, 31, 20, 36), ("POOJA", "pooja", 20, 31, 23.5, 36),
        ("STORE", "storage", 23.5, 31, 27, 36), ("KITCHEN", "kitchen", 27, 25, 36, 36),
        ("UTILITY", "storage", 36, 25, 41, 33, "rail"), ("LOBBY", "entry", 27, 18, 31.5, 25),
        ("DRESS", "closet", 31.5, 18, 36, 25), ("TOILET 1", "bath", 36, 18, 41, 25),
        ("MASTER BED ROOM", "bedroom", 27, 5, 41, 18), ("BED ROOM 2", "bedroom", 0, 5, 13, 17),
        ("TOILET 2", "bath", 0, 17, 9, 21.5), ("COMMON TOILET", "bath", 0, 21.5, 9, 26),
        ("PASSAGE", "entry", 9, 17, 13, 26), ("BED ROOM 3", "bedroom", 0, 26, 13, 36)],
        [("FOYER", "N", 1.1, "lo"), ("POOJA", "DINING", 0.75, "lo", "double"), ("STORE", "DINING", 0.75, "hi"),
         ("KITCHEN", "DINING", 0.9, "lo"), ("UTILITY", "KITCHEN", 0.8, "hi"), ("MASTER BED ROOM", "LOBBY", 0.95, "lo"),
         ("DRESS", "MASTER BED ROOM", 0.8, "lo"), ("TOILET 1", "DRESS", 0.75, "hi"), ("BED ROOM 2", "PASSAGE", 0.9, "hi"),
         ("TOILET 2", "BED ROOM 2", 0.75, "lo"), ("COMMON TOILET", "PASSAGE", 0.75, "lo"),
         ("BED ROOM 3", "PASSAGE", 0.9, "hi"), ("LIVING ROOM", "BALCONY", 2.4, "mid", "sliding")],
        [("MASTER BED ROOM", "S", 1.8, "mid"), ("MASTER BED ROOM", "E", 1.5, "mid"), ("BED ROOM 2", "S", 1.5, "mid"),
         ("BED ROOM 2", "W", 1.2, "mid"), ("BED ROOM 3", "W", 1.5, "mid"), ("BED ROOM 3", "N", 1.2, "mid"),
         ("TOILET 1", "E", 0.6, "mid"), ("TOILET 2", "W", 0.6, "mid"), ("COMMON TOILET", "W", 0.6, "mid"),
         ("KITCHEN", "N", 1.5, "mid"), ("STORE", "N", 0.6, "mid"), ("POOJA", "N", 0.6, "mid")],
        open=[("LIVING ROOM", "DINING"), ("DINING", "FOYER"), ("LOBBY", "LIVING ROOM"), ("LOBBY", "DINING"),
              ("PASSAGE", "LIVING ROOM"), ("PASSAGE", "DINING")]),

    # ── Indian bungalows ─────────────────────────────────────────
    plan("bungalow_30x40", "30' X 40' BUNGALOW - GROUND FLOOR", "ft", [
        ("PARKING", "garage", 3, 2, 14, 16, "slab"), ("OTLA", "outdoor", 14, 2, 21, 6, "slab"),
        ("LIVING ROOM", "living_room", 14, 6, 27, 20), ("STAIR", "stairs", 3, 16, 10, 27.5),
        ("PASSAGE", "entry", 10, 16, 14, 27.5), ("DINING", "dining", 14, 20, 22.5, 27.5),
        ("COMMON TOILET", "bath", 22.5, 20, 27, 27.5), ("BED ROOM", "bedroom", 3, 27.5, 14, 38),
        ("ATT. TOILET", "bath", 14, 33, 19, 38), ("STORE", "storage", 14, 27.5, 19, 33),
        ("KITCHEN", "kitchen", 19, 27.5, 27, 38)],
        [("LIVING ROOM", "OTLA", 1.2, "lo", "double"), ("BED ROOM", "PASSAGE", 0.9, "hi"),
         ("ATT. TOILET", "BED ROOM", 0.75, "lo"), ("COMMON TOILET", "DINING", 0.75, "lo"),
         ("KITCHEN", "DINING", 0.8, "lo"), ("STORE", "KITCHEN", 0.75, "lo"), ("PASSAGE", "PARKING", 0.9, "lo")],
        [("LIVING ROOM", "E", 1.8, "mid"), ("LIVING ROOM", "S", 1.2, "hi"), ("BED ROOM", "N", 1.5, "mid"),
         ("BED ROOM", "W", 1.2, "mid"), ("ATT. TOILET", "N", 0.6, "mid"), ("COMMON TOILET", "E", 0.6, "mid"),
         ("KITCHEN", "E", 1.2, "mid"), ("KITCHEN", "N", 1.2, "mid"), ("STAIR", "W", 1.2, "mid")],
        open=[("LIVING ROOM", "PASSAGE"), ("LIVING ROOM", "DINING"), ("PASSAGE", "DINING"), ("PASSAGE", "STAIR")],
        plot=(0, 0, 30, 40)),

    plan("bungalow_40x60", "40' X 60' BUNGALOW - GROUND FLOOR", "ft", [
        ("PARKING", "garage", 4, 8, 16, 24, "slab"), ("OTLA", "outdoor", 16, 11, 24, 16, "slab"),
        ("DRAWING ROOM", "living_room", 16, 16, 36, 29), ("STAIR", "stairs", 4, 24, 16, 32),
        ("DINING", "dining", 16, 29, 27, 41), ("POOJA", "pooja", 27, 29, 31.5, 34),
        ("STORE", "storage", 31.5, 29, 36, 34), ("KITCHEN", "kitchen", 27, 34, 36, 46),
        ("CHOKDI", "outdoor", 27, 46, 36, 50, "rail"), ("COMMON TOILET", "bath", 4, 32, 11, 37),
        ("PASSAGE", "entry", 11, 32, 16, 37), ("BED ROOM", "bedroom", 4, 37, 16, 50),
        ("DRESS", "closet", 16, 41, 21, 50), ("ATT. TOILET", "bath", 21, 41, 27, 50)],
        [("DRAWING ROOM", "OTLA", 1.35, "lo", "double"), ("KITCHEN", "DINING", 0.9, "lo"),
         ("POOJA", "DINING", 0.9, "mid", "double"), ("STORE", "KITCHEN", 0.75, "hi"), ("CHOKDI", "KITCHEN", 0.8, "lo"),
         ("COMMON TOILET", "PASSAGE", 0.75, "lo"), ("BED ROOM", "PASSAGE", 0.95, "hi"), ("DRESS", "BED ROOM", 0.85, "lo"),
         ("ATT. TOILET", "DRESS", 0.75, "lo")],
        [("DRAWING ROOM", "E", 1.8, "mid"), ("DRAWING ROOM", "S", 2.1, "mid"), ("BED ROOM", "W", 1.8, "mid"),
         ("BED ROOM", "N", 1.5, "mid"), ("ATT. TOILET", "N", 0.6, "mid"), ("COMMON TOILET", "W", 0.6, "mid"),
         ("KITCHEN", "E", 1.5, "mid"), ("STORE", "E", 0.6, "mid"), ("STAIR", "W", 1.2, "mid"), ("DRESS", "N", 0.6, "mid")],
        open=[("DRAWING ROOM", "DINING"), ("DRAWING ROOM", "STAIR"), ("DINING", "STAIR"), ("PASSAGE", "DINING")],
        plot=(0, 0, 40, 60)),

    plan("rowhouse_18x50", "18' X 50' ROW HOUSE - GROUND FLOOR", "ft", [
        ("PARKING", "garage", 7, 0, 18, 14, "slab"), ("OTLA", "outdoor", 0, 8, 7, 14, "slab"),
        ("LIVING ROOM", "living_room", 0, 14, 11, 29), ("STAIR", "stairs", 11, 14, 18, 25),
        ("PASSAGE", "entry", 11, 25, 18, 29), ("KITCHEN / DINING", "kitchen", 0, 29, 11, 39),
        ("TOILET", "bath", 11, 29, 18, 33.5), ("O.T.S.", "duct", 11, 33.5, 18, 39, "duct"),
        ("CHOKDI", "outdoor", 0, 39, 18, 43, "rail")],
        [("LIVING ROOM", "OTLA", 1.05, "lo"), ("TOILET", "PASSAGE", 0.75, "hi"), ("KITCHEN / DINING", "LIVING ROOM", 0.9, "hi"),
         ("CHOKDI", "KITCHEN / DINING", 0.8, "hi")],
        [("LIVING ROOM", "PARKING", 1.0, "mid"), ("STAIR", "PARKING", 1.2, "mid"), ("TOILET", "O.T.S.", 0.6, "mid"),
         ("KITCHEN / DINING", "CHOKDI", 1.2, "lo"), ("KITCHEN / DINING", "O.T.S.", 0.9, "mid")],
        open=[("LIVING ROOM", "PASSAGE"), ("PASSAGE", "STAIR")], plot=(0, 0, 18, 50)),

    plan("bungalow_first_floor", "4 BED BUNGALOW - FIRST FLOOR", "ft", [
        ("BALCONY", "outdoor", 12, 2, 21, 6, "rail"), ("FAMILY LOUNGE", "living_room", 12, 6, 21, 32),
        ("BED ROOM 2", "bedroom", 0, 2, 12, 15), ("TOILET 2", "bath", 0, 15, 7, 20), ("DRESS 2", "closet", 7, 15, 12, 20),
        ("STAIR", "stairs", 0, 20, 12, 28), ("BED ROOM 4", "bedroom", 0, 28, 12, 41), ("TOILET 4", "bath", 12, 32, 16.5, 41),
        ("TOILET 3", "bath", 16.5, 32, 21, 41), ("MASTER BED ROOM", "bedroom", 21, 2, 35, 16),
        ("DRESS", "closet", 21, 16, 28, 23), ("MASTER TOILET", "bath", 28, 16, 35, 23), ("BED ROOM 3", "bedroom", 21, 23, 35, 36)],
        [("FAMILY LOUNGE", "BALCONY", 1.8, "mid", "sliding"), ("BED ROOM 2", "FAMILY LOUNGE", 0.9, "hi"),
         ("TOILET 2", "BED ROOM 2", 0.75, "lo"), ("DRESS 2", "BED ROOM 2", 0.8, "lo"), ("BED ROOM 4", "FAMILY LOUNGE", 0.9, "lo"),
         ("TOILET 4", "BED ROOM 4", 0.75, "lo"), ("TOILET 3", "BED ROOM 3", 0.75, "lo"),
         ("MASTER BED ROOM", "FAMILY LOUNGE", 0.95, "hi"), ("DRESS", "MASTER BED ROOM", 0.85, "hi"),
         ("MASTER TOILET", "DRESS", 0.75, "lo"), ("BED ROOM 3", "FAMILY LOUNGE", 0.9, "lo")],
        [("BED ROOM 2", "S", 1.8, "mid"), ("BED ROOM 2", "W", 1.5, "mid"), ("TOILET 2", "W", 0.6, "mid"),
         ("STAIR", "W", 1.2, "mid"), ("BED ROOM 4", "W", 1.5, "mid"), ("BED ROOM 4", "N", 1.5, "mid"),
         ("TOILET 4", "N", 0.6, "mid"), ("TOILET 3", "N", 0.6, "mid"), ("MASTER BED ROOM", "S", 2.1, "mid"),
         ("MASTER BED ROOM", "E", 1.5, "mid"), ("MASTER TOILET", "E", 0.6, "mid"), ("BED ROOM 3", "E", 1.8, "mid"),
         ("BED ROOM 3", "N", 1.5, "mid")],
        open=[("FAMILY LOUNGE", "STAIR")]),

    # ── Western houses ───────────────────────────────────────────
    plan("ranch_3bed", "THREE BEDROOM RANCH HOUSE", "m", [
        ("GARAGE", "garage", 0, 0, 6, 6.2), ("LAUNDRY", "storage", 0, 6.2, 3.4, 8.8), ("PANTRY", "kitchen", 3.4, 6.2, 6, 8.8),
        ("KITCHEN", "kitchen", 0, 8.8, 6, 12.8), ("DINING", "dining", 6, 9.2, 12, 12.8), ("LIVING ROOM", "living_room", 6, 4.6, 12, 9.2),
        ("ENTRY", "entry", 6, 1, 8.5, 4.6), ("STUDY", "office", 8.5, 1, 12, 4.6), ("PATIO", "outdoor", 6, 12.8, 12, 15.6, "slab"),
        ("BEDROOM 2", "bedroom", 12, 1, 16, 4.6), ("BEDROOM 3", "bedroom", 16, 1, 19.8, 4.6),
        ("CORRIDOR", "entry", 12, 4.6, 17.2, 5.8), ("LOBBY", "entry", 15.9, 5.8, 17.2, 8.2), ("CLOSET", "closet", 12, 5.8, 15.9, 8.2),
        ("BATHROOM", "bath", 17.2, 4.6, 19.8, 7.4), ("MASTER BATH", "bath", 17.2, 7.4, 19.8, 10),
        ("MASTER BEDROOM", "bedroom", 12, 8.2, 17.2, 12.8)],
        [("ENTRY", "S", 1.0, "lo"), ("LAUNDRY", "GARAGE", 0.85, "hi"), ("KITCHEN", "LAUNDRY", 0.85, "hi"),
         ("PANTRY", "KITCHEN", 0.75, "hi"), ("STUDY", "ENTRY", 0.85, "hi"), ("DINING", "PATIO", 2.4, "mid", "sliding"),
         ("BEDROOM 2", "CORRIDOR", 0.85, "lo"), ("BEDROOM 3", "CORRIDOR", 0.85, "lo"), ("BATHROOM", "CORRIDOR", 0.75, "lo"),
         ("MASTER BEDROOM", "LOBBY", 0.85, "lo"), ("CLOSET", "MASTER BEDROOM", 0.8, "lo"), ("MASTER BATH", "MASTER BEDROOM", 0.75, "lo")],
        [("STUDY", "S", 1.5, "mid"), ("BEDROOM 2", "S", 1.5, "mid"), ("BEDROOM 3", "S", 1.5, "mid"), ("BEDROOM 3", "E", 0.9, "mid"),
         ("BATHROOM", "E", 0.6, "mid"), ("MASTER BATH", "E", 0.6, "mid"), ("MASTER BEDROOM", "N", 2.1, "mid"),
         ("KITCHEN", "N", 1.8, "mid"), ("KITCHEN", "W", 1.2, "mid"), ("LAUNDRY", "W", 0.9, "mid"), ("GARAGE", "W", 1.2, "mid")],
        open=[("LIVING ROOM", "DINING"), ("KITCHEN", "DINING"), ("ENTRY", "LIVING ROOM"), ("LIVING ROOM", "CORRIDOR"),
              ("CORRIDOR", "LOBBY")]),

    plan("cottage_2bed", "TWO BEDROOM COTTAGE", "m", [
        ("PORCH", "outdoor", 0, -1.8, 5.4, 0, "slab"), ("LIVING ROOM", "living_room", 0, 0, 5.4, 5), ("KITCHEN / DINING", "kitchen", 0, 5, 5.4, 9.6),
        ("CORRIDOR", "entry", 5.4, 3.8, 6.7, 9.6), ("BEDROOM 1", "bedroom", 5.4, 0, 9.8, 3.8), ("BATHROOM", "bath", 6.7, 3.8, 9.8, 6),
        ("BEDROOM 2", "bedroom", 6.7, 6, 9.8, 9.6), ("DECK", "outdoor", 0, 9.6, 5.4, 12, "slab")],
        [("LIVING ROOM", "PORCH", 0.95, "lo"), ("BEDROOM 1", "CORRIDOR", 0.85, "lo"), ("BATHROOM", "CORRIDOR", 0.75, "lo"),
         ("BEDROOM 2", "CORRIDOR", 0.85, "lo"), ("KITCHEN / DINING", "DECK", 2.0, "hi", "sliding"), ("CORRIDOR", "N", 0.9, "hi")],
        [("LIVING ROOM", "PORCH", 1.5, "hi"), ("LIVING ROOM", "W", 1.8, "mid"), ("KITCHEN / DINING", "W", 1.5, "mid"),
         ("BEDROOM 1", "S", 1.5, "mid"), ("BEDROOM 1", "E", 1.2, "mid"), ("BATHROOM", "E", 0.6, "mid"), ("BEDROOM 2", "E", 1.5, "mid")],
        open=[("LIVING ROOM", "KITCHEN / DINING"), ("LIVING ROOM", "CORRIDOR")]),

    # ── Small offices and shops ──────────────────────────────────
    plan("office_small", "SMALL OFFICE - TYPICAL FLOOR", "m", [
        ("RECEPTION LOBBY", "entry", 0, 0, 4, 4), ("CONFERENCE", "office", 4, 0, 9, 4), ("MD OFFICE", "office", 9, 0, 13, 4),
        ("OPEN OFFICE", "office", 0, 4, 9, 10.5), ("PASSAGE", "entry", 9, 4, 13, 5.3), ("OFFICE 2", "office", 9, 5.3, 13, 8.3),
        ("PANTRY", "kitchen", 9, 8.3, 13, 10.5), ("GENTS TOILET", "bath", 0, 10.5, 2.5, 12.7), ("LADIES TOILET", "bath", 2.5, 10.5, 5, 12.7),
        ("STORE", "storage", 5, 10.5, 7.4, 12.7)],
        [("RECEPTION LOBBY", "S", 1.5, "mid", "double"), ("OPEN OFFICE", "RECEPTION LOBBY", 1.0, "lo"), ("CONFERENCE", "OPEN OFFICE", 0.95, "hi"),
         ("MD OFFICE", "PASSAGE", 0.9, "hi"), ("OFFICE 2", "PASSAGE", 0.9, "lo"), ("PANTRY", "OPEN OFFICE", 0.85, "lo"),
         ("GENTS TOILET", "OPEN OFFICE", 0.75, "hi"), ("LADIES TOILET", "OPEN OFFICE", 0.75, "lo"), ("STORE", "OPEN OFFICE", 0.8, "hi")],
        [("CONFERENCE", "S", 2.4, "mid"), ("MD OFFICE", "S", 1.8, "mid"), ("MD OFFICE", "E", 1.5, "mid"), ("OFFICE 2", "E", 1.5, "mid"),
         ("PANTRY", "E", 0.9, "mid"), ("OPEN OFFICE", "W", 2.4, "mid"), ("GENTS TOILET", "N", 0.6, "mid"), ("LADIES TOILET", "N", 0.6, "mid"),
         ("STORE", "N", 0.6, "mid")],
        open=[("OPEN OFFICE", "PASSAGE")]),

    plan("showroom", "RETAIL SHOWROOM WITH OFFICE", "m", [
        ("SHOWROOM", "shop", 0, 0, 7, 9), ("OFFICE", "office", 7, 5, 10.5, 9), ("STORE", "storage", 0, 9, 3.2, 12.5),
        ("PASSAGE", "entry", 3.2, 9, 4.5, 12.5), ("PANTRY", "kitchen", 4.5, 9, 7, 10.8), ("STAFF TOILET", "bath", 4.5, 10.8, 7, 12.5)],
        [("SHOWROOM", "S", 1.8, "mid", "double"), ("OFFICE", "SHOWROOM", 0.9, "lo"), ("PASSAGE", "SHOWROOM", 0.9, "lo"),
         ("STORE", "PASSAGE", 0.9, "lo"), ("PANTRY", "PASSAGE", 0.75, "lo"), ("STAFF TOILET", "PASSAGE", 0.75, "lo"), ("PASSAGE", "N", 0.9, "lo")],
        [("SHOWROOM", "S", 1.8, "lo"), ("SHOWROOM", "S", 1.8, "hi"), ("OFFICE", "E", 1.5, "mid"), ("PANTRY", "E", 0.9, "mid"),
         ("STAFF TOILET", "E", 0.6, "mid"), ("STORE", "W", 0.9, "mid")]),
]
