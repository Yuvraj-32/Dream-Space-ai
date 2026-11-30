"""room_naming.py: printed names, fixture symbols, open-plan zones, layout rules.

Synthetic rooms (no model needed): a 1 ft = 10 px plan.
"""
from room_naming import match_name, attach_printed_names, name_rooms

FT = 0.1  # ft per px


def box(rid, x, y, w_ft, h_ft, type_="undefined", evidence=None):
    w, h = w_ft / FT, h_ft / FT
    return {
        "id": rid, "type": type_,
        "polygon": [[x, y], [x + w, y], [x + w, y + h], [x, y + h]],
        "bbox": {"x": x, "y": y, "w": w, "h": h},
        "centroid": {"x": x + w / 2, "y": y + h / 2},
        "area": w * h, "area_sqft": w_ft * h_ft,
        "evidence": evidence or {"classes": {}, "icons": {}, "zones": {}},
    }


def plan(rooms, openings=()):
    walls = [{"x1": 0, "y1": 0, "x2": 600, "y2": 0}, {"x1": 0, "y1": 0, "x2": 0, "y2": 400}]
    return {"rooms": rooms, "openings": list(openings), "walls": walls, "stats": {"scale_ft_per_px": FT}}


def test_fuzzy_printed_names():
    assert match_name("Bedroom 1") == "bedroom"
    assert match_name("Bedroam 1") == "bedroom"          # OCR misread
    assert match_name("MASTER BEDROOM") == "bedroom"
    assert match_name("Drawing Room") == "living_room"
    assert match_name("Toilet") == "bath"
    assert match_name("Sore") == "storage"                # "Store", misread
    assert match_name("10'0\" X 13'10\"") is None
    assert match_name("Ci-i 0") is None


def test_printed_name_wins_and_open_plan_zones():
    rooms = [box("a", 0, 0, 20, 15), box("b", 300, 0, 12, 10, "living_room")]
    raw = [([[10, 10], [60, 10], [60, 30], [10, 30]], "Kitchen", 0.4),
           ([[150, 100], [200, 100], [200, 120], [150, 120]], "Dining", 0.4),
           ([[310, 10], [360, 10], [360, 30], [310, 30]], "Bedroom 2", 0.3)]
    r = plan(rooms)
    attach_printed_names(r, raw)
    name_rooms(r)
    a, b = r["rooms"]
    assert a["type"] == "dining" and a["type_source"] == "printed name"
    assert {z["type"] for z in a["zones"]} == {"kitchen", "dining"}
    assert b["type"] == "bedroom"                          # printed name beats the model's guess
    assert "evidence" not in a


def test_symbols_name_bath_kitchen_and_laundry():
    rooms = [box("wc", 0, 0, 6, 8, evidence={"classes": {}, "icons": {"toilet": 0.03}, "zones": {}}),
             box("k", 100, 0, 10, 10, evidence={"classes": {}, "icons": {"appliance": 0.05, "sink": 0.02}, "zones": {}}),
             box("u", 300, 0, 5, 6, evidence={"classes": {}, "icons": {"appliance": 0.05}, "zones": {}})]
    r = name_rooms(plan(rooms))
    assert [x["type"] for x in r["rooms"]] == ["bath", "kitchen", "utility"]
    assert all(x["type_source"] == "symbols" for x in r["rooms"])


def test_open_plan_from_model_classes():
    ev = {"classes": {"kitchen": 0.3, "undefined": 0.6, "living_room": 0.1},
          "icons": {}, "zones": {"kitchen": [40, 120, 0.3], "living_room": [200, 40, 0.1]}}
    r = name_rooms(plan([box("o", 0, 0, 25, 15, "kitchen", ev)]))
    rm = r["rooms"][0]
    assert rm["type"] == "living_room" and rm["type_source"] == "model zones"
    assert [z["type"] for z in rm["zones"]] == ["kitchen", "living_room", "dining"]


def test_layout_rules_living_bedrooms_and_missing_bath():
    # 22x18 hall, two 12x11 rooms with windows, two small one-door rooms.
    hall = box("hall", 0, 0, 22, 18)
    b1, b2 = box("b1", 300, 0, 12, 11), box("b2", 300, 200, 12, 11)
    t1, s1 = box("t1", 0, 300, 5, 7), box("s1", 100, 300, 3, 4)
    openings = [
        {"type": "window", "x": 360, "y": 0, "width_px": 30},
        {"type": "window", "x": 360, "y": 310, "width_px": 30},
        {"type": "door", "x": 25, "y": 300, "width_px": 25},     # on t1's top edge
        {"type": "door", "x": 115, "y": 300, "width_px": 25},    # s1 is too small to be a bath
        {"type": "door", "x": 220, "y": 50, "width_px": 30},
        {"type": "door", "x": 100, "y": 180, "width_px": 30},
    ]
    r = name_rooms(plan([hall, b1, b2, t1, s1], openings))
    types = {x["id"]: x["type"] for x in r["rooms"]}
    assert types == {"hall": "living_room", "b1": "bedroom", "b2": "bedroom", "t1": "bath", "s1": "undefined"}
    assert r["rooms"][-1]["type_source"] == "unknown"


def test_model_names_are_kept():
    r = name_rooms(plan([box("k", 0, 0, 10, 9, "kitchen"), box("x", 200, 0, 30, 20, "bedroom")]))
    assert [x["type"] for x in r["rooms"]] == ["kitchen", "bedroom"]
    assert all(x["type_source"] == "model" for x in r["rooms"])
