"""Confidence scores: the evidence read around an opening, and what the score does with it."""
import pytest

from cad import confidence as C

T = 0.2
WALLS = [(0, 0, 2, 0, T), (3.5, 0, 6, 0, T)]                   # a wall with a 1.5 m gap
JOINED = [(0, 0, 6, 0, T)]
WINDOW = {"type": "window", "x": 2.75, "y": 0.0, "width": 1.5, "wall_index": 0}


def _lines(offsets, source, x0=2.0, x1=3.5):
    ends = [(x, -T / 2, x, T / 2, "wall") for x in (2.0, 3.5)]
    return [(x0, y, x1, y, source) for y in offsets] + ends


def _scene(lines, arcs=(), texts=()):
    return C.Scene(lines, list(arcs), WALLS, JOINED, [], texts)


def _swing(x, y, r, source, leaf=None):
    return (x, y, r, 90.0, x + r, y, x, y + r, source, leaf)


def test_window_drawn_like_a_window_is_sure():
    e = C.evidence(WINDOW, _scene(_lines([-0.1, -0.03, 0.03, 0.1], "window")))
    assert (e["full_lines"], e["inner_lines"], e["caps"], e["cover_window"], e["wall_under"]) == (4, 2, 2, 1.0, 0.0)
    s = C.score(e)
    assert s["confidence_level"] == "high" and s["reasons"] == []


def test_stray_lines_in_a_plan_that_has_a_window_layer_are_only_suggested():
    elsewhere = [(10, 5, 12, 5, "window")]
    door = _swing(1.9, 0.0, 0.9, "door")
    e = C.evidence(WINDOW, _scene([(2.0, 0.1, 3.5, 0.1, "other")] + elsewhere, [door]))
    s = C.score(e)
    assert s["confidence_level"] == "low"
    assert "its lines aren't on the window layer" in s["reasons"] and len(s["reasons"]) <= 3


def test_no_window_layer_in_the_plan_is_not_held_against_a_window():
    e = C.evidence(WINDOW, _scene(_lines([-0.1, 0.0, 0.1], "other")))
    assert C.style(e) == "plain"
    s = C.score(e)
    assert s["confidence_level"] == "high"


def test_door_in_a_gap_with_leaf_and_swing_is_sure_and_one_with_nothing_is_not():
    op = {"type": "door", "x": 2.45, "y": 0.0, "width": 0.9, "wall_index": 0, "chord": (2.0, 0.0, 2.9, 0.0)}
    walls = [(0, 0, 2, 0, T), (2.9, 0, 6, 0, T)]
    jambs = [(x, -T / 2, x, T / 2, "wall") for x in (2.0, 2.9)]
    good = C.evidence(op, C.Scene(jambs, [_swing(2.0, 0.0, 0.9, "door", 1)], walls, JOINED, []))
    assert good["caps"] == 2 and good["leaf_drawn"] and C.score(good)["confidence_level"] == "high"
    through = [(1.0, y, 4.0, y, "other") for y in (-0.1, -0.05, 0.0, 0.05, 0.1)]
    bad = C.evidence(op, C.Scene(through, [_swing(2.0, 0.0, 0.9, "other")], [(0, 0, 2, 0, T)], JOINED, []))
    s = C.score(bad)
    assert s["confidence"] < C.score(good)["confidence"] and s["confidence_level"] != "high" and s["reasons"]


@pytest.mark.parametrize("text,kind", [("D1", "door"), ("W-2", "window"), ("V1", "window"), ("M0921", "door"),
                                       ("C1515", "window"), ("BEDROOM", None), ("WC", None), ("12'-0\"", None), ("DN", None)])
def test_schedule_tags(text, kind):
    e = C.evidence(WINDOW, _scene(_lines([0.0], "window"), texts=[(2.75, 0.5, text)]))
    assert e["tag"] == kind


def test_every_check_has_points():
    for checks, points in ((C.DOOR_CHECKS, C.DOOR_POINTS), (C.WINDOW_CHECKS, C.SHARED_POINTS),
                           (C.SEPARATE_WINDOW_CHECKS, C.SEPARATE_POINTS), (C.PLAIN_WINDOW_CHECKS, C.PLAIN_POINTS),
                           (C.WINDOW_CHECKS, C.REALLY_DOOR_POINTS)):
        assert set(points) == set(checks) | {"base"}
