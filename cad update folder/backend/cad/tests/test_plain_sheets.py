"""Presentation sheets: several floors in one border, plain gaps for doors, furniture on the wall layer."""
from cad import curves
from cad.clusters import _cut_apart, _stands_clear
from cad.curves import Bend
from cad.doorways import find_doorways, place_doorways
from cad.furniture import drop_rows, furniture_lines
from cad.gaps import bridge_windows
from cad.glazing import windows_in_walls
from cad.lifts import lift_doors
from cad.loader import Insert, Rec
from cad.tidy import drop_loose
from cad.walls import _drop_beside, _drop_stairs, _drop_steps, pair_faces
from cad.windowsigns import in_outside_wall

T = 0.2


def _line(x0, y0, x1, y1):
    return Rec("WALL", "LINE", None, (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)), segs=[(x0, y0, x1, y1)])


def _floor(x, y, w=8.0, h=10.0, lines=40):
    """An outline with plenty of short lines inside."""
    out = [_line(x, y, x + w, y), _line(x, y + h, x + w, y + h), _line(x, y, x, y + h), _line(x + w, y, x + w, y + h)]
    return out + [_line(x + 1, y + 1 + k * 0.2, x + 2, y + 1 + k * 0.2) for k in range(lines)]


def test_floors_side_by_side_are_cut_apart():
    records = _floor(0, 0) + _floor(8.4, 0) + _floor(16.8, 0)
    parts = _cut_apart(records, list(range(len(records))), 1.0)
    assert sorted(len(p) for p in parts) == [44, 44, 44]


def test_one_building_is_never_cut():
    records = _floor(0, 0) + [_line(4, 0, 4, 10)]
    assert len(_cut_apart(records, list(range(len(records))), 1.0)) == 1


def test_floors_joined_by_a_line_stay_together():
    records = _floor(0, 0) + _floor(8.4, 0) + [_line(7, 5, 9, 5)]
    assert len(_cut_apart(records, list(range(len(records))), 1.0)) == 1


def test_a_plan_standing_clear_shows_the_border_and_its_title_box():
    title = [_line(0, 2, 12, 2), _line(4, 0, 4, 2), _line(8, 0, 8, 2)]
    records = _floor(2, 4) + title
    clear, box = _stands_clear(records, list(range(len(records))), (0, 0, 12, 15), 1.0)
    assert clear and sorted(box) == [44, 45, 46]


def test_a_house_outline_is_not_a_border():
    records = _floor(0, 0) + [_line(4, 0, 4, 10)]
    assert _stands_clear(records, list(range(len(records))), (0, 0, 8, 10), 1.0) == (False, [])


WALLS = [(0, 0, 2, 0, T), (2.9, 0, 5, 0, T), (5.9, 0, 8, 0, T)]                       # two 0.9 m gaps
CAPS = [(x, -0.1, x, 0.1) for x in (2.0, 2.9, 5.0, 5.9)]


def test_plain_gaps_with_closed_ends_are_doors():
    found = find_doorways(WALLS, [], CAPS + [(2, 0.1, 2.9, 0.1)])
    assert len(found) == 2
    _, openings, count = place_doorways(found, WALLS, [])
    assert count == 2 and [o["type"] for o in openings] == ["door", "door"]


def test_glass_or_open_ends_make_no_doorway():
    glass = [(2, 0, 2.9, 0), (5, 0, 5.9, 0)]
    assert find_doorways(WALLS, [], CAPS + glass) == []
    assert find_doorways(WALLS, [], []) == []


def test_a_single_plain_gap_is_not_enough():
    assert find_doorways(WALLS[:2], [], CAPS[:2]) == []


def test_drawings_that_show_any_door_keep_their_open_passages():
    found = find_doorways(WALLS, [], CAPS)
    door = {"type": "door", "x": 20.0, "y": 0.0, "width": 0.9}
    assert place_doorways(found, WALLS, [door]) == (WALLS, [door], 0)


def test_a_window_read_in_a_doorway_gives_way():
    window = {"type": "window", "x": 2.45, "y": 0.0, "width": 0.9}
    _, openings, _ = place_doorways(find_doorways(WALLS, [], CAPS), [(0, 0, 8, 0, T)], [window])
    assert [o["type"] for o in openings] == ["door", "door"]


def test_a_doorway_may_end_at_a_single_line_indoors_but_not_at_the_plot_line():
    house = [(0, 0, 8, 0, T), (8, 0, 8, 8, T), (8, 8, 0, 8, T), (0, 8, 0, 0, T), (0, 4, 3, 4, T), (0, 2, 3, 2, T)]
    caps = [(3, y - 0.1, 3, y + 0.1) for y in (2, 4)] + [(3, y - 0.1, 3.9, y - 0.1) for y in (2, 4)]
    assert len(find_doorways(house, [], caps + [(3.9, 1, 3.9, 6)])) == 2
    plot = [(-2, 8.9, 12, 8.9), (-0.1, 8, -0.1, 8.9), (-0.1, 8, 0.1, 8), (7.9, 8, 8.1, 8), (8.1, 8, 8.1, 8.9)]
    assert find_doorways(house, [], plot) == []


def test_rug_in_front_of_a_wall_makes_no_thick_wall():
    walls = [s for y in (0, 3, 6, 9) for s in ((0, y, 9, y), (0, y + 0.12, 9, y + 0.12))]
    assert {round(p[4], 2) for p in pair_faces(walls + [(2, 0.6, 5, 0.6)])[0]} == {0.12}


def test_thick_walls_used_throughout_are_kept():
    walls = [s for y in (0, 3, 6) for s in ((0, y, 9, y), (0, y + 0.12, 9, y + 0.12))]
    walls += [s for y in (-3, 9) for s in ((0, y, 9, y), (0, y + 0.45, 9, y + 0.45))]
    assert {round(p[4], 2) for p in pair_faces(walls)[0]} == {0.12, 0.45}


def test_only_openings_with_open_air_on_one_side_are_in_an_outside_wall():
    assert in_outside_wall({"x": 4, "y": 0}, ROOM)
    assert not in_outside_wall({"x": 4, "y": 3}, ROOM + [(2, 3, 6, 3, T)])


ROOM = [(0, 0, 8, 0, T), (8, 0, 8, 6, T), (8, 6, 0, 6, T), (0, 6, 0, 0, T)]


def test_folds_of_a_bedspread_are_no_curved_walls():
    fold = Bend([(3, 3), (3.1, 3.4), (3.3, 3.8)], 0.2)
    nook = Bend([(0.1, 3), (0.8, 2.6), (1.0, 1.9), (1.0, 0.1)], T)           # closes a corner, wall to wall
    bay = Bend([(4 + k * 0.3, 2 + 0.1 * (k - 5) ** 2 / 5) for k in range(11)], T)
    assert curves.drop_loose([fold, nook, bay], ROOM) == [nook, bay]


def test_a_title_box_full_of_lines_does_not_hide_the_border():
    title = [_line(0, 2, 12, 2)] + [_line(1 + k * 0.02, 0.5, 1 + k * 0.02, 1.9) for k in range(400)]
    title += [_line(0, 0.5, 12, 0.5), _line(0, 1.9, 12, 1.9)]
    records = _floor(2, 4) + title
    assert _stands_clear(records, list(range(len(records))), (0, 0, 12, 15), 1.0)[0]


def _window(x0, x1, t=T):
    """A window drawn inside the bottom wall of ROOM: the wall's faces run on, glass between two end marks."""
    faces = [(0, -t / 2, 8, -t / 2), (0, t / 2, 8, t / 2)]
    return faces + [(x0, -t / 2, x0, t / 2), (x1, -t / 2, x1, t / 2), (x0, 0, x1, 0)]


def test_a_window_inside_a_wall_with_no_gap_is_found():
    found = windows_in_walls(ROOM, [], _window(2, 3.5))
    assert [(round(o["x"], 2), round(o["width"], 2)) for o in found] == [(2.75, 1.5)]


def test_a_window_a_little_to_one_side_of_the_wall_is_found():
    beside = [(a, b + 0.06, c, d + 0.06) for a, b, c, d in _window(2, 3.5)]
    assert [round(o["width"], 2) for o in windows_in_walls(ROOM, [], beside)] == [1.5]


def test_a_window_already_found_is_not_added_twice():
    known = [{"type": "window", "x": 2.7, "y": 0, "width": 1.4}]
    assert windows_in_walls(ROOM, known, _window(2, 3.5)) == known


def test_a_squarish_box_in_a_thick_shelf_is_no_window():
    shelf = [(0, 0, 8, 0, 0.4)]
    assert windows_in_walls(shelf, [], _window(2, 2.42, 0.4)) == []


def test_a_rail_from_side_wall_to_side_wall_is_no_window():
    rail = [(0, -0.1, 8, -0.1), (0, 0.1, 8, 0.1), (2, 0, 5, 0), (2, -3, 2, 3), (5, -3, 5, 3)]
    assert windows_in_walls(ROOM, [], rail) == []


def test_wide_entrance_steps_are_no_walls():
    steps = [(2, -1 - k * 0.3, 6, -1 - k * 0.3, 0.3) for k in range(5)]
    assert _drop_steps(ROOM + steps) == ROOM


def test_walls_of_rooms_in_a_row_are_no_steps():
    walls = [(0, k * 1.2, 4, k * 1.2, T) for k in range(6)]
    assert _drop_steps(walls) == walls


def test_a_window_with_a_sink_in_front_is_no_flight_of_stairs():
    pieces = [(4, 0, 4.5, 0, 0.23), (2.5, 0.06, 4, 0.06, 0.11), (3, 0.16, 3.6, 0.16, 0.08), (3, 0.5, 3.6, 0.5, 0.08),
              (2, 0.7, 4.5, 0.7, 0.08)]
    assert _drop_stairs(pieces, each=True) == pieces


def test_a_flight_of_stairs_is_dropped():
    treads = [(0, k * 0.27, 1.2, k * 0.27, 0.27) for k in range(6)]
    assert _drop_stairs(treads, each=True) == []


GAP = [(0, 0, 2, 0, T), (3, 0, 5, 0, T)]
FACES = [(0, -0.1, 2, -0.1), (0, 0.1, 2, 0.1), (3, -0.1, 5, -0.1), (3, 0.1, 5, 0.1)]


def test_a_threshold_drawn_twice_is_no_window():
    assert bridge_windows(GAP, FACES + [(2, 0.1, 3, 0.1)] * 2)[1] == []


def test_the_strip_between_a_wall_and_a_sink_is_no_wall():
    wall = (0, 0, 5, 0, 0.23)
    assert _drop_beside([wall, (2, 0.155, 2.6, 0.155, 0.08)]) == [wall]
    apart = [wall, (2, 0.6, 2.6, 0.6, 0.08)]
    assert _drop_beside(apart) == apart


def test_a_gap_filled_by_another_wall_gets_no_window():
    glass = [(2, 0.1, 3, 0.1), (2, 0, 3, 0), (2, -0.1, 3, -0.1)]
    assert bridge_windows(GAP + [(0, 0.05, 5, 0.05, T)], FACES + glass)[1] == []


def test_a_gap_with_glass_is_a_window():
    assert len(bridge_windows(GAP, FACES + [(2, 0.1, 3, 0.1), (2, 0, 3, 0), (2, -0.1, 3, -0.1)])[1]) == 1


def _box(x, y, w, h, kind="LWPOLYLINE"):
    segs = [(x, y, x + w, y), (x + w, y, x + w, y + h), (x + w, y + h, x, y + h), (x, y + h, x, y)]
    return Rec("WALL", kind, None, (x, y, x + w, y + h), segs=segs)


def _furniture(records, *blocks, taken=()):
    return furniture_lines(records, range(len(records)), [Insert("b", "WALL", 0, a, b) for a, b in blocks], set(taken), 1.0)


def test_a_sink_block_on_the_wall_layer_is_furniture():
    sink = [_box(1, 1, 0.5, 0.5), _box(1.06, 1.06, 0.38, 0.38)]
    assert _furniture(sink, (0, 2)) == {0, 1}
    assert _furniture(sink, (0, 2), taken=[0]) == set()           # part of a door or window symbol


def test_a_column_block_with_a_cross_stays():
    column = [_box(1, 1, 0.3, 0.6), _line(1, 1, 1.3, 1.6), _line(1, 1.6, 1.3, 1)]
    assert _furniture(column, (0, 3)) == set()


def test_a_house_in_one_block_stays():
    assert _furniture(_floor(0, 0), (0, 44)) == set()


def test_clothes_in_a_cupboard_are_furniture_with_their_box():
    clothes = [_line(0.1, 0.1 + k * 0.1, 0.5, 0.12 + k * 0.1) for k in range(12)]
    assert _furniture([_box(0, 0, 0.6, 1.5)] + clothes) == set(range(13))
    assert _furniture([_box(0, 0, 0.6, 1.5)]) == set()


def _chair(x, y):
    return [_box(x, y, 0.5, 0.45), _box(x + 0.06, y + 0.06, 0.38, 0.3)]


def test_a_box_with_chairs_tucked_under_it_is_a_table():
    table = [_box(0, 0, 1.5, 0.9), _box(0.1, 0.1, 1.3, 0.7)]
    chairs = _chair(0.2, 0.7) + _chair(0.9, 0.7) + _chair(0.2, -0.25) + _chair(0.9, -0.25)
    assert _furniture(table + chairs, (2, 4), (4, 6), (6, 8), (8, 10)) == set(range(10))
    beside = _chair(0.2, 0.95) + _chair(0.9, 0.95) + _chair(0.2, -0.5) + _chair(0.9, -0.5)       # outside a shaft
    assert _furniture(table + beside, (2, 4), (4, 6), (6, 8), (8, 10)) == set(range(2, 10))


def test_inner_lines_of_wide_steps_are_not_walls():
    steps = [(0, 0.12 * k, 5, 0.12 * k) for k in range(12)]
    wall = [(0, 3, 5, 3), (0, 3.2, 5, 3.2)]
    assert drop_rows(steps + wall) == [steps[0], steps[-1]] + wall
    assert drop_rows(steps[:5] + wall) == steps[:5] + wall                                # one wall with many lines
    treads = [(0, 0.27 * k, 2.5, 0.27 * k) for k in range(12)]
    assert drop_rows(treads) == treads                                                    # left to the stair rule


def test_a_gate_track_is_not_a_wall():
    wall = [(0, 3, 6, 3), (0, 3.2, 6, 3.2)]
    assert drop_rows([(0, 0.01 * k, 6, 0.01 * k) for k in range(10)] + wall) == wall


SHAFT = [(0, 0, 2, 0, 0.1), (2, 0, 2, 2, 0.1), (2, 2, 0, 2, 0.1), (0, 2, 0, 0, 0.1)]
CAR = [(0.15, 0.2, 1.7, 1.8), (0.18, 0.23, 1.67, 1.77)]


def _lift(boxes=CAR, walls=SHAFT, outside=False):
    o = {"type": "window", "x": 0, "y": 1, "width": 0.9}
    lift_doors(boxes, walls, [o], lambda _: outside)
    return o["type"]


def test_glass_before_a_lift_car_is_its_door():
    assert _lift() == "door"
    assert _lift(outside=True) == "window"
    assert _lift(boxes=CAR[:1]) == "window"                       # one outline: a tray, a rug
    assert _lift(walls=SHAFT[3:]) == "window"                     # a table under a window


def test_small_pieces_standing_alone_are_dropped():
    assert drop_loose(ROOM + [(3, 2.5, 4, 2.5, T)], []) == (ROOM, 1)


def test_a_pier_in_line_with_a_wall_stays():
    walls = ROOM + [(3, 3, 3.5, 3, T), (5, 3, 8, 3, T)]
    assert drop_loose(walls, []) == (walls, 0)
