"""How thick a wall is drawn (thickness.py)."""
import ezdxf
import pytest

from cad.detect import detect_file
from cad.pipeline import inspect_file
from cad.thickness import redraw, solid_thickness


def wall(t, length=5.0):
    return (0, 0, length, 0, t)


def test_one_thick_stretch_does_not_thicken_the_whole_wall():
    pieces = [(0, 0, 2, 0, 0.15), (3, 0, 4.2, 0, 0.15), (4.2, 0, 5, 0, 0.20)]
    assert solid_thickness(wall(0.20), pieces) == 0.15


def test_most_of_the_solid_length_decides():
    assert solid_thickness(wall(0.23), [(0, 0, 1, 0, 0.11), (1, 0, 5, 0, 0.23)]) == 0.23
    assert solid_thickness(wall(0.23), [(5, 0, 1, 0, 0.11), (0, 0, 1, 0, 0.23)]) == 0.11


def test_sashes_between_two_solid_ends_are_not_the_wall():
    # A sliding window: 3.5 m of thin sashes and tracks in a 15 cm wall.
    pieces = [(0, 0, 0.6, 0, 0.15), (0.65, -0.04, 4.2, -0.04, 0.065), (4.25, 0, 5, 0, 0.15)]
    assert solid_thickness(wall(0.15), pieces) == 0.15


def test_the_ends_of_crossing_walls_do_not_count_as_solid_ends():
    pieces = [(0, 0, 0.12, 0, 0.23), (0.12, 0, 4.88, 0, 0.11), (4.88, 0, 5, 0, 0.23)]
    assert solid_thickness(wall(0.23), pieces) == 0.11


def test_a_window_is_left_out():
    pieces = [(0, 0, 3, 0, 0.08), (3, 0, 5, 0, 0.23)]
    assert solid_thickness(wall(0.23), pieces, [(1.5, 0, 3.0)]) == 0.23


def test_the_inner_lines_of_a_compound_wall_are_not_its_thickness():
    # Four lines drawn along a 23 cm wall: only the inner two were paired, with a short end piece.
    assert solid_thickness(wall(0.23), [(0, 0, 0.23, 0, 0.23), (0.23, 0, 5, 0, 0.08)]) == 0.23
    assert solid_thickness(wall(0.08), [(0, 0, 5, 0, 0.08)]) == 0.08                     # really drawn thin


def test_a_finish_line_inside_the_wall_does_not_thin_it():
    pieces = [(0, 0, 5, 0, 0.23), (0, 0, 2.4, 0, 0.20), (2.6, 0, 5, 0, 0.20)]
    assert solid_thickness(wall(0.23), pieces) == 0.23


def test_other_walls_do_not_count_and_nothing_drawn_changes_nothing():
    beside, across = (0, 1, 5, 1, 0.10), (2, -2, 2, 2, 0.10)
    assert solid_thickness(wall(0.23), [beside, across]) == 0.23
    assert solid_thickness(wall(0.23), []) == 0.23
    assert redraw([wall(0.2), (*wall(0.1), "more")], [], []) == [wall(0.2), (*wall(0.1), "more")]


def test_in_a_drawing(tmp_path):
    """The left wall is drawn 15 cm thick, but 20 cm for its last 0.9 m."""
    doc = ezdxf.new("R2010", units=6)
    msp = doc.modelspace()
    for p in [(0, 0, 8, 0), (0, 6, 8, 6), (0, 0, 0, 6), (8, 0, 8, 6), (0.15, 0.15, 7.85, 0.15), (0.15, 5.85, 7.85, 5.85),
              (7.85, 0.15, 7.85, 5.85), (0.15, 0.15, 0.15, 5), (0.15, 5, 0.2, 5), (0.2, 5, 0.2, 5.85),
              (4, 0.15, 4, 5.85), (4.2, 0.15, 4.2, 5.85)]:
        msp.add_line(p[:2], p[2:], dxfattribs={"layer": "A-WALL"})
    path = str(tmp_path / "house.dxf")
    doc.saveas(path)
    c = inspect_file(path, str(tmp_path / "cache"))["clusters"][0]
    det = detect_file(path, str(tmp_path / "cache"), cluster_id=c["id"], units_name="m")
    assert len(det["rooms"]) == 2
    assert sorted(w["thickness_m"] for w in det["walls"]) == pytest.approx([0.15] * 4 + [0.20])
    assert "pieces" not in det["stats"]["wall_pairing"]
