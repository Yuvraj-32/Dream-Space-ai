"""Curved walls, windows and doors (curves.py), however the drawing makes its curves."""
import math

import ezdxf
import pytest

from cad.curves import arc_points
from cad.detect import MARGIN_M, detect_file
from cad.pipeline import inspect_file
from cad.tidy import tidy_walls

T = 0.23
R = 4.0                                  # outer radius of the round end
MID = R - T / 2


def _on(cx, cy, r, deg):
    return cx + r * math.cos(math.radians(deg)), cy + r * math.sin(math.radians(deg))


def _curve(msp, kind, r, a, b, layer="A-WALL", cx=10.0, cy=4.0):
    at = {"layer": layer}
    p, q = _on(cx, cy, r, a), _on(cx, cy, r, b)
    row = lambda step: [_on(cx, cy, r, a + (b - a) * k / step) for k in range(step + 1)]      # noqa: E731
    if kind == "arc":
        msp.add_arc((cx, cy), r, a, b, dxfattribs=at)
    elif kind == "bulge":
        msp.add_lwpolyline([(*p, 0, 0, math.tan(math.radians(b - a) / 4)), (*q, 0, 0, 0)], dxfattribs=at)
    elif kind == "old polyline":
        msp.add_polyline2d([(*p, 0, 0, math.tan(math.radians(b - a) / 4)), (*q, 0, 0, 0)], format="xyseb", dxfattribs=at)
    elif kind == "ellipse":
        msp.add_ellipse((cx, cy), (r, 0), 0.999, math.radians(a), math.radians(b), dxfattribs=at)
    elif kind == "spline":
        msp.add_spline([(*xy, 0) for xy in row(12)], dxfattribs=at)
    elif kind == "many sides":
        msp.add_lwpolyline(row(18), dxfattribs=at)


def _house(tmp_path, kind="arc", spans=((-90, 90),), extra=None, faces=2):
    """10 x 8 m house with a partition; its right end is a half circle of radius 4 m."""
    doc = ezdxf.new("R2010", units=6)
    msp = doc.modelspace()
    line = lambda *p: msp.add_line(p[:2], p[2:], dxfattribs={"layer": "A-WALL"})               # noqa: E731
    line(0, 0, 10, 0), line(0, 8, 10, 8), line(0, 0, 0, 8)
    line(T, T, 10, T), line(T, 8 - T, 10, 8 - T), line(T, T, T, 8 - T)
    line(5, T, 5, 8 - T), line(5.12, T, 5.12, 8 - T)
    for a, b in spans:
        for r in (R, R - T)[:faces]:
            _curve(msp, kind, r, a, b)
    if extra:
        extra(msp)
    path = str(tmp_path / "house.dxf")
    doc.saveas(path)
    c = inspect_file(path, str(tmp_path / "cache"))["clusters"][0]
    det = detect_file(path, str(tmp_path / "cache"), cluster_id=c["id"], units_name="m")
    ppm = det["image_size"]["width"] / (c["bbox"][2] - c["bbox"][0] + 2 * MARGIN_M)
    det["at"] = lambda x, y: (x / ppm - MARGIN_M + c["bbox"][0], c["bbox"][3] + MARGIN_M - y / ppm)
    return det


def _seg(det, w):
    return (*det["at"](w["x1"], w["y1"]), *det["at"](w["x2"], w["y2"]))


def _dist(p, s):
    dx, dy = s[2] - s[0], s[3] - s[1]
    u = max(0.0, min(1.0, ((p[0] - s[0]) * dx + (p[1] - s[1]) * dy) / (dx * dx + dy * dy)))
    return math.hypot(p[0] - s[0] - u * dx, p[1] - s[1] - u * dy)


def _covered(det, a=-88, b=88):
    segs = [_seg(det, w) for w in det["walls"]]
    pts = [_on(10, 4, MID, d) for d in range(a, b + 1, 4)]
    return sum(min(_dist(p, s) for s in segs) < 0.06 for p in pts) / len(pts)


@pytest.mark.parametrize("kind", ["arc", "bulge", "old polyline", "ellipse", "spline", "many sides"])
def test_curved_wall_is_whole_and_closes_its_room(tmp_path, kind):
    det = _house(tmp_path, kind)
    assert _covered(det) == 1.0
    assert len(det["rooms"]) == 2
    curved = [w for w in det["walls"] if "curve" in w]
    assert 12 <= len(curved) <= 18 and len({w["curve"] for w in curved}) == 1      # once, not twice
    assert len(det["walls"]) - len(curved) == 4
    assert all(abs(w["thickness_m"] - T) < 0.02 for w in curved)


def test_curve_drawn_as_one_line_between_two_walls(tmp_path):
    det = _house(tmp_path, faces=1)
    assert _covered(det) == 1.0 and len(det["rooms"]) == 2


def test_oval_wall(tmp_path):
    """Not a circle: the two faces bend by different amounts."""
    def oval(msp):
        for a, b in ((3.0, 4.0), (3.0 - T, 4.0 - T)):
            msp.add_ellipse((10, 4), (0, b), a / b, math.pi, 2 * math.pi, dxfattribs={"layer": "A-WALL"})
    det = _house(tmp_path, spans=(), extra=oval)
    tip = max(max(_seg(det, w)[0], _seg(det, w)[2]) for w in det["walls"])
    assert tip == pytest.approx(13.0 - T / 2, abs=0.05) and len(det["rooms"]) == 2


@pytest.mark.parametrize("kind", ["arc", "bulge", "spline"])
def test_curved_glass_between_two_pieces_is_a_window(tmp_path, kind):
    glass = lambda msp: [_curve(msp, kind, r, -15, 15, "0") for r in (R, R - T / 2, R - T)]    # noqa: E731
    det = _house(tmp_path, spans=((-90, -15), (15, 90)), extra=glass)
    (win,) = det["openings"]
    assert win["type"] == "window" and win["confidence_level"] == "high"
    assert math.dist(det["at"](win["x"], win["y"]), (10 + MID, 4)) < 0.2
    assert win["width_m"] == pytest.approx(2 * MID * math.sin(math.radians(15)), abs=0.05)
    assert len(det["rooms"]) == 2


def test_short_pieces_between_windows_are_kept(tmp_path):
    """The bay of the Simple Country house: 0.5 m of wall between two windows was dropped as a stub."""
    spans = ((-90, -30), (-4, 4), (30, 90))
    glass = lambda msp: [_curve(msp, "arc", r, a, b, "0") for a, b in ((-30, -4), (4, 30))    # noqa: E731
                         for r in (R, R - T / 2, R - T)]
    det = _house(tmp_path, spans=spans, extra=glass)
    assert [o["type"] for o in det["openings"]] == ["window", "window"]
    assert _covered(det, -4, 4) == 1.0 and len(det["rooms"]) == 2


def test_gap_without_glass_stays_open(tmp_path):
    det = _house(tmp_path, spans=((-90, -15), (15, 90)))
    assert det["openings"] == [] and _covered(det, -10, 10) == 0.0


def test_door_in_a_curved_wall(tmp_path):
    def door(msp):                       # hinged at the lower side of the gap, opening inwards
        h, o = _on(10, 4, MID, -7), _on(10, 4, MID, 7)
        a = math.degrees(math.atan2(o[1] - h[1], o[0] - h[0]))
        msp.add_arc(h, math.dist(h, o), a, a + 90, dxfattribs={"layer": "DOOR"})
    det = _house(tmp_path, spans=((-90, -7), (7, 90)), extra=door)
    (d,) = det["openings"]
    assert d["type"] == "door" and d["width_m"] == pytest.approx(2 * MID * math.sin(math.radians(7)), abs=0.05)
    assert math.dist(det["at"](*d["hinge"]), _on(10, 4, MID, -7)) < 0.1 and len(det["rooms"]) == 2


@pytest.mark.parametrize("leaves", [1, 2])
def test_door_drawn_on_a_curve_that_runs_on_underneath(tmp_path, leaves):
    def door(msp):
        w = 0.9 / MID * 180 / math.pi / 2
        for side in (-1, 1)[:leaves]:
            hinge, a = _on(10, 4, MID, side * w * leaves), 90 if side < 0 else 180
            msp.add_arc(hinge, 0.9, a, a + 90, dxfattribs={"layer": "DOOR"})
    det = _house(tmp_path, extra=door)
    (d,) = det["openings"]
    assert d["type"] == "door" and d["leaves"] == leaves and d["width_m"] == pytest.approx(0.9 * leaves, abs=0.12)
    assert math.dist(det["at"](d["x"], d["y"]), (10 + MID, 4)) < 0.2
    assert _covered(det, 16, 88) == 1.0 and len(det["rooms"]) == 2


def test_window_drawn_on_a_curve_that_runs_on_underneath(tmp_path):
    glass = lambda msp: [_curve(msp, "arc", R - d, -10, 10, "WINDOW") for d in (0.08, 0.15)]    # noqa: E731
    det = _house(tmp_path, extra=glass)
    (win,) = det["openings"]
    assert win["type"] == "window" and math.dist(det["at"](win["x"], win["y"]), (10 + MID, 4)) < 0.1
    assert _covered(det, 12, 88) == 1.0 and len(det["rooms"]) == 2


def test_door_of_a_partition_that_meets_the_curve_stays_in_the_partition(tmp_path):
    """Its open leaf lies near the curve, but the doorway is in the straight wall."""
    def partition(msp):
        end = 10 + math.sqrt((R - T) ** 2)
        for y in (3.94, 4.06):
            msp.add_line((5.12, y), (end - 1.0, y), dxfattribs={"layer": "A-WALL"})
        msp.add_arc((end - 0.1, 4.0), 0.9, 90, 180, dxfattribs={"layer": "DOOR"})
        msp.add_line((end - 0.1, 4.0), (end - 0.1, 4.9), dxfattribs={"layer": "DOOR"})
    det = _house(tmp_path, extra=partition)
    doors = [o for o in det["openings"] if o["type"] == "door"]
    assert len(doors) == 1 and det["at"](doors[0]["x"], doors[0]["y"])[1] == pytest.approx(4.0, abs=0.1)
    assert _covered(det) == 1.0


def test_partition_reaches_the_curve(tmp_path):
    def partition(msp):                  # stops at the inner face, like every partition
        for y in (3.94, 4.06):
            msp.add_line((5.12, y), (10 + math.sqrt((R - T) ** 2 - (y - 4) ** 2), y), dxfattribs={"layer": "A-WALL"})
    det = _house(tmp_path, extra=partition)
    assert len(det["rooms"]) == 3


def test_extra_lines_along_a_curve_add_nothing(tmp_path):
    """The concrete hatch's outline on the faces, and a cladding line outside, on other layers."""
    def lines(msp):
        for r in (R, R - T):
            _curve(msp, "arc", r, -90, 90, "PATTERN")
        _curve(msp, "arc", R + 0.05, -90, 90, "A-WALL")
    det = _house(tmp_path, extra=lines)
    assert det["openings"] == [] and _covered(det) == 1.0
    assert len({w["curve"] for w in det["walls"] if "curve" in w}) == 1 and len(det["rooms"]) == 2


def test_round_furniture_and_swings_are_not_walls(tmp_path):
    def things(msp):
        for r in (0.6, 0.5):             # a round table and a tub drawn on the wall layer
            msp.add_circle((7.5, 2.5), r, dxfattribs={"layer": "A-WALL"})
        msp.add_arc((5.12, 5.0), 0.9, 0, 90, dxfattribs={"layer": "A-WALL"})      # a door swing
        for r in (1.5, 1.4):             # a round sofa on a furniture layer
            msp.add_arc((8.5, 4.5), r, 20, 160, dxfattribs={"layer": "FURNITURE"})
    det = _house(tmp_path, extra=things)
    assert len({w["curve"] for w in det["walls"] if "curve" in w}) == 1


def test_arc_points_follow_a_mirrored_arc():
    up = arc_points((0, 0, 1, 90, 1, 0, 0, 1))
    down = arc_points((0, 0, 1, 90, 1, 0, 0, -1))         # clockwise in the drawing
    assert up[len(up) // 2] == pytest.approx((math.sqrt(0.5), math.sqrt(0.5)), abs=0.03)
    assert down[len(down) // 2] == pytest.approx((math.sqrt(0.5), -math.sqrt(0.5)), abs=0.03)


def test_tidy_leaves_curved_pieces_alone():
    curve = [(4.0, 0.0, 4.3, 0.1, 0.2), (4.3, 0.1, 4.5, 0.3, 0.2)]
    walls, stats = tidy_walls([(0, 0, 4, 0, 0.2)], [], curve)
    assert walls == [(0, 0, 4, 0, 0.2)] and stats["stubs_dropped"] == 0
