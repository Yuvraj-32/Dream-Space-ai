"""The line reader (linereader.py) and the doors made from it (readerdoors.py)."""
import math
import os

import numpy as np
import pytest

from cad import confidence, linereader
from cad.readerdoors import add_doors


def swing(hx, hy, r, a0, turn=90):
    """A door arc around (hx, hy) from angle a0, anticlockwise."""
    a, b = math.radians(a0), math.radians(a0 + turn)
    return (hx, hy, r, turn, hx + r * math.cos(a), hy + r * math.sin(a), hx + r * math.cos(b), hy + r * math.sin(b))


def line(x0, y0, x1, y1, wall=0.0, door=0.0):
    return x0, y0, x1, y1, wall, door


# ── what the network is shown ───────────────────────────────────────────
def test_features_see_the_other_wall_face():
    f = linereader.features([(0, 0, 4, 0, 0, 0), (0, .2, 4, .2, 0, 0), (10, 10, 11, 10, 0, 0)])
    assert f["NB"][0, 0] == 1 and f["E"][0, 0, 0] == pytest.approx(.2, abs=1e-4)      # 0.2 m away
    assert f["E"][0, 0, 1] == pytest.approx(0, abs=1e-4)                              # parallel
    assert f["X"][0, 6:13].max() == pytest.approx(1, abs=1e-3)                        # along its whole length
    assert (f["NB"][2] == 2).all() and (f["E"][2, :, 0] == 3).all()                   # alone


def test_features_do_not_depend_on_where_the_drawing_is():
    rng = np.random.default_rng(0)
    a = np.column_stack([rng.random((60, 4)) * 6, np.zeros((60, 2))])
    far = a + np.array([5e5, -3e5, 5e5, -3e5, 0, 0])
    f, g = linereader.features(a), linereader.features(far)
    assert (f["NB"] == g["NB"]).all() and np.allclose(f["X"], g["X"], atol=2e-3)


def test_neighbours_match_a_plain_search():
    rng = np.random.default_rng(1)
    p = rng.random((150, 2)) * 8
    a = np.column_stack([p, p + rng.normal(0, .8, (150, 2)), np.zeros((150, 2))])

    def dist(s, t):
        k = np.linspace(0, 1, 400)[:, None]
        P, Q = s[:2] + k * (s[2:4] - s[:2]), t[:2] + k * (t[2:4] - t[:2])
        return min(np.hypot(*(P[:, None] - e).T).min() for e in (t[:2], t[2:4])), min(np.hypot(*(Q - e).T).min() for e in (s[:2], s[2:4]))
    f = linereader.features(a)
    for i in range(0, 150, 15):
        ds = sorted((min(dist(a[i], a[j])), j) for j in range(150) if j != i)
        if ds[0][0] < .7:
            assert f["E"][i, 0, 0] == pytest.approx(ds[0][0], abs=.01)


@pytest.mark.skipif(not linereader.available(), reason="not trained yet")
def test_reads_a_plain_door_in_a_wall():
    rows, layers = [], []
    for x0, x1 in ((0, 3), (3.9, 8)):
        for y in (0, .2):
            rows.append((x0, y, x1, y, 0, 0))
        for x in (x0, x1):
            rows.append((x, 0, x, .2, 0, 0))
    layers = [0] * len(rows)
    a = swing(3, .2, .9, 0)
    rows += [(*a[4:8], .9, .25), (3, .2, 3, 1.1, 0, 0), (3.04, .2, 3.04, 1.1, 0, 0), (3, 1.1, 3.04, 1.1, 0, 0)]
    layers += [1] * 4
    p = linereader.read(rows, layers, [["wall", "door"][k] for k in layers])
    assert p.shape == (len(rows), 4)
    for weights in linereader._weights():                        # each set by itself; together the windows are the second's
        one = linereader.read(rows, layers, [["wall", "door"][k] for k in layers], weights)
        assert np.allclose(one.sum(1), 1, atol=1e-4)
    assert p[8].argmax() == 3 and (p[[0, 1, 4, 5]].argmax(1) == 1).all()


def test_a_handful_of_lines_is_not_read():
    assert linereader.read([(0, 0, 1, 0, 0, 0)], [0], [None]).argmax() == 0


# ── the doors made from it ──────────────────────────────────────────────
def test_cubicle_door_without_a_wall():
    lines = [line(0, 0, 0, 1.5, wall=.9), line(0, 1.5, .3, 1.5, wall=.9), line(.9, 1.5, 1.2, 1.5, wall=.9),
             line(.3, 1.5, .3, .9, door=.95)]
    walls, doors, n = add_doors([], [], lines, [(swing(.3, 1.5, .6, -90), .95)])
    assert n == 1 and len(walls) == 1
    assert (doors[0]["x"], doors[0]["y"], doors[0]["width"]) == pytest.approx((.6, 1.5, .6), abs=.01)
    assert doors[0]["leaf_end"] == pytest.approx((.3, .9), abs=.01)


def test_nothing_is_added_where_the_rules_found_a_door():
    there = [{"type": "door", "x": .6, "y": 1.5, "width": .6}]
    walls, doors, n = add_doors([], there, [line(.3, 1.5, .3, .9, door=.95)], [(swing(.3, 1.5, .6, -90), .95)])
    assert n == 0 and doors == there and walls == []


def test_an_arc_the_reader_doubts_is_left_alone():
    assert add_doors([], [], [], [(swing(0, 0, .8, 0), .3)])[2] == 0


def test_two_leaves_make_one_door():
    arcs = [(swing(0, 0, .8, 0), .9), (swing(1.6, 0, .8, 90), .9)]
    lines = [line(0, 0, 0, .8, door=.9), line(1.6, 0, 1.6, .8, door=.9)]
    _, doors, n = add_doors([], [], lines, arcs)
    assert n == 1 and doors[0]["leaves"] == 2 and doors[0]["width"] == pytest.approx(1.6, abs=.01)


def test_folding_door_needs_wall_at_both_ends():
    fold = [line(1, 0, 1.4, .2, door=.9), line(1.4, .2, 1.8, 0, door=.9)]
    sides = [line(0, 0, 1, 0, wall=.9), line(1.8, 0, 3, 0, wall=.9)]
    assert add_doors([], [], fold + sides, [])[2] == 1
    assert add_doors([], [], fold + sides[:1], [])[2] == 0


def test_reader_doors_always_ask_for_a_look():
    s = confidence.reader_score(.99)
    assert s["confidence_level"] == "medium" and s["confidence"] < confidence.HIGH and s["reasons"]


def test_planting_texture_is_not_read():
    rng = np.random.default_rng(2)
    p = rng.random((900, 2)) * 1.5
    rows = np.vstack([np.column_stack([p, p + .02, np.zeros((900, 2))]), [[0, 0, 1.5, 0, 0, 0]]])
    assert linereader.specks(rows)[:900].all() and not linereader.specks(rows)[900]
    assert (linereader.specks(rows + [1.1, .7, 1.1, .7, 0, 0]) == linereader.specks(rows)).all()
    f = linereader.features(rows)
    assert (f["E"][0, :, 0] == 3).all() and f["E"][900, 0, 0] < .8            # but others still see it


def test_a_fold_in_a_bedspread_is_not_a_door():
    assert add_doors([], [], [line(.3, .8, .9, 1.0, door=.9)], [(swing(0, 0, .5, 20, 50), .96)])[2] == 0


def test_a_tiny_leaf_counts_only_as_half_of_a_door():
    left, right = (swing(0, 0, .3, 0), .9), (swing(.6, 0, .3, 90), .9)
    leaves = [line(0, 0, 0, .3, door=.9), line(.6, 0, .6, .3, door=.9)]
    assert add_doors([], [], leaves, [left])[2] == 0
    assert add_doors([], [], leaves, [left, right])[2] == 1


# ── in the app ──────────────────────────────────────────────────────────
@pytest.fixture
def toilets(tmp_path):
    """A walled room with three cubicles whose thin panels and small doors (0.45 m) are on a fittings layer."""
    ezdxf = pytest.importorskip("ezdxf")
    doc = ezdxf.new(units=6)
    m = doc.modelspace()
    for x0, y0, x1, y1 in ((0, 0, 6, 4), (-.2, -.2, 6.2, 4.2)):
        m.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs={"layer": "WALL"})
    t = {"layer": "FITTINGS"}
    for k in range(3):
        x = 1.2 * k
        for px in (x + 1.16, x + 1.2):
            m.add_line((px, 4), (px, 2.5), t)
        for y in (2.5, 2.54):
            m.add_line((x, y), (x + .3, y), t)
            m.add_line((x + .75, y), (x + 1.16, y), t)
        m.add_line((x + .3, 2.5), (x + .3, 2.05), t)
        m.add_line((x + .33, 2.5), (x + .33, 2.05), t)
        m.add_arc((x + .3, 2.5), .45, 270, 360, dxfattribs=t)
    path = tmp_path / "toilets.dxf"
    doc.saveas(path)
    return str(path)


def doors(path, tmp_path, layer_roles=None):
    from cad.detect import detect_file
    from cad.pipeline import inspect_file
    cache = str(tmp_path / "cache")
    r = detect_file(path, cache, inspect_file(path, cache)["clusters"][0]["id"], layer_roles)
    return r["stats"]["doors_from_line_reader"], [o for o in r["openings"] if o["type"] == "door"], r


@pytest.mark.skipif(not linereader.available(), reason="not trained yet")
def test_on_by_default_and_can_be_turned_off(toilets, tmp_path, monkeypatch):
    monkeypatch.delenv("DREAMSPACE_CAD_READER", raising=False)
    n, on, r = doors(toilets, tmp_path)
    monkeypatch.setenv("DREAMSPACE_CAD_READER", "0")
    none, off, _ = doors(toilets, tmp_path)
    assert none == 0 and n > 0 and len(on) == len(off) + n
    assert sum(o["confidence_level"] == "medium" for o in on) >= n


def test_the_plan_still_opens_when_the_reader_fails(toilets, tmp_path, monkeypatch):
    def broken(*a, **k):
        raise ValueError("damaged weights")
    monkeypatch.delenv("DREAMSPACE_CAD_READER", raising=False)
    monkeypatch.setattr(linereader, "available", lambda: True)
    monkeypatch.setattr(linereader, "read", broken)
    n, _, r = doors(toilets, tmp_path)
    assert n == 0 and r["walls"]


def test_layers_the_user_ignores_are_not_read(toilets, tmp_path, monkeypatch):
    monkeypatch.delenv("DREAMSPACE_CAD_READER", raising=False)
    assert doors(toilets, tmp_path, {"FITTINGS": "ignore"})[0] == 0
    n, _, r = doors(toilets, tmp_path, {"WALL": "ignore"})
    assert n == 0 and r["walls"] == []


@pytest.mark.skipif(not (linereader.available() and os.path.isfile(linereader.WINDOW_WEIGHTS)), reason="not trained yet")
def test_windows_are_read_with_their_own_weights():
    rows = [(0, 0, 4, 0, 0, 0), (0, .2, 4, .2, 0, 0), (1, .07, 2.5, .07, 0, 0), (1, .13, 2.5, .13, 0, 0), (1, 0, 1, .2, 0, 0)]
    layers, roles = [0] * 5, [None] * 5
    main, for_windows = linereader._weights()
    both, a, b = (linereader.read(rows, layers, roles, w) for w in (None, main, for_windows))
    assert (both[:, [0, 1, 3]] == a[:, [0, 1, 3]]).all() and (both[:, 2] == b[:, 2]).all()
    assert (a[:, 2] != b[:, 2]).any()


def test_one_set_of_weights_is_enough(monkeypatch, tmp_path):
    monkeypatch.setattr(linereader, "WINDOW_WEIGHTS", str(tmp_path / "missing.npz"))
    monkeypatch.setattr(linereader, "_net", {"a": 1})
    monkeypatch.setattr(linereader, "_window_net", None)
    main, for_windows = linereader._weights()
    assert main is for_windows
