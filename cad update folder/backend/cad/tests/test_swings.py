"""Doors drawn half open or with small leaves."""
import math

import pytest

from cad.confidence import Scene, evidence
from cad.swings import find_leaves, place_swings

T = 0.2
WALLS = [(0, 0, 2, 0, T), (2.9, 0, 6, 0, T)]               # a wall with a 0.9 m gap
JOINED = [(0, 0, 6, 0, T)]
WINDOW = {"type": "window", "x": 2.45, "y": 0.0, "width": 0.9}


def _arc(cx, cy, r, a0, a1):
    p = lambda a: (cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a)))   # noqa: E731
    return (cx, cy, r, abs(a1 - a0), *p(a0), *p(a1))


def _leaf(cx, cy, r, a):
    return (cx, cy, cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a)))


HALF_OPEN = ([_arc(2, 0, 0.9, 0, 45)], [_leaf(2, 0, 0.9, 45)])
CUPBOARD = ([_arc(2, 0, 0.45, 0, 45), _arc(2.9, 0, 0.45, 135, 180)], [_leaf(2, 0, 0.45, 45), _leaf(2.9, 0, 0.45, 135)])


def test_a_half_open_door_replaces_the_window_in_its_doorway():
    walls, ops, n = place_swings(JOINED, [dict(WINDOW)], WALLS, *HALF_OPEN)
    assert n == 1 and len(walls) == 1
    [door] = ops
    assert door["type"] == "door" and door["leaves"] == 1
    assert (door["x"], door["width"]) == (pytest.approx(2.45), pytest.approx(0.9))
    assert door["chord"] == pytest.approx((2, 0, 2.9, 0)) and door["leaf_end"][1] > 0.5


def test_two_small_leaves_are_one_double_door():
    _, [door], n = place_swings(JOINED, [dict(WINDOW)], WALLS, *CUPBOARD)
    assert n == 1 and door["leaves"] == 2 and door["width"] == pytest.approx(0.9)


def test_one_is_added_where_the_wall_gap_was_empty():
    walls, [door], n = place_swings(WALLS, [], WALLS, *HALF_OPEN)
    assert n == 1 and len(walls) == 1 and door["type"] == "door"


def test_an_arc_without_a_leaf_is_not_a_door():
    assert find_leaves(HALF_OPEN[0], []) == []
    assert place_swings(JOINED, [dict(WINDOW)], WALLS, HALF_OPEN[0], [])[2] == 0


def test_a_lone_small_leaf_must_be_on_a_door_layer():
    corner = ([_arc(2, 0, 0.45, 0, 45)], [_leaf(2, 0, 0.45, 45)])
    assert place_swings(WALLS, [], WALLS, *corner)[2] == 0
    assert place_swings(WALLS, [], WALLS, *corner, corner[1])[2] == 1


def test_an_opening_sash_leaves_its_window_a_window():
    sash, wide = ([_arc(2, 0, 0.5, 0, 45)], [_leaf(2, 0, 0.5, 45)]), {**WINDOW, "x": 2.9, "width": 1.8}
    assert place_swings(JOINED, [wide], WALLS, *sash, sash[1]) == (JOINED, [wide], 0)


def test_an_arc_a_little_off_does_not_tilt_the_wall():
    walls, [door], n = place_swings(JOINED, [dict(WINDOW)], WALLS, [_arc(2, 0, 0.9, -2.5, 45)], HALF_OPEN[1])
    assert n == 1 and door["y"] == pytest.approx(0.0, abs=0.03)
    [w] = walls
    assert w[1] == pytest.approx(w[3], abs=1e-6)


def test_a_cupboard_against_a_solid_wall_is_not_a_door():
    assert place_swings(JOINED, [], JOINED, *HALF_OPEN)[2] == 0


def test_the_usual_quarter_swing_is_left_to_openings():
    assert find_leaves([_arc(2, 0, 0.9, 0, 90)], [_leaf(2, 0, 0.9, 90)]) == []


def test_the_small_leaf_of_an_unequal_double_door_widens_the_door():
    big = {"type": "door", "x": 2.3, "y": 0.0, "width": 0.6, "chord": (2, 0, 2.6, 0)}
    _, [door], n = place_swings(JOINED, [big], WALLS, [_arc(2.9, 0, 0.3, 90, 180)], [_leaf(2.9, 0, 0.3, 90)])
    assert n == 1 and door["leaves"] == 2
    assert (door["x"], door["width"]) == (pytest.approx(2.45), pytest.approx(0.9))


def test_its_own_swing_and_leaf_count_as_evidence():
    walls, [door], _ = place_swings(JOINED, [dict(WINDOW)], WALLS, *HALF_OPEN)
    scene = Scene([], [(*a, "door", None) for a in HALF_OPEN[0]], WALLS, walls, [])
    e = evidence({**door, "wall_index": 0}, scene)
    assert e["swings"] == 1 and e["leaf_drawn"] and e["swing_source"] == "door"


WIDE_GAP = [(0, 0, 2, 0, T), (3.6, 0, 6, 0, T)]            # a 1.6 m doorway
WIDE = ([_arc(2, 0, 1.6, 0, 90)], [_leaf(2, 0, 1.6, 90)])


def test_a_wide_leaf_between_two_walls_is_a_door():
    walls, [door], n = place_swings(WIDE_GAP, [], WIDE_GAP, *WIDE)
    assert n == 1 and len(walls) == 1 and door["width"] == pytest.approx(1.6) and door["leaves"] == 1


def test_a_wide_leaf_with_a_free_end_is_not_a_door():
    one_side = [(0, 0, 2, 0, T)]
    assert place_swings(one_side, [], one_side, *WIDE)[2] == 0


def test_leaves_wider_than_the_limit_are_still_left_out():
    huge = ([_arc(2, 0, 2.0, 0, 90)], [_leaf(2, 0, 2.0, 90)])
    wide_gap = [(0, 0, 2, 0, T), (4, 0, 6, 0, T)]
    assert place_swings(wide_gap, [], wide_gap, *huge)[2] == 0
