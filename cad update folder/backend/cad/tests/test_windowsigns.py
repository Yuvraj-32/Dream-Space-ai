"""Windows drawn like doors: told apart by layer name, frame and glass, without touching real doors."""
import pytest

from cad.gaps import bridge_windows
from cad.sliding import find_sliding, place_sliding
from cad.windowsigns import Lines, place_windows, sash_swings, sash_windows, window_units

T = 0.2
WALLS = [(0, 0, 2, 0, T), (3.6, 0, 6, 0, T)]              # a wall with a 1.6 m gap
JOINED = [(0, 0, 6, 0, T)]


def _box(x0, x1, y0, y1):
    return [(x0, y0, x1, y0), (x0, y1, x1, y1), (x0, y0, x0, y1), (x1, y0, x1, y1)]


def _shift(lines, dx):
    return [(a + dx, b, c + dx, d) for a, b, c, d in lines]


PANELS = _box(2.05, 2.84, -0.03, 0.0) + _box(2.76, 3.55, 0.0, 0.03)
FRAME = _box(2.0, 2.05, -0.06, 0.06) + _box(3.55, 3.6, -0.06, 0.06)
PLAIN = {"type": "window", "x": 90.0, "y": 0.0, "width": 1.2}


def _windows(lines, window_lines=(), openings=(), separate=False):
    return window_units(find_sliding(lines), window_lines, Lines(lines), list(openings), separate)


def test_the_window_layer_is_believed_when_doors_have_their_own():
    assert _windows(PANELS, PANELS, separate=True) == {0}
    assert _windows(PANELS, PANELS, separate=False) == set()         # one layer for everything says nothing


def test_framed_units_are_windows_only_when_most_windows_look_like_them():
    three = [s for dx in (0, 10, 20) for s in _shift(PANELS + FRAME, dx)]
    assert len(_windows(three)) == 3
    assert _windows(three, openings=[{**PLAIN, "x": 90.0 + 5 * k} for k in range(4)]) == set()
    assert _windows(PANELS + FRAME) == set()                         # a single one may well be the balcony door
    assert _windows([s for dx in (0, 10, 20) for s in _shift(PANELS, dx)]) == set()      # no frame


def test_a_sliding_window_is_not_turned_into_a_door():
    walls, ops, n = place_sliding(WALLS, [], WALLS, PANELS, (), lambda units, found: {0})
    assert (ops, n) == ([], 0)
    walls, ops = place_windows(find_sliding(PANELS), walls, ops)
    assert len(walls) == 1 and [o["type"] for o in ops] == ["window"] and ops[0]["x"] == pytest.approx(2.8, abs=0.02)
    assert place_windows(find_sliding(PANELS), walls, ops) == (walls, ops)               # once is enough


def _sash(hinge, tip, up=0.7):
    """A 90 degree swing hinged on the wall's face, closing at `tip`; its leaf stands open."""
    return (hinge, 0.1, abs(tip - hinge), 90.0, tip, 0.1, hinge, 0.1 + up, 1)


PAIR = [_sash(2.05, 2.8), _sash(3.55, 2.8)]
GLASS = [(2.05, 0.0, 3.55, 0.0)]
DOORS = [_sash(20.0 + 3 * k, 20.8 + 3 * k) for k in range(4)]


def test_open_sashes_on_the_window_layer_are_one_window():
    sashes = sash_swings(PAIR, PAIR, Lines(GLASS), WALLS, True)
    assert len(sashes) == 2
    [w] = sash_windows(list(sashes.values()))
    assert (w["x"], w["width"]) == pytest.approx((2.8, 1.5))


def test_a_glass_door_on_the_window_layer_stays_a_door():
    assert sash_swings(PAIR, PAIR, Lines([]), WALLS, True) == {}     # nothing crosses its doorway


def test_without_names_sashes_need_plain_doors_beside_them():
    lines = Lines(GLASS + FRAME)
    assert len(sash_swings(PAIR + DOORS, [], lines, WALLS, False)) == 2
    # an office that draws each door with its frame and closed leaf: nothing here is called a window
    assert sash_swings(PAIR, [], lines, WALLS, False) == {}


def test_single_framed_doors_are_not_taken_for_sashes():
    one = [_sash(2.05, 3.55)]
    assert sash_swings(one + DOORS, [], Lines(GLASS + FRAME), WALLS, False) == {}


def _gap(x, glass):
    faces = [(x, y, x + 1.2, y) for y in (-0.1, 0.1)]
    return faces + ([(x, 0.0, x + 1.2, 0.0)] if glass else [])


ROW = [(0, 0, 2, 0, T), (3.2, 0, 5, 0, T), (6.2, 0, 8, 0, T), (9.2, 0, 11, 0, T)]


def test_a_gap_with_only_the_walls_faces_is_wall_when_the_other_windows_have_glass():
    walls, found = bridge_windows(ROW, _gap(2, True) + _gap(5, True) + _gap(8, False))
    assert len(walls) == 1 and sorted(round(w["x"], 1) for w in found) == [2.6, 5.6]


def test_an_office_that_draws_windows_as_two_lines_keeps_them():
    assert len(bridge_windows(ROW, _gap(2, False) + _gap(5, False) + _gap(8, False))[1]) == 3
