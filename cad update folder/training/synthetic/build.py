"""Draws the plans as DXF files, each with an answer file.

    python build.py                      the twelve plans as designed
    python build.py --variants 25        25 of each: rooms resized, other offices' drawing habits
    python build.py --total 1000 --out plans_1000    add new variants until the folder holds 1000; plans already there are not touched
    python build.py --out some/folder

For every plan:  <name>.dxf          the drawing
                 <name>.json         the answers, in the benchmark's label format (metres from the plan's corner), plus
                                     "lines": what each drawn thing is, by its handle in the DXF (not listed = other)
                 <name>.png          a picture of the DXF as read back from disk; <name>_answers.png has the answers on top
"""
import argparse
import itertools
import json
import math
import os
import random
import re
from concurrent.futures import ProcessPoolExecutor

import ezdxf
import windows
from ezdxf import units as dxf_units
from ezdxf.enums import TextEntityAlignment
from shapely.geometry import box
from shapely.ops import unary_union

from house import House, furnish, stairs, vary
from picture import picture
from plans import PLANS
from styles import STYLES

HERE = os.path.dirname(os.path.abspath(__file__))
PER_M = {"mm": 1000.0, "in": 1 / 0.0254, "m": 1.0}
CODES = {"mm": dxf_units.MM, "in": dxf_units.IN, "m": dxf_units.M}
COLOURS = {"wall": 7, "wall_thin": 7, "door": 30, "window": 4, "furn": 8, "text": 3, "dim": 1, "hatch": 253, "rail": 6, "stair": 9, "column": 2,
           "sanitary": 5, "site": 12}


def feet(m):
    q = round(m / 0.0254)
    return f"{q // 12}'-{q % 12}\""


class Pen:
    """Draws in metres; mirrors, turns, scales and moves everything into the drawing's own coordinates."""

    def __init__(self, style, rnd):
        self.s, self.rnd = style, rnd
        self.k = PER_M[style["unit"]]
        self.move = (round(rnd.uniform(-3, 90)) * self.k, round(rnd.uniform(-3, 60)) * self.k)
        self.doc = ezdxf.new(style["version"], setup=True)
        claim = {True: style["unit"], None: None, "wrong": "in" if style["unit"] == "mm" else "mm"}[style["header"]]
        self.doc.header["$INSUNITS"] = CODES[claim] if claim else 0
        self.msp = self.space = self.doc.modelspace()
        for kind, name in style["layers"].items():
            if name not in self.doc.layers:
                self.doc.layers.add(name, color=COLOURS[kind])
        self.lines = {}
        self.blocks = 0

    def p(self, x, y):
        if self.s["mirror"]:
            x = -x
        for _ in range(self.s["turn"]):
            x, y = -y, x
        return (x * self.k + self.move[0], y * self.k + self.move[1])

    def layer(self, kind):
        names = self.s["layers"]
        back = {"wall_thin": "wall", "hatch": "wall", "sanitary": "furn", "stair": "furn", "column": "wall", "rail": "wall", "site": "text"}
        return names.get(kind) or names.get(back.get(kind)) or "0"

    def _done(self, e, what):
        if what and self.space is self.msp:
            self.lines[e.dxf.handle] = what
        return e

    def line(self, a, b, kind, what=None):
        return self._done(self.space.add_line(self.p(*a), self.p(*b), dxfattribs={"layer": self.layer(kind)}), what)

    def poly(self, pts, kind, what=None, close=True):
        return self._done(self.space.add_lwpolyline([self.p(*q) for q in pts], close=close, dxfattribs={"layer": self.layer(kind)}), what)

    def circle(self, c, r, kind, what=None):
        return self._done(self.space.add_circle(self.p(*c), r * self.k, dxfattribs={"layer": self.layer(kind)}), what)

    def arc(self, c, a, b, kind, what=None):
        """The shorter arc around c from a to b."""
        (cx, cy), pa, pb = self.p(*c), self.p(*a), self.p(*b)
        u, v = (math.degrees(math.atan2(q[1] - cy, q[0] - cx)) for q in (pa, pb))
        if (v - u) % 360 > 180:
            u, v = v, u
        return self._done(self.space.add_arc((cx, cy), math.hypot(pa[0] - cx, pa[1] - cy), u, v, dxfattribs={"layer": self.layer(kind)}), what)

    def text(self, s, at, h, kind="text"):
        e = self.space.add_text(s, height=h * self.k, dxfattribs={"layer": self.layer(kind), "style": "OpenSans"})
        e.set_placement(self.p(*at), align=TextEntityAlignment.MIDDLE_CENTER)
        return e

    def block(self, name, at, draw, kind, what=None):
        """What `draw` draws, as a block inserted at `at`. Lines on layer 0 inside it take the block's layer."""
        self.blocks += 1
        blk = self.doc.blocks.new(f"{name}_{self.blocks}", base_point=self.p(*at))
        self.space, layers = blk, self.s["layers"]
        self.s = {**self.s, "layers": {}}
        draw()
        self.s = {**self.s, "layers": layers}
        self.space = self.msp
        return self._done(self.msp.add_blockref(blk.name, self.p(*at), dxfattribs={"layer": self.layer(kind)}), what)


# ── the parts of a plan ──
def draw_walls(pen, h):
    s = pen.s
    shapes = list(getattr(h.drawn, "geoms", [h.drawn]))
    if s["hatch"]:
        for g in shapes:
            e = pen.msp.add_hatch(color=253 if s["hatch"] == "SOLID" else 8, dxfattribs={"layer": pen.layer("hatch")})
            if s["hatch"] != "SOLID":
                e.set_pattern_fill(s["hatch"], scale=pen.k * (0.012 if s["unit"] != "in" else 0.3 * 0.0254 * 1.6))
            for ring, flag in [(g.exterior, 1)] + [(r, 16) for r in g.interiors]:
                e.paths.add_polyline_path([pen.p(*q) for q in ring.coords[:-1]], is_closed=True, flags=flag)
            pen.lines[e.dxf.handle] = "wall"
    if s["walls"] == "outline" and "wall_thin" not in s["layers"]:
        for g in shapes:
            for ring in (g.exterior, *g.interiors):
                pen.poly(list(ring.simplify(1e-6).coords)[:-1], "wall", "wall")
        return
    if s["walls"] == "boxes":                                   # each wall on its own; lines run through each other at corners
        cut = unary_union(h.cuts)
        for b in h.boxes:
            rest = b.difference(cut)
            for g in getattr(rest, "geoms", [rest]):
                if g.area > 1e-4:
                    edges(pen, list(g.exterior.simplify(1e-6).coords), "wall")
        return
    for g in shapes:
        for ring in (g.exterior, *g.interiors):
            pts = list(ring.simplify(1e-6).coords)
            for a, b in zip(pts, pts[1:]):
                thin = "wall_thin" in s["layers"] and beside_thin(h, a, b)
                edges(pen, [a, b], "wall_thin" if thin else "wall")


def beside_thin(h, a, b):
    m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    ax, along, c = ("x", m[1], m[0]) if abs(a[0] - b[0]) < 1e-6 else ("y", m[0], m[1])
    return any(w[0] == ax and w[4] == h.ti and abs(abs(w[1] - c) - h.ti / 2) < 1e-4 and w[2] < along < w[3] for w in h.walls)


def edges(pen, pts, kind):
    mess, rnd = pen.s["mess"], pen.rnd
    for a, b in zip(pts, pts[1:]):
        if rnd.random() < 0.5:
            a, b = b, a
        if rnd.random() < mess and math.dist(a, b) > 0.6:       # broken in two, a hair apart
            t = rnd.uniform(0.3, 0.7)
            m = (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
            pen.line(a, m, kind, "wall")
            pen.line(m, b, kind, "wall")
        else:
            pen.line(a, b, kind, "wall")
        if rnd.random() < mess:                                 # drawn twice
            pen.line(a, b, kind, "wall")


def draw_door(pen, h, d):
    w, t, s = d["w"], d["t"], pen.s
    P = lambda u, v: h.to_world(d, u, v)                                   # noqa: E731

    def leaf(hinge, away, width):
        """One leaf hinged at u=hinge on the room side, closing towards `away` (+1/-1)."""
        o, face = P(hinge, t / 2), t / 2
        turn = math.radians(45 if s["door"] == "half" else 90)
        end = P(hinge + away * width * math.cos(turn), face + width * math.sin(turn))
        if s["door"] == "leaf":
            pen.line(o, end, "door", "door")
        else:
            n = (away * math.sin(turn) * .04, -math.cos(turn) * .04)
            pen.poly([o, end, P(hinge + away * width * math.cos(turn) + n[0], face + width * math.sin(turn) + n[1]), P(hinge + n[0], face + n[1])],
                     "door", "door")
        pen.arc(o, end, P(hinge + away * width, face), "door", "door")

    def draw():
        if d["style"] == "sliding":                                        # two panels, one behind the other
            for v in (-t / 2, t / 2):
                pen.line(P(-w / 2, v), P(w / 2, v), "door", "door")
            for u0, u1, v in ((-w / 2, .06, -.045), (-.06, w / 2, .005)):
                pen.poly([P(u0, v), P(u1, v), P(u1, v + .04), P(u0, v + .04)], "door", "door")
        elif d["style"] == "double":
            leaf(-w / 2, 1, w / 2)
            leaf(w / 2, -1, w / 2)
        else:
            low = d["where"] != "hi"
            leaf(-w / 2 if low else w / 2, 1 if low else -1, w)
    if s["block"]:
        pen.block("DOOR", P(0, 0), draw, "door", "door")
    else:
        draw()


def draw_window(pen, h, o):
    w, t = o["w"], o["t"]
    P = lambda u, v: h.to_world(o, u, v)                                   # noqa: E731

    def draw():
        windows.draw(pen, P, w, t, pen.s.get("windows", {"symbol": "lines", "frame": .05, "pane": .05, "set": 0}))
        if pen.s["sill"]:                                                  # sill outside
            pen.poly([P(-w / 2 - .06, -t / 2), P(-w / 2 - .06, -t / 2 - .06), P(w / 2 + .06, -t / 2 - .06), P(w / 2 + .06, -t / 2)],
                     "window", "window", close=False)
    if pen.s["block"]:
        pen.block("WINDOW", P(0, 0), draw, "window", "window")
    else:
        draw()


def draw_edges(pen, h):
    """Railings as two thin lines, floor edges (otla, parking) as one."""
    for axis, c, a, b, kind in h.edges:
        put = (lambda n, m: (n, m)) if axis == "x" else (lambda n, m: (m, n))
        if kind == "rail":
            for off in (-.03, .03):
                pen.line(put(c + off, a), put(c + off, b), "rail")
        elif kind == "slab":
            pen.line(put(c, a), put(c, b), "site")


def draw_columns(pen, h):
    """RCC columns inside the outer corners, where no opening is in the way."""
    out = []
    for ax, c, a, b, t in h.walls:
        if ax != "x" or t != h.te:
            continue
        for y, sign in ((a, 1), (b, -1)):
            col = box(c - t / 2, min(y - sign * t / 2, y + sign * .27), c + t / 2, max(y - sign * t / 2, y + sign * .27))
            if h.solid.buffer(.001).contains(col) and not any(col.intersects(k) for k in h.cuts + out):
                out.append(col)
                pts = [pen.p(*q) for q in col.exterior.coords[:-1]]
                pen.poly(col.exterior.coords[:-1], "column")
                e = pen.msp.add_hatch(color=2, dxfattribs={"layer": pen.layer("column")})
                e.paths.add_polyline_path(pts, is_closed=True)


def shape(pen, s, kind):
    if s[0] == "poly":
        pen.poly(s[1], kind)
    elif s[0] == "line":
        pen.line(s[1], s[2], kind)
    else:
        pen.circle(s[1], s[2], kind)


def draw_furniture(pen, h, items):
    for name, area, shapes in items:
        kind = "sanitary" if h.rooms[name]["type"] == "bath" else "furn"
        if pen.s["furn_blocks"]:
            c = area.centroid
            pen.block("ITEM", (c.x, c.y), lambda: [shape(pen, s, kind) for s in shapes], kind)     # noqa: B023
        else:
            for s in shapes:
                shape(pen, s, kind)


def text_width(s, height):
    return 0.72 * height * len(s)


def draw_names(pen, h, items):
    """Room name and clear size, where they cover the least furniture. -> {room: middle of its name}"""
    where = {}
    upright = pen.s["turn"] % 2 == 1                            # text stays level when the plan is turned
    for r in h.plan["rooms"]:
        name = r["name"]
        x0, y0, x1, y1 = h.clear[name].bounds
        w, d = h.size(name)
        size = f"{feet(w)} X {feet(d)}" if pen.s["text"] == "ft" else f"{w:.2f} x {d:.2f}"
        rows = [name] if r["type"] in ("duct", "stairs") else [name, size]
        room_w, room_d = (d, w) if upright else (w, d)
        full = text_width(max(rows, key=len), 1.0)
        height = min(.2, .9 * room_w / full, .5 * room_d / (1.7 * len(rows)))
        if height < .1 and " " in name:
            words = name.split()
            half = (len(words) + 1) // 2
            rows = [" ".join(words[:half]), " ".join(words[half:])] + rows[1:]
            height = min(.2, .92 * room_w / text_width(max(rows, key=len), 1.0), .8 * room_d / (1.7 * len(rows)))
        others = [a for n, a, _ in items if n == name] + [d_["swing"] for d_ in h.doors] + ([r["treads"]] if "treads" in r else [])
        best = None
        for size_of in (1, .8, .65):
            tw, th = size_of * text_width(max(rows, key=len), height), size_of * 1.7 * height * len(rows)
            if upright:
                tw, th = th, tw
            for i, j in itertools.product(range(13), range(13)):
                cx = x0 + tw / 2 + (x1 - x0 - tw) * i / 12 if x1 - x0 > tw else (x0 + x1) / 2
                cy = y0 + th / 2 + (y1 - y0 - th) * j / 12 if y1 - y0 > th else (y0 + y1) / 2
                t = box(cx - tw / 2, cy - th / 2, cx + tw / 2, cy + th / 2)
                cost = sum(t.intersection(o).area for o in others) / t.area + .05 * math.dist((cx, cy), ((x0 + x1) / 2, (y0 + y1) / 2)) + .3 * (1 - size_of)
                if best is None or cost < best[0]:
                    best = (cost, cx, cy, size_of)
        _, cx, cy, size_of = best
        height *= size_of
        px, py = pen.p(cx, cy)
        for i, row in enumerate(rows):
            e = pen.text(row, (cx, cy), height * (1 if row != size else .85))
            e.set_placement((px, py + ((len(rows) - 1) / 2 - i) * 1.7 * height * pen.k), align=TextEntityAlignment.MIDDLE_CENTER)
        where[name] = (cx, cy)
    return where


def draw_dims(pen, h):
    """A chain of wall-to-wall sizes and the overall size, below and to the left of the building."""
    k, s = pen.k, pen.s
    in_feet = s["text"] == "ft"
    over = {"dimtxt": .16 * k, "dimasz": .1 * k, "dimexe": .08 * k, "dimexo": .12 * k, "dimgap": .05 * k, "dimtad": 1, "dimblk": "OBLIQUE",
            "dimdec": 0 if s["unit"] == "mm" else 2, "dimtxsty": "OpenSans", "dimscale": 1, "dimlfac": 1}
    solid = [(ax, c) for ax, c, a, b, t in h.walls if t == h.te]
    x0, y0, x1, y1 = box(*h.solid.bounds).union(box(*[f(r["box"][i] for r in h.plan["rooms"]) for i, f in ((0, min), (1, min), (2, max), (3, max))])).bounds
    for axis in ("x", "y"):
        ticks = sorted({round(c, 4) for ax, c in solid if ax == axis})
        ticks = [t for i, t in enumerate(ticks) if i == 0 or t - ticks[i - 1] > .5]
        for row, pairs in ((.9, list(zip(ticks, ticks[1:]))), (1.5, [(ticks[0], ticks[-1])])):
            if row == 1.5 and len(ticks) < 3:
                continue
            for a, b in pairs:
                p1, p2, base = ((a, y0), (b, y0), (a, y0 - row)) if axis == "x" else ((x0, a), (x0, b), (x0 - row, a))
                level = (axis == "x") == (s["turn"] % 2 == 0)
                text = feet(b - a) if in_feet else "<>"
                pen.msp.add_linear_dim(base=pen.p(*base), p1=pen.p(*p1), p2=pen.p(*p2), angle=0 if level else 90, text=text, override=over,
                                       dxfattribs={"layer": pen.layer("dim")}).render()


def draw_sheet(pen, h):
    """Plot line, title, north point and border: drawn level, around the finished plan."""
    from ezdxf import bbox
    k, msp = pen.k, pen.msp
    if h.plan["plot"]:
        x0, y0, x1, y1 = h.plan["plot"]
        pen.poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], "site")
    ext = bbox.extents(msp, fast=True)
    (x0, y0, _), (x1, y1, _) = ext.extmin, ext.extmax
    at = {"layer": pen.layer("text"), "style": "OpenSans"}
    msp.add_text(h.plan["title"], height=.32 * k, dxfattribs=at).set_placement(((x0 + x1) / 2, y0 - .9 * k), align=TextEntityAlignment.MIDDLE_CENTER)
    msp.add_text("SCALE 1:100   ALL SIZES TO BE CHECKED ON SITE", height=.16 * k, dxfattribs=at).set_placement(
        ((x0 + x1) / 2, y0 - 1.5 * k), align=TextEntityAlignment.MIDDLE_CENTER)
    if not pen.s["frame"]:
        return
    at = {"layer": pen.layer("text")}
    nx, ny = x1 + 1.4 * k, y1 - .8 * k
    msp.add_circle((nx, ny), .5 * k, dxfattribs=at)
    msp.add_lwpolyline([(nx, ny + .5 * k), (nx - .2 * k, ny - .35 * k), (nx, ny - .15 * k), (nx + .2 * k, ny - .35 * k)], close=True, dxfattribs=at)
    msp.add_text("N", height=.25 * k, dxfattribs=at).set_placement((nx, ny + .75 * k), align=TextEntityAlignment.MIDDLE_CENTER)
    for g in (0, .15 * k):
        a, b, c, d = x0 - 1.5 * k - g, y0 - 2.6 * k - g, x1 + 2.6 * k + g, y1 + 1.5 * k + g
        msp.add_lwpolyline([(a, b), (c, b), (c, d), (a, d)], close=True, dxfattribs=at)


def draw_strays(pen, h):
    """Leftovers every real file has: short loose lines and construction lines."""
    x0, y0, x1, y1 = h.solid.bounds
    for _ in range(int(pen.s["mess"] * 60)):
        x, y, a = pen.rnd.uniform(x0, x1), pen.rnd.uniform(y0, y1), pen.rnd.uniform(0, 6.3)
        r = pen.rnd.uniform(.03, .3)
        pen.line((x, y), (x + r * math.cos(a), y + r * math.sin(a)), "furn")


# ── the answers ──
def answers(pen, h, name, names_at):
    corners = [pen.p(*q) for g in [h.solid, *(box(*r["box"]) for r in h.plan["rooms"])] for q in box(*g.bounds).exterior.coords]
    x0, y0 = (min(c[i] for c in corners) for i in (0, 1))
    x1, y1 = (max(c[i] for c in corners) for i in (0, 1))
    at = lambda q: [round((pen.p(*q)[0] - x0) / pen.k, 3), round((pen.p(*q)[1] - y0) / pen.k, 3)]     # noqa: E731
    ends = lambda ax, c, a, b: ((c, a), (c, b)) if ax == "x" else ((a, c), (b, c))                     # noqa: E731
    app = {"stairs": "entry", "shop": "office"}                  # the app's names for these
    zone, rooms = {}, [r for r in h.plan["rooms"] if r["type"] != "duct"]
    for pair in h.plan["open"]:                                  # open to each other = one zone
        a, b = (zone.get(n, {n}) for n in pair)
        for n in a | b:
            zone[n] = a | b
    out_rooms = []
    for i, r in enumerate(rooms):
        w, d = h.size(r["name"])
        if pen.s["turn"] % 2:
            w, d = d, w
        row = {"id": f"r{i}", "name": r["name"], "type": app.get(r["type"], r["type"]), "at": at(names_at[r["name"]]),
               "dims_ft": [round(w / .3048, 2), round(d / .3048, 2)] if r["name"] not in zone else None,
               "outline": [at(q) for q in h.clear[r["name"]].exterior.simplify(1e-6).coords[:-1]]}
        if r["name"] in zone:
            row["zone"] = "+".join(sorted(zone[r["name"]]))
        out_rooms.append(row)
    return {"plan": name, "file": name + ".dxf", "plan_bbox": [x0, y0, x1, y1], "units": pen.s["unit"], "split": "synthetic", "status": "reviewed",
            "notes": ["Drawn by training/synthetic/build.py, so the answers are exact. Not a real building.",
                      f"design {h.plan['slug']}, drawing style {pen.s['name']}", *([f"windows {pen.s['windows']['symbol']}"] if "windows" in pen.s else [])],
            "walls": [{"id": f"w{i}", "a": at(ends(*w[:4])[0]), "b": at(ends(*w[:4])[1]), "t": w[4]} for i, w in enumerate(h.walls)],
            "doors": [{"id": f"d{i}", "at": at(d["at"]), "w": round(d["w"], 3), "style": d["style"]} for i, d in enumerate(h.doors)],
            "windows": [{"id": f"win{i}", "at": at(d["at"]), "w": round(d["w"], 3)} for i, d in enumerate(h.windows)],
            "rooms": out_rooms, "check": [], "lines": pen.lines}


def make(plan, style, seed, out, name):
    """-> design faults (nothing is written then), or None"""
    rnd = random.Random(f"{plan['slug']}-{style['name']}-{seed}")
    h = House(vary(plan, seed), style["te"], style["ti"])
    faults = h.check()
    if faults:
        return faults
    pen = Pen(style, rnd)
    treads, arrows = stairs(h)
    items = furnish(h, rnd)
    draw_walls(pen, h)
    for d in h.doors:
        draw_door(pen, h, d)
    for w in h.windows:
        draw_window(pen, h, w)
    draw_edges(pen, h)
    if style["columns"]:
        draw_columns(pen, h)
    for a, b in treads:
        pen.line(a, b, "stair")
    for a, b in arrows:
        pen.line(a, b, "stair")
        pen.circle(a, .05, "stair")
        d = math.atan2(b[1] - a[1], b[0] - a[0])
        for turn in (2.7, -2.7):
            pen.line(b, (b[0] + .18 * math.cos(d + turn), b[1] + .18 * math.sin(d + turn)), "stair")
    draw_furniture(pen, h, items)
    names_at = draw_names(pen, h, items)
    if style["mess"]:
        draw_strays(pen, h)
    if style["dims"]:
        draw_dims(pen, h)
    draw_sheet(pen, h)
    pen.doc.saveas(os.path.join(out, name + ".dxf"))
    text = json.dumps(answers(pen, h, name, names_at), indent=1, ensure_ascii=False)
    text = re.sub(r"\[\s+(-?[\d.]+),\s+(-?[\d.]+)\s+\]", r"[\1, \2]", text)
    with open(os.path.join(out, name + ".json"), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return None


def job(args):
    plan, style, seed, out, name, draw_pictures = args
    for again in (0, 1000, 2000) if seed else (0,):              # too tight: other room sizes
        faults = make(plan, style, seed + again, out, name)
        if not faults:
            break
    if not faults and draw_pictures:
        picture(out, name)
    return faults


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--variants", type=int, default=0, help="this many of each design, instead of the twelve as designed")
    ap.add_argument("--total", type=int, default=0, help="add new variants, evenly over the designs, until the folder holds this many plans")
    ap.add_argument("--out", default=os.path.join(HERE, "plans"))
    ap.add_argument("--no-pictures", action="store_true")
    ap.add_argument("--windows", choices=["varied", "plain"], default="varied", help="how variants draw windows (windows.py); plain: lines only")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    if a.total:
        there = [f[:-4] for f in os.listdir(a.out) if f.endswith(".dxf")]
        seed = max((int(n[-3:]) for n in there if re.search(r"_\d{3}$", n)), default=0)
        missing = a.total - len(there)
        while missing > 0:                                       # again for the ones left out
            wanted = [(i, seed + 1 + n // len(PLANS)) for n, i in zip(range(missing), itertools.cycle(range(len(PLANS))))]
            seed = wanted[-1][1]
            missing -= draw(wanted, a)
        return
    draw([(i, seed) for i in range(len(PLANS)) for seed in (range(1, a.variants + 1) if a.variants else [0])], a)


def draw(wanted, a):
    """Draws these (design number, seed) plans. -> how many were drawn"""
    jobs = []
    for i, seed in wanted:
        plan, style = PLANS[i], STYLES[(i + seed * 5) % len(STYLES)]
        if seed:                                                 # other habits combined: more offices than the twelve
            r = random.Random(f"{plan['slug']}{seed}")
            style = {**style, "turn": r.randrange(4), "mirror": r.random() < .5, "door": r.choice(["panel", "leaf", "half"]),
                     "window": r.choice([3, 4]), "sill": r.random() < .4}
            if a.windows == "varied":
                style["windows"] = windows.habits(r)
        name = f"{plan['slug']}_{seed:03d}" if seed else plan["slug"]
        jobs.append((plan, style, seed, a.out, name, not a.no_pictures))
    with ProcessPoolExecutor(max(2, (os.cpu_count() or 4) * 2 // 3)) as pool:
        results = list(pool.map(job, jobs))
    left_out = [(j[4], f) for j, f in zip(jobs, results) if f]
    for name, faults in left_out:
        print(f"{name}: left out - {'; '.join(faults)}")
    print(f"{len(jobs) - len(left_out)} plans in {a.out}, {len(left_out)} left out for design faults", flush=True)
    return len(jobs) - len(left_out)


if __name__ == "__main__":
    main()
