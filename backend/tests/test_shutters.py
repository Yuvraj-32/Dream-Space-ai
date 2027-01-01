"""Openings go where the picture draws them, windows with open shutters are not doors, and one labelled room does not outvote the doors."""
import cv2
import numpy as np
import pytest

from shutters import shuttered_windows
from snap_openings import snap_openings

LEFT, RIGHT, TOP, BOTTOM = 200, 320, 292, 308            # the gap in a wall 16 px thick


def _plan(tmp_path, openings, side=1400, paper=255):
    """A wall 20 px thick with windows at 300-420 and 600-720, and a doorway at 900-990."""
    img = np.full((600, side, 3), paper, np.uint8)
    for x1, x2 in ((100, 300), (420, 600), (720, 900), (990, 1150)):
        cv2.rectangle(img, (x1, 290), (x2, 310), (0, 0, 0), 2)
    for x1, x2 in ((300, 420), (600, 720)):
        for y in (290, 300, 310):
            cv2.line(img, (x1, y), (x2, y), (0, 0, 0), 1)
    path = tmp_path / "plan.png"
    cv2.imwrite(str(path), img)
    result = {"image_size": {"width": side, "height": 600},
              "walls": [{"id": "w", "x1": 100, "y1": 300, "x2": 1150, "y2": 300, "thickness": 20}],
              "openings": [{"id": "", "type": t, "wall_id": "w", "x": x, "y": 300, "width_px": w, "confidence": c}
                           for t, x, w, c in openings]}
    snap_openings(result, str(path))
    return [(o["type"], round(o["x"], -1), round(o["width_px"], -1)) for o in result["openings"]]


FIRST, SECOND, DOOR = ("window", 360, 120), ("window", 660, 120), ("door", 940, 90)


def test_openings_go_where_they_are_drawn(tmp_path):
    found = [("window", 330, 200, 0.8), ("window", 690, 70, 0.8), ("door", 960, 110, 0.8)]
    assert _plan(tmp_path, found) == [FIRST, SECOND, DOOR]


def test_two_halves_of_one_window_are_joined(tmp_path):
    found = [("window", 330, 60, 0.8), ("window", 390, 60, 0.7), ("window", 660, 120, 0.8)]
    assert _plan(tmp_path, found) == [FIRST, SECOND]


@pytest.mark.parametrize("how", [{"side": 1180}, {"paper": 220}])
def test_small_or_shaded_pictures_are_left_alone(tmp_path, how):
    assert _plan(tmp_path, [("window", 330, 200, 0.8)], **how) == [("window", 330, 200)]


def _read(tmp_path, glass, leaves, colour=(0, 0, 0), **opening):
    img = np.full((500, 1300, 3), 255, np.uint8)
    for x1, x2 in ((40, LEFT), (RIGHT, 480)):
        cv2.rectangle(img, (x1, TOP), (x2, BOTTOM), (0, 0, 0), 1)
    if glass:
        for y in (TOP, 300, BOTTOM):
            cv2.line(img, (LEFT, y), (RIGHT, y), colour, 1)
    if leaves:
        r = (RIGHT - LEFT) // 2
        for hinge, a, b in ((LEFT, 0, 90), (RIGHT, 90, 180)):
            cv2.line(img, (hinge, BOTTOM), (hinge, BOTTOM + r), colour, 1)
            cv2.ellipse(img, (hinge, BOTTOM), (r, r), 0, a, b, colour, 1)
    path = tmp_path / "plan.png"
    cv2.imwrite(str(path), img)
    result = {"image_size": {"width": 1300, "height": 500},
              "walls": [{"id": "w", "x1": 40, "y1": 300, "x2": 480, "y2": 300, "thickness": 16}],
              "openings": [{"type": "door", "wall_id": "w", "x": 260, "y": 300, "width_px": 120, **opening}]}
    shuttered_windows(result, str(path))
    return result["openings"][0]["type"]


@pytest.mark.parametrize("colour", [(0, 0, 0), (230, 230, 120)])
def test_glass_with_open_leaves_is_a_window(tmp_path, colour):
    assert _read(tmp_path, glass=True, leaves=True, colour=colour) == "window"


def test_a_double_door_stays_a_door(tmp_path):
    assert _read(tmp_path, glass=False, leaves=True) == "door"


def test_a_sliding_door_stays_a_door(tmp_path):
    assert _read(tmp_path, glass=True, leaves=False) == "door"
    assert _read(tmp_path, glass=True, leaves=True, door_style="sliding") == "door"


@pytest.mark.parametrize("rooms, source", [(1, "door_width"), (3, "dimension_labels")])
def test_one_labelled_room_does_not_make_the_plan_smaller_than_its_doors(rooms, source):
    from main import _ensure_scale
    walls = [{"id": "w", "x1": 300, "y1": 300, "x2": 1700, "y2": 300, "thickness": 8},
             {"id": "v", "x1": 300, "y1": 300, "x2": 300, "y2": 900, "thickness": 8}]
    result = {"stats": {"scale_ft_per_px": 0.0165, "scale_rooms": rooms}, "rooms": [], "walls": walls,
              "openings": [{"type": "door", "width_px": 131}] * 3}            # the doors say 0.020
    _ensure_scale(result)
    assert result["stats"]["scale_source"] == source
