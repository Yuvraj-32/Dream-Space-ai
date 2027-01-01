"""Sliding doors: told from windows by their panels, and placed in the wall."""
import math

import pytest

from cad.sliding import find_sliding, place_sliding

T = 0.2
WALLS = [(0, 0, 2, 0, T), (3.6, 0, 6, 0, T)]              # a wall with a 1.6 m gap
JOINED = [(0, 0, 6, 0, T)]
WINDOW = {"type": "window", "x": 2.8, "y": 0.0, "width": 1.6}


def _box(x0, x1, y0, y1):
    return [(x0, y0, x1, y0), (x0, y1, x1, y1), (x0, y0, x0, y1), (x1, y0, x1, y1)]


STAGGERED = _box(2.0, 2.84, -0.03, 0.0) + _box(2.76, 3.6, 0.0, 0.03)
TRACKED = _box(2.0, 2.75, 0.0, 0.02) + _box(2.85, 3.6, 0.0, 0.02) + [(2.05, -0.03, 3.55, -0.03)]
WINDOW_LINES = [(2.0, y, 3.6, y) for y in (-0.1, -0.03, 0.03, 0.1)] + [(x, -0.1, x, 0.1) for x in (2.0, 3.6)]


def _turned(lines, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [(a * c - b * s, a * s + b * c, d * c - e * s, d * s + e * c) for a, b, d, e in lines]


@pytest.mark.parametrize("lines", [STAGGERED, TRACKED])
@pytest.mark.parametrize("deg", [0, 37, 90, 180])
def test_both_ways_of_drawing_one_are_found_at_any_angle(lines, deg):
    [u] = find_sliding(_turned(lines, deg))
    assert u["width"] == pytest.approx(1.6, abs=0.01) and u["panels"] == 2
    x, y = _turned([(2.8, 0, 2.8, 0)], deg)[0][:2]
    assert math.hypot(u["x"] - x, u["y"] - y) < 0.05


def test_direction_lines_were_drawn_in_does_not_matter():
    flipped = [(c, d, a, b) if i % 2 else (a, b, c, d) for i, (a, b, c, d) in enumerate(_turned(STAGGERED, 90))]
    assert len(find_sliding(flipped)) == 1


def test_a_window_is_not_a_sliding_door():
    assert find_sliding(WINDOW_LINES) == []
    two_panes = _box(2.0, 2.8, -0.02, 0.02) + _box(2.8, 3.6, -0.02, 0.02) + [(2.0, 0.1, 3.6, 0.1)]
    assert find_sliding(two_panes) == []


def test_the_window_becomes_a_door_in_the_same_place():
    walls, ops, n = place_sliding(JOINED, [WINDOW], WALLS, STAGGERED)
    assert n == 1 and [(o["type"], o["sliding"]) for o in ops] == [("door", True)]
    assert (ops[0]["x"], ops[0]["y"], ops[0]["width"]) == pytest.approx((2.8, 0.0, 1.6), abs=0.02)
    assert len(walls) == 1 and abs(walls[0][2] - walls[0][0]) == pytest.approx(6.0)


def test_a_door_nothing_was_found_for_is_added_and_its_wall_joined():
    walls, ops, n = place_sliding(WALLS, [], WALLS, TRACKED)
    assert n == 1 and len(walls) == 1 and ops[0]["width"] == pytest.approx(1.6)


def test_swing_doors_and_wardrobes_against_a_wall_are_left_alone():
    swing = {"type": "door", "x": 2.8, "y": 0.0, "width": 0.9, "chord": (2.4, 0, 3.3, 0)}
    assert place_sliding(JOINED, [swing], WALLS, STAGGERED) == (JOINED, [swing], 0)
    assert place_sliding(JOINED, [], JOINED, _moved(STAGGERED, 0.15)) == (JOINED, [], 0)      # in front of the wall
    assert place_sliding([(0, 3, 6, 3, T)], [], [(0, 3, 6, 3, T)], STAGGERED)[2] == 0


def _moved(lines, dy):
    return [(a, b + dy, c, d + dy) for a, b, c, d in lines]


def test_panels_between_the_faces_of_a_wall_are_a_door_even_with_its_thresholds_drawn():
    walls, ops, n = place_sliding(JOINED, [], JOINED, STAGGERED)     # the thresholds made the wall look unbroken
    assert n == 1 and ops[0]["type"] == "door" and ops[0]["width"] == pytest.approx(1.6)


def test_a_lift_door_on_the_face_of_a_thick_wall_becomes_a_door_in_that_wall():
    walls, raw = [(0, 0, 6, 0, 0.32)], [(0, 0, 2, 0, 0.32), (3.6, 0, 6, 0, 0.32)]
    _, ops, n = place_sliding(walls, [WINDOW], raw, _moved(TRACKED, 0.25))
    assert n == 1 and len(ops) == 1 and abs(ops[0]["y"]) < 0.01


def test_a_wide_door_in_a_gap_is_placed():
    wide = [(0, 0, 2, 0, T), (5.6, 0, 8, 0, T)]
    lines = _box(2.0, 3.84, -0.03, 0.0) + _box(3.76, 5.6, 0.0, 0.03)
    walls, ops, n = place_sliding(wide, [], wide, lines)
    assert n == 1 and len(walls) == 1 and ops[0]["width"] == pytest.approx(3.6)


def test_panels_that_no_wall_reaches_are_not_a_door():
    assert place_sliding([(8, 0, 12, 0, T)], [], [(8, 0, 12, 0, T)], STAGGERED)[2] == 0


def test_panels_overlapping_by_more_than_half_are_still_one_door():
    [u] = find_sliding(_box(0, 1.05, 0, 0.033) + _box(0.41, 1.46, 0.034, 0.067))
    assert u["width"] == pytest.approx(1.46)


CROSS = [(1.9, -3, 1.9, 3, T), (3.7, -3, 3.7, 3, T)]        # two side walls, the panels between them


def test_a_partition_door_between_two_side_walls_gets_its_own_wall():
    walls, ops, n = place_sliding(CROSS, [], CROSS, STAGGERED, STAGGERED)
    assert n == 1 and len(walls) == 3 and ops[0]["width"] == pytest.approx(1.6)


def test_a_built_in_wardrobe_is_not_a_door():
    back = CROSS + [(1.9, 0.6, 3.7, 0.6, T)]
    assert place_sliding(back, [], back, STAGGERED, STAGGERED)[2] == 0
    assert place_sliding(CROSS[:1], [], CROSS[:1], STAGGERED, STAGGERED)[2] == 0          # one end free


def test_a_shower_screen_does_not_split_the_bathroom():
    assert place_sliding(CROSS, [], CROSS, STAGGERED)[2] == 0        # not on a door or window layer
