"""Windows made from the lines the line reader calls window (readerwindows.py)."""
import pytest

from cad import confidence
from cad.readerwindows import add_windows

WALL = (0.0, 0.0, 6.0, 0.0, 0.2)


def pane(x0, x1, ys=(-.1, 0, .1), p=.95):
    return [(x0, y, x1, y, p) for y in ys]


def test_window_drawn_in_a_wall_without_a_gap():
    walls, found, n = add_windows([WALL], [], pane(2, 3.5))
    assert n == 1 and len(walls) == 1 and walls[0][:4] == pytest.approx(WALL[:4])
    w = found[0]
    assert (w["type"], w["x"], w["y"], w["width"]) == ("window", pytest.approx(2.75), pytest.approx(0), pytest.approx(1.5))
    assert confidence.reader_score(w["reader"], "window")["confidence_level"] == "medium"        # always asks for a look


def test_a_gap_between_two_walls_is_joined():
    walls, found, n = add_windows([(0, 0, 2, 0, .2), (3.5, 0, 6, 0, .2)], [], pane(2, 3.5))
    assert n == 1 and len(walls) == 1


def test_panes_side_by_side_are_one_window():
    _, found, n = add_windows([WALL], [], pane(1, 2) + pane(2.05, 3))
    assert n == 1 and found[0]["width"] == pytest.approx(2)


def test_the_sill_does_not_make_it_wider():
    _, found, _ = add_windows([WALL], [], pane(2, 3.5) + [(1.94, -.16, 3.56, -.16, .9)])
    assert found[0]["width"] == pytest.approx(1.5, abs=.01)


def test_an_opening_already_found_is_left_alone():
    door = {"type": "door", "x": 2.8, "y": 0.0, "width": .9}
    walls, found, n = add_windows([WALL], [door], pane(2, 3.5))
    assert n == 0 and found == [door] and walls == [WALL]


@pytest.mark.parametrize("lines", [
    pane(2, 3.5, ys=(0,)),                                   # one line only
    pane(2, 3.5, p=.4),                                      # the reader isn't sure
    pane(2, 2.3),                                            # too small
    [(x, y + 2, X, Y + 2, p) for x, y, X, Y, p in pane(2, 3.5)],           # not in a wall
    [(2.75 + y, -.7, 2.75 + y, .7, .95) for y in (-.1, 0, .1)],            # across the wall
])
def test_not_a_window(lines):
    assert add_windows([WALL], [], lines)[1:] == ([], 0)


def test_an_upright_wall():
    _, found, n = add_windows([(0, 0, 0, 6, .2)], [], [(y, x0, y, x1, p) for x0, y, x1, _, p in pane(2, 3.5)])
    assert n == 1 and (found[0]["x"], found[0]["y"]) == (pytest.approx(0), pytest.approx(2.75))


# ── in the app ──────────────────────────────────────────────────────────
@pytest.fixture
def drawn(tmp_path):
    ezdxf = pytest.importorskip("ezdxf")
    doc = ezdxf.new(units=6)
    m = doc.modelspace()
    for x0, y0, x1, y1 in ((0, 0, 6, 4), (-.2, -.2, 6.2, 4.2)):
        m.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs={"layer": "WALL"})
    path = tmp_path / "room.dxf"
    doc.saveas(path)
    return str(path)


def test_the_app_adds_them_and_counts_them(drawn, tmp_path, monkeypatch):
    """The reader is played by a stand-in: this is about what detect.py does with its answer."""
    import numpy as np

    from cad import detect, linereader
    from cad.pipeline import inspect_file
    if not linereader.available():
        pytest.skip("not trained yet")
    monkeypatch.setattr(linereader, "read", lambda rows, ids, roles: np.tile(np.array([0, 1, 0, 0], np.float32), (len(rows), 1)))
    seen = detect.add_windows
    monkeypatch.setattr(detect, "add_windows", lambda w, o, lines: seen(w, o, pane(2, 3.5, ys=(.2 - .2, .1, .2))))
    cache = str(tmp_path / "cache")
    r = detect.detect_file(drawn, cache, inspect_file(drawn, cache)["clusters"][0]["id"])
    assert r["stats"]["windows_from_line_reader"] == 1 and r["stats"]["doors_from_line_reader"] == 0
    w = [o for o in r["openings"] if o["type"] == "window"]
    assert len(w) == 1 and w[0]["confidence_level"] == "medium"
