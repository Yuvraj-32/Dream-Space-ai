"""Clean plan pictures: the sheet's border, sizes printed in an open plan, and the way out to a balcony."""
import pytest

from measurements import _calibrate
from ml_detector import _drop_sheet_border
from room_naming import open_balconies


def _wall(n, x1, y1, x2, y2):
    return {"id": f"wall_{n}", "x1": x1, "y1": y1, "x2": x2, "y2": y2, "thickness": 8}


HOUSE = [_wall(0, 300, 300, 700, 300), _wall(1, 700, 300, 700, 700), _wall(2, 700, 700, 300, 700),
         _wall(3, 300, 700, 300, 300), _wall(4, 500, 300, 500, 700)]
BORDER = [_wall(5, 20, 20, 980, 20), _wall(6, 980, 20, 980, 980), _wall(7, 980, 980, 20, 980), _wall(8, 20, 980, 20, 20)]


@pytest.mark.parametrize("sides", [BORDER, BORDER[:2], BORDER[2:3]])
def test_sheet_border_is_dropped_even_when_partly_seen(sides):
    assert _drop_sheet_border(HOUSE + sides, 1000, 1000) == HOUSE


def test_house_walls_are_kept():
    assert _drop_sheet_border(HOUSE, 1000, 1000) == HOUSE
    shed = _wall(9, 800, 400, 800, 500)                    # short: part of something, not a border
    assert _drop_sheet_border(HOUSE + [shed], 1000, 1000) == HOUSE + [shed]
    assert _drop_sheet_border(BORDER, 1000, 1000) == BORDER


def _tok(values, center):
    return {"text": "", "values_ft": values, "center": center, "conf": 0.9, "is_pair": True}


def _room(x, y, w, h):
    return {"bbox": {"x": x, "y": y, "w": w, "h": h}}


def test_sizes_printed_in_an_open_plan_do_not_set_the_scale():
    rooms = [_room(0, 0, 1200, 1200), _room(1300, 0, 500, 500), _room(1300, 600, 400, 300)]
    tokens = [_tok([10.8, 15.6], (300, 300)), _tok([14.2, 3.75], (800, 500)), _tok([10.6, 8.75], (300, 1000)),
              _tok([10.0, 10.0], (1500, 200)), _tok([8.0, 6.0], (1500, 700))]
    assert _calibrate(tokens, rooms, None) == pytest.approx(0.02)


def test_a_label_of_another_shape_is_not_this_rooms_size():
    assert _calibrate([_tok([14.0, 3.5], (50, 50))], [_room(0, 0, 100, 100)], None) is None


def _plan(*openings):
    return {"stats": {"scale_ft_per_px": 0.02}, "walls": [_wall(0, 0, 300, 1000, 300), _wall(1, 1000, 300, 1000, 900)],
            "openings": [{"wall_id": "wall_0", "y": 300, **o} for o in openings]}


def _text(x, y, word="BALCONY"):
    return [([(x, y)] * 4, word, 0.9)]


WIDE = {"type": "window", "x": 400, "width_px": 300}


def test_the_wide_window_facing_a_balcony_is_its_sliding_door():
    o = open_balconies(_plan(WIDE), _text(420, 150))["openings"][0]
    assert (o["type"], o["door_style"], o["leaves"]) == ("door", "sliding", 2)


@pytest.mark.parametrize("plan, text", [
    (_plan(WIDE, {"type": "door", "x": 620, "width_px": 130}), _text(450, 150)),      # it has a door already
    (_plan({**WIDE, "width_px": 120}), _text(420, 150)),                              # too narrow
    (_plan(WIDE), _text(420, 150, "BED ROOM")),
    (_plan(WIDE), []),
    (_plan(WIDE), None),
])
def test_other_windows_stay_windows(plan, text):
    assert open_balconies(plan, text)["openings"][0]["type"] == "window"


@pytest.mark.parametrize("printed, source", [(0.0200, "dimension_labels"), (0.0085, "door_width"), (0.0500, "door_width")])
def test_doors_overrule_a_printed_size_that_makes_them_impossible(printed, source):
    from main import _ensure_scale
    result = {"stats": {"scale_ft_per_px": printed}, "rooms": [], "walls": HOUSE + [_wall(9, 300, 300, 1700, 300)],
              "openings": [{"type": "door", "width_px": 125}] * 3}
    _ensure_scale(result)
    assert result["stats"]["scale_source"] == source
    assert result["stats"]["scale_ft_per_px"] == pytest.approx(0.02, rel=0.1)
