"""Rooms (rooms.py, spaces.py): falsely split rooms, rooms without walls, names.

Run from backend/:  venv/Scripts/python.exe -m pytest "../cad update folder/backend/cad/tests"
"""
import math

import ezdxf
import numpy as np
import pytest

from cad.loader import _record_for
from cad.openings import _door_from_arc
from cad.orphans import _shift
from cad.rooms import find_rooms
from cad.spaces import boxes
from cad.vocab import names_furniture, room_type_for
from cad.walls import build_walls

T = 0.2


def _box(x0, y0, x1, y1):
    return [(x0, y0, x1, y0, T), (x1, y0, x1, y1, T), (x1, y1, x0, y1, T), (x0, y1, x0, y0, T)]


def _door(x, y):
    return {"type": "door", "x": x, "y": y}


def _at(rooms, x, y):
    """The room whose polygon holds the point, or None."""
    for r in rooms:
        inside, P = False, r["polygon_m"]
        for (ax, ay), (bx, by) in zip(P, P[1:] + P[:1]):
            if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
                inside = not inside
        if inside:
            return r
    return None


# ── one room, cut by a closing line ───────────────────────────────────
def test_bay_of_a_bedroom_is_not_a_room_of_its_own():
    # An L-shaped bedroom: the closing line from the inner corner would cut the 1.4 m entrance bay off.
    walls = [(0, 0, 1.4, 0, T), (1.4, 0, 1.4, 1.5, T), (1.4, 1.5, 5, 1.5, T), (5, 1.5, 5, 5, T),
             (5, 5, 0, 5, T), (0, 5, 0, 0, T)]
    rooms = find_rooms(walls, [(3, 3.5, "BEDROOM 1")], 5, 5, [_door(0.7, 0)])
    assert len(rooms) == 1 and rooms[0]["type"] == "bedroom"
    assert _at(rooms, 0.7, 0.7) is rooms[0]


def test_rooms_with_a_real_doorway_stay_apart():
    walls = _box(0, 0, 8, 4) + [(4, 0, 4, 1.5, T), (4, 2.5, 4, 4, T)]
    rooms = find_rooms(walls, [(2, 2, "BEDROOM"), (6, 2, "KITCHEN")], 8, 4, [_door(4, 2)])
    assert sorted(r["type"] for r in rooms) == ["bedroom", "kitchen"]


def test_unnamed_room_behind_a_doorway_is_not_swallowed():
    walls = _box(0, 0, 8, 4) + [(4, 0, 4, 1.5, T), (4, 2.5, 4, 4, T)]
    rooms = find_rooms(walls, [(2, 2, "BEDROOM")], 8, 4, [_door(4, 2)])
    assert len(rooms) == 2 and _at(rooms, 6, 2)["type"] != "bedroom"


def test_passage_beside_a_hall_keeps_its_own_space():
    # A 1.2 m wide, 5 m long passage opening at full width into a living room.
    walls = [(0, 0, 5, 0, T), (5, 0, 5, 5, T), (5, 5, 0, 5, T), (0, 5, 0, 0, T)][:1] + [
        (5, 0, 5, 2, T), (5, 3.2, 5, 5, T), (5, 5, 0, 5, T), (0, 5, 0, 0, T),
        (5, 2, 10, 2, T), (5, 3.2, 10, 3.2, T), (10, 2, 10, 3.2, T)]
    rooms = find_rooms(walls, [(2, 2.5, "LIVING ROOM")], 10, 5)
    assert _at(rooms, 2, 1) is not None and _at(rooms, 8, 2.6) is not None
    assert _at(rooms, 2, 1) is not _at(rooms, 8, 2.6)


def test_gap_between_two_buildings_is_outside():
    walls = _box(0, 0, 4, 4) + _box(5.2, 0, 9, 4)
    rooms = find_rooms(walls, [(2, 2, "BEDROOM"), (7, 2, "KITCHEN")], 9, 4)
    assert len(rooms) == 2 and _at(rooms, 4.6, 2) is None


# ── rooms the walls don't close ───────────────────────────────────────
TERRACE = [(0, 0, 5, 0), (5, 0, 5, -3), (5, -3, 0, -3), (0, -3, 0, 0)]


def _with_terrace(lines, name="OPEN TERRACE"):
    up = 3.0                                                # the drawing starts at the terrace's far edge
    walls = [(a, b + up, c, d + up, t) for a, b, c, d, t in _box(0, 0, 5, 4)]
    lines = [(a, b + up, c, d + up) for a, b, c, d in lines]
    return find_rooms(walls, [(2, 2 + up, "BEDROOM"), (2, -1.5 + up, name)], 5, 7, [], lines)


def test_terrace_outlined_by_thin_lines_is_found():
    room = _at(_with_terrace(TERRACE), 2, 1.5)
    assert room["type"] == "outdoor" and room["area_m2"] == pytest.approx(14.5, abs=1.0)


def test_line_that_runs_through_the_walls_does_not_cut_it():
    grid = (1.0, -3.5, 1.0, 4.5)
    assert _at(_with_terrace(TERRACE + [grid]), 2, 1.5)["area_m2"] == pytest.approx(14.5, abs=1.0)


def test_open_outline_gives_no_room():
    assert len(_with_terrace(TERRACE[:1] + TERRACE[2:])) == 1


def test_outline_without_a_room_name_gives_no_room():
    assert len(_with_terrace(TERRACE, "SECTION A")) == 1


def test_outlines_alone_are_no_plan():
    assert find_rooms([], [(2, 1.5, "OPEN TERRACE")], 5, 7, [], [(a, b + 3, c, d + 3) for a, b, c, d in TERRACE]) == []


# ── names ─────────────────────────────────────────────────────────────
def test_name_that_starts_on_the_wall_names_the_room_it_runs_into():
    walls = _box(0, 0, 8, 4) + [(4, 0, 4, 4, T)]
    rooms = find_rooms(walls, [(2, 2, "BEDROOM"), (4.0, 2, "BATH 8'-0\"X6'-0\"")], 8, 4)
    assert _at(rooms, 6, 2)["type"] == "bath" and _at(rooms, 2, 2)["type"] == "bedroom"


def test_wardrobe_does_not_name_a_bedroom():
    rooms = find_rooms(_box(0, 0, 4, 4), [(2, 2, "WARDROBE"), (0.6, 0.6, "BEDROOM 2")], 4, 4)
    assert [r["type"] for r in rooms] == ["bedroom"]


@pytest.mark.parametrize("text,kind", [
    ("ROOF OVER GARAGE", None), ("LIVING ROOM BELOW", None), ("PORCH ROOF", None),
    ("ROOF TERRACE", "outdoor"), ("LIVING ROOM CEILING HT 9'-0\"", "living_room"),
    ("MASTER WASHROOM", "bath"), ("MASTER B/ROOM", "bedroom"), ("MASTER BED ROOM", "bedroom")])
def test_room_words(text, kind):
    assert room_type_for(text) == kind


def test_furniture_words():
    assert names_furniture("2'9\" DEEP WARDROBE") and not names_furniture("DINING TABLE")


# ── where a text is printed ───────────────────────────────────────────
def _middle(add):
    return _record_for(add(ezdxf.new().modelspace()), "0", None, 0, 0.01).middle


def test_text_middle_follows_alignment_and_rotation():
    text = lambda m, **a: m.add_text("ABCDE", height=1.0, dxfattribs={"insert": (10, 10), **a})
    x, y = _middle(text)
    assert 11 < x < 13 and y == pytest.approx(10.5)
    x, y = _middle(lambda m: text(m, rotation=90))
    assert x == pytest.approx(9.5) and 11 < y < 13
    centred = dict(halign=1, valign=2, align_point=(30, 30))
    assert _middle(lambda m: text(m, **centred)) == pytest.approx((30, 30))
    mtext = lambda place: lambda m: m.add_mtext("ABCDE", dxfattribs={
        "insert": (10, 10), "char_height": 1.0, "attachment_point": place})
    assert _middle(mtext(5)) == pytest.approx((10, 10))
    x, y = _middle(mtext(1))
    assert x > 11 and y < 10


def test_text_middle_moves_with_a_recovered_block():
    rec = _record_for(ezdxf.new().modelspace().add_text("BATH", height=1.0), "0", None, 0, 0.01)
    x, y = rec.middle
    _shift(rec, 100, 5)
    assert rec.middle == pytest.approx((x + 100, y + 5))


# ── thin partitions, a door in front of a wall ────────────────────────
def _faces(x1, y1, x2, y2, t):
    L = math.hypot(x2 - x1, y2 - y1)
    nx, ny = -(y2 - y1) / L * t / 2, (x2 - x1) / L * t / 2
    return [(x1 + nx, y1 + ny, x2 + nx, y2 + ny), (x1 - nx, y1 - ny, x2 - nx, y2 - ny)]


HOUSE = [s for w in ((0, 0, 24, 0), (0, 5, 24, 5), (0, 10, 24, 10), (0, 0, 0, 10), (4, 0, 4, 10), (12, 0, 12, 10),
                     (18, 0, 18, 10), (24, 0, 24, 10)) for s in _faces(*w, 0.2)]     # a few 10 cm walls are rare in it


def _thin(walls):
    return [w for w in walls if w[4] < 0.13]


def test_thin_store_partition_between_walls_is_kept():
    walls, info = build_walls(HOUSE + _faces(4.1, 1.5, 6, 1.5, 0.1) + _faces(6, 1.5, 6, 0.1, 0.1), [])
    assert info["thin_partitions"] == 2 and len(_thin(walls)) == 2


def test_thin_pair_that_ends_in_the_room_is_not_a_wall():
    walls, _ = build_walls(HOUSE + _faces(4.1, 1.5, 6, 1.5, 0.1), [])        # a counter
    assert not _thin(walls)


def test_door_is_not_put_in_front_of_a_solid_wall():
    # Quarter circle at the end of a wall stub; one way across it lies 0.3 m in front of a solid wall.
    wall = (6, 3.4, 12, 3.4, 0.2)
    arc = (9.0, 3.0, 0.9, 90.0, 8.1, 3.0, 9.0, 2.1)
    door = _door_from_arc(arc, [wall])
    assert door["x"] == pytest.approx(9.0, abs=0.05) and door["y"] == pytest.approx(2.55, abs=0.05)


def test_boxes_hold_each_space_exactly():
    """Numbers may be missing, and spaces may share rows and columns."""
    labels = np.zeros((40, 60), np.int32)
    labels[2:9, 5:30], labels[20:39, 0:4], labels[4:6, 10:12], labels[39, 59] = 1, 4, 7, 9
    found = boxes(labels)
    assert set(found) == {1, 4, 7, 9}
    for k, box in found.items():
        ys, xs = np.nonzero(labels == k)
        assert box == (slice(ys.min(), ys.max() + 1), slice(xs.min(), xs.max() + 1))
    assert boxes(np.zeros((5, 5), np.int32)) == {}
