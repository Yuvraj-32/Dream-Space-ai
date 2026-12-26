"""Turns a room layout (plans.py) into a building in metres: walls, openings, stairs, furniture, and a design check."""
import itertools
import math
import random

from shapely.geometry import Polygon, box
from shapely.ops import unary_union

EPS = 1e-6
OUTDOOR = ("rail", "slab", "duct")
HABITABLE = ("bedroom", "living_room", "office", "dining", "kitchen", "shop")
# smallest clear area (m2) and width (m), after the National Building Code of India; closets etc. by common practice
MINIMUM = {"bedroom": (7.5, 2.1), "living_room": (9.5, 2.4), "kitchen": (3.3, 1.5), "bath": (1.8, 1.1), "dining": (5.0, 2.1),
           "office": (5.0, 2.0), "closet": (1.8, 1.1), "storage": (1.2, 0.9), "pooja": (1.2, 0.9), "entry": (1.0, 0.9),
           "stairs": (4.0, 1.8), "shop": (12, 3)}


def vary(plan, seed, lo=0.94, hi=1.12):
    """The same layout with every bay a little wider or narrower. Seed 0 is the plan as designed."""
    if not seed:
        return plan
    rnd = random.Random(f"{plan['slug']}-{seed}")
    maps = []
    for k in (0, 1):
        ticks = sorted({round(r["box"][i], 4) for r in plan["rooms"] for i in (k, k + 2)})
        at = [ticks[0]]
        for a, b in zip(ticks, ticks[1:]):
            at.append(at[-1] + (b - a) * rnd.uniform(lo, hi))
        maps.append(dict(zip(ticks, at)))
    rooms = [{**r, "box": [maps[i % 2][round(v, 4)] for i, v in enumerate(r["box"])]} for r in plan["rooms"]]
    return {**plan, "rooms": rooms, "plot": None}


class House:
    def __init__(self, plan, te=0.23, ti=0.115):
        self.plan, self.te, self.ti = plan, te, ti
        self.rooms = {r["name"]: r for r in plan["rooms"]}
        self.problems = []
        self._walls()
        self._openings()
        self._clear_areas()

    # ── walls ──
    def _side(self, axis, c, m, sign):
        """The room touching line `axis`=c at position m on its low (-1) or high (+1) side."""
        x, y = (c + sign * 1e-3, m) if axis == "x" else (m, c + sign * 1e-3)
        return next((r for r in self.plan["rooms"] if r["box"][0] < x < r["box"][2] and r["box"][1] < y < r["box"][3]), None)

    def _kind(self, a, b):
        if a is b:
            return None
        if a and b and frozenset((a["name"], b["name"])) in self.plan["open"]:
            return None
        ka, kb = (a["kind"] if a else "none"), (b["kind"] if b else "none")
        if ka == "in" and kb == "in":
            return "ti"
        if "in" in (ka, kb) or "duct" in (ka, kb):
            return "te"
        return "rail" if "rail" in (ka, kb) else "slab"

    def _walls(self):
        self.edges = []                                  # (axis, c, a, b, kind)
        for axis, k in (("x", 0), ("y", 1)):
            lines = sorted({r["box"][i] for r in self.plan["rooms"] for i in (k, k + 2)})
            stops = sorted({r["box"][i] for r in self.plan["rooms"] for i in (1 - k, 3 - k)})
            for c in lines:
                run = None
                for a, b in zip(stops, stops[1:]):
                    kind = self._kind(self._side(axis, c, (a + b) / 2, -1), self._side(axis, c, (a + b) / 2, 1))
                    if run and run[2] == kind and abs(run[1] - a) < EPS:
                        run[1] = b
                        continue
                    if run and run[2]:
                        self.edges.append((axis, c, *run))
                    run = [a, b, kind]
                if run and run[2]:
                    self.edges.append((axis, c, *run))
        self.walls = [(ax, c, a, b, self.te if k == "te" else self.ti) for ax, c, a, b, k in self.edges if k in ("te", "ti")]
        self.boxes = [self._box(ax, c, a - t / 2, b + t / 2, t) for ax, c, a, b, t in self.walls]
        self.solid = unary_union(self.boxes)

    @staticmethod
    def _box(axis, c, a, b, t):
        return box(c - t / 2, a, c + t / 2, b) if axis == "x" else box(a, c - t / 2, b, c + t / 2)

    # ── doors and windows ──
    def _shared(self, name, other):
        """The wall `name` shares with another room, or with the outside on side N/S/E/W: (axis, c, a, b, side sign)."""
        x0, y0, x1, y1 = self.rooms[name]["box"]
        found = []
        for side, axis, c, a, b, sign in (("W", "x", x0, y0, y1, 1), ("E", "x", x1, y0, y1, -1),
                                          ("S", "y", y0, x0, x1, 1), ("N", "y", y1, x0, x1, -1)):
            cuts = sorted({a, b, *(v for r in self.plan["rooms"] for v in (r["box"][1::2] if axis == "x" else r["box"][::2]) if a < v < b)})
            run = None
            for p, q in zip(cuts, cuts[1:]):
                out = self._side(axis, c, (p + q) / 2, -sign)
                outdoors = out is None or (out["kind"] in ("rail", "slab"))
                if (out and out["name"] == other) or (side == other and outdoors):
                    run = [run[0] if run else p, q]
            if run:
                found.append((axis, c, *run, sign))
        if not found:
            raise ValueError(f"{self.plan['slug']}: {name} and {other} share no wall")
        return max(found, key=lambda s: s[3] - s[2])

    def _place(self, name, other, w, where, hug):
        axis, c, a, b, sign = self._shared(name, other)
        t = next((w_[4] for w_ in self.walls if w_[0] == axis and abs(w_[1] - c) < EPS and w_[2] - EPS <= a and b <= w_[3] + EPS), None)
        if t is None:
            t = next((w_[4] for w_ in self.walls if w_[0] == axis and abs(w_[1] - c) < EPS
                      and w_[2] < (a + b) / 2 < w_[3]), self.te)
        lo, hi = a + self.te / 2 + hug, b - self.te / 2 - hug
        w = min(w, round(hi - lo, 3))
        mid = {"lo": lo + w / 2, "hi": hi - w / 2, "mid": (a + b) / 2}[where]
        return {"axis": axis, "c": c, "m": mid, "w": w, "t": t, "sign": sign, "where": where,
                "at": (c, mid) if axis == "x" else (mid, c), "room": name, "to": other}

    def _openings(self):
        self.doors, self.windows = [], []
        for name, other, w, where, style in self.plan["doors"]:
            d = self._place(name, other, w, where, 0.05)
            d["style"] = style
            d["swing"] = self._swing(d)
            self.doors.append(d)
        for name, other, w, where in self.plan["windows"]:
            self.windows.append(self._place(name, other, w, where, 0.15))
        cut = [self._box(o["axis"], o["c"], o["m"] - o["w"] / 2, o["m"] + o["w"] / 2, o["t"] + 0.01) for o in self.doors + self.windows]
        self.drawn = self.solid.difference(unary_union(cut)) if cut else self.solid
        self.cuts = cut
        for i, o in enumerate(self.doors + self.windows):
            if not self.solid.buffer(0.01).contains(cut[i]):
                self.problems.append(f"opening {o['room']} -> {o['to']} is not inside a wall")
            for j in range(i):
                if cut[i].buffer(0.05).intersects(cut[j]):
                    self.problems.append(f"openings of {o['room']} and {(self.doors + self.windows)[j]['room']} touch")

    @staticmethod
    def to_world(o, u, v):
        """u along the wall from the opening's middle, v from the wall's middle into the room."""
        return (o["c"] + o["sign"] * v, o["m"] + u) if o["axis"] == "x" else (o["m"] + u, o["c"] + o["sign"] * v)

    def _swing(self, d):
        """The floor a door needs to stay free (its swing, or a step in front of a slider)."""
        depth = {"single": d["w"], "double": d["w"] / 2, "sliding": 0.6}[d["style"]]
        return Polygon([self.to_world(d, u * d["w"] / 2, v) for u, v in ((-1, 0), (1, 0), (1, d["t"] / 2 + depth), (-1, d["t"] / 2 + depth))])

    # ── rooms ──
    def _clear_areas(self):
        self.clear = {}
        for r in self.plan["rooms"]:
            p = box(*r["box"]).difference(self.solid)
            if p.geom_type != "Polygon":
                p = max(p.geoms, key=lambda g: g.area)
            self.clear[r["name"]] = p

    def size(self, name):
        x0, y0, x1, y1 = self.clear[name].bounds
        return x1 - x0, y1 - y0

    # ── what an architect would send back ──
    def check(self):
        out = list(self.problems)
        rooms = self.plan["rooms"]
        shapes = [box(*r["box"]) for r in rooms]
        for i, a in enumerate(shapes):
            for j in range(i):
                if a.intersection(shapes[j]).area > 1e-4:
                    out.append(f"{rooms[i]['name']} overlaps {rooms[j]['name']}")
        whole = unary_union(shapes)
        if whole.geom_type != "Polygon" or whole.interiors:
            out.append("the rooms leave a gap in the building")
        for r in rooms:
            if r["kind"] != "in" or r["type"] not in MINIMUM:
                continue
            (w, h), (area, width) = self.size(r["name"]), MINIMUM[r["type"]]
            if w * h < area - 0.02 or min(w, h) < width - 0.02:
                out.append(f"{r['name']} is too small: {w:.2f} x {h:.2f} m")
        # everyone can walk in from outside
        links = {r["name"]: set() for r in rooms}
        for d in self.doors:
            if d["to"] in links:
                links[d["room"]].add(d["to"])
                links[d["to"]].add(d["room"])
        for pair in self.plan["open"]:
            a, b = pair
            links[a].add(b)
            links[b].add(a)
        entrances = {d["room"] for d in self.doors if d["to"] in "NSEW" or self.rooms[d["to"]]["kind"] == "slab"}
        seen, todo = set(), sorted(entrances) or ["STAIR"]
        while todo:
            n = todo.pop()
            if n not in seen:
                seen.add(n)
                todo += links[n]
        out += [f"{r['name']} cannot be reached" for r in rooms if r["kind"] == "in" and r["name"] not in seen]
        # light and air: a window or a glazed door, or open plan to a room that has one
        lit = {w["room"] for w in self.windows} | {n for d in self.doors for n in (d["room"], d["to"])
                                                   if d["to"] in links and "in" != self.rooms[d["to"]]["kind"] or d["style"] == "sliding"}
        for r in rooms:
            if r["type"] in HABITABLE + ("bath",) and r["kind"] == "in" and r["name"] not in lit and r["name"] != "PANTRY" \
                    and not any(r["name"] in p and (p - {r["name"]}) & lit for p in self.plan["open"]):
                out.append(f"{r['name']} has no window")
        for i, a in enumerate(self.doors):
            for b in self.doors[:i]:
                if a["swing"].intersection(b["swing"]).area > 0.05:
                    out.append(f"doors {a['room']}/{a['to']} and {b['room']}/{b['to']} hit each other")
            if a["w"] < 0.68:
                out.append(f"door {a['room']}/{a['to']} is only {a['w']:.2f} m wide")
            kinds = {self.rooms[n]["type"] for n in (a["room"], a["to"]) if n in links}
            if kinds in ({"bath", "kitchen"}, {"bath", "pooja"}):
                out.append(f"{a['room']} opens straight off {a['to']}")
        return out


# ── furniture: shapes in local metres, u along the wall (from the middle), v into the room ──
def rect(u0, v0, u1, v1):
    return ("poly", [(u0, v0), (u1, v0), (u1, v1), (u0, v1)])


def bed(w=1.8, l=2.0):
    s = [rect(-w / 2, 0, w / 2, l), ("line", (-w / 2, .62 * l), (w / 2, .7 * l)), rect(-w / 2, 0, w / 2, .08)]
    n = 2 if w > 1.3 else 1
    pw = w / n
    s += [rect(-w / 2 + i * pw + .08, .14, -w / 2 + (i + 1) * pw - .08, .48) for i in range(n)]
    for side in (-1, 1):
        u = side * (w / 2 + .25)
        s += [rect(u - .22, 0, u + .22, .42), ("circle", (u, .21), .11)]
    return (w + .94, l), s


def wardrobe(w=1.8, d=.6):
    n = max(1, round(w / .6))
    return (w, d), [rect(-w / 2, 0, w / 2, d), ("line", (-w / 2, d / 2), (w / 2, d / 2))] + \
        [("line", (-w / 2 + (i + .35) * w / n, .12), (-w / 2 + (i + .6) * w / n, d - .1)) for i in range(n)]


def sofa(seats=3):
    w, sw = seats * .6 + .4, .6
    s = [rect(-w / 2, 0, w / 2, .85), rect(-w / 2, 0, -w / 2 + .2, .85), rect(w / 2 - .2, 0, w / 2, .85)]
    s += [rect(-w / 2 + .2 + i * sw, .22, -w / 2 + .2 + (i + 1) * sw, .85) for i in range(seats)]
    return (w, 1.75), s + [rect(-.5, 1.2, .5, 1.7)]


def tv(w=1.6):
    return (w, .42), [rect(-w / 2, 0, w / 2, .42), rect(-.5, .12, .5, .18)]


def dining(n=6):
    k = n // 2
    w = .62 * k + .1
    s = [rect(-w / 2, .55, w / 2, 1.4)]
    for i in range(k):
        u = -w / 2 + .05 + .62 * (i + .5)
        s += [rect(u - .21, .08, u + .21, .48), rect(u - .21, 1.47, u + .21, 1.87), ("line", (u - .21, .15), (u + .21, .15)),
              ("line", (u - .21, 1.8), (u + .21, 1.8))]
    return (w, 1.95), s


def wc():
    return (.42, .7), [rect(-.21, 0, .21, .19), ("ellipse", (0, .43), .18, .25)]


def basin():
    return (.55, .45), [rect(-.275, 0, .275, .45), ("ellipse", (0, .23), .2, .15), ("circle", (0, .23), .02)]


def shower():
    return (.85, .85), [rect(-.42, 0, .42, .84), ("line", (-.42, 0), (.42, .84)), ("line", (-.42, .84), (.42, 0)), ("circle", (0, .42), .05)]


def counter(w, sink=True, hob=True):
    s = [rect(-w / 2, 0, w / 2, .6)]
    if sink:
        u = -w / 4
        s += [rect(u - .3, .09, u + .3, .51), rect(u - .25, .14, u + .25, .46), ("circle", (u, .3), .03)]
    if hob:
        u = w / 4
        s += [rect(u - .3, .08, u + .3, .54)] + [("circle", (u + a, .31 + b), .07) for a in (-.15, .15) for b in (-.11, .11)]
    return (w, .6), s


def fridge():
    return (.7, .7), [rect(-.35, 0, .35, .7), ("line", (-.35, .62), (.35, .62)), ("line", (-.35, 0), (.35, .7))]


def washer():
    return (.6, .6), [rect(-.3, 0, .3, .6), ("circle", (0, .33), .2)]


def desk(w=1.4):
    return (w, 1.4), [rect(-w / 2, 0, w / 2, .65), rect(-.24, .75, .24, 1.2), ("line", (-.24, 1.12), (.24, 1.12)), rect(-.25, .1, .25, .2)]


def boss_desk():
    return (1.7, 2.6), [rect(-.85, .95, .85, 1.7), rect(-.27, .3, .27, .82), rect(-.62, 1.9, -.14, 2.35), rect(.14, 1.9, .62, 2.35)]


def workstations(n=3):
    s, w = [], n * 1.2
    for i in range(n):
        u = -w / 2 + 1.2 * i
        s += [rect(u, .85, u + 1.2, 1.45), rect(u, 1.45, u + 1.2, 2.05), rect(u + .38, .3, u + .82, .74), rect(u + .38, 2.16, u + .82, 2.6)]
    return (w, 2.7), s


def shelves(w):
    return (w, .45), [rect(-w / 2, 0, w / 2, .45), ("line", (-w / 2, 0), (w / 2, .45)), ("line", (-w / 2, .45), (w / 2, 0))]


def car():
    w, l = 1.7, 3.9
    return (w + .4, l), [("poly", [(-w / 2 + .15, 0), (w / 2 - .15, 0), (w / 2, .3), (w / 2, l - .5), (w / 2 - .3, l), (-w / 2 + .3, l), (-w / 2, l - .5), (-w / 2, .3)]),
                    ("poly", [(-.65, 2.75), (.65, 2.75), (.75, 3.2), (-.75, 3.2)]), ("poly", [(-.7, .5), (.7, .5), (.62, .95), (-.62, .95)]),
                    rect(-.62, 1.05, .62, 2.65)]


def altar(w=.9):
    return (w, .45), [rect(-w / 2, 0, w / 2, .45), ("circle", (0, .22), .12)]


def dresser():
    return (1.0, .75), [rect(-.5, 0, .5, .4), ("line", (-.4, .05), (.4, .05)), ("circle", (0, .57), .17)]


# per room type: (choices from large to small, may stand under a window, may stand in the middle of the floor)
WANTED = {
    "bedroom": [([bed(), bed(1.5, 1.95), bed(1.0, 1.9)], True), ([wardrobe(2.4), wardrobe(1.8), wardrobe(1.2)], False), ([dresser()], False)],
    "living_room": [([sofa(3), sofa(2)], True), ([tv(1.8), tv(1.2)], False)],
    "dining": [([dining(6), dining(4)], True)],
    "bath": [([wc()], True), ([basin()], False), ([shower()], True)],
    "kitchen": [([counter(w / 10) for w in range(36, 14, -2)], True), ([fridge()], False), ([counter(w / 10, False, False) for w in range(24, 8, -2)], True)],
    "closet": [([wardrobe(w / 10) for w in (24, 18, 15, 12)], False), ([wardrobe(1.8), wardrobe(1.2)], False)],
    "storage": [([shelves(w / 10) for w in (20, 15, 12, 9)], False)],
    "pooja": [([altar(), altar(.6)], True)],
    "garage": [([car()], True)],
    "office": [([desk(), desk(1.1)], True), ([wardrobe(1.2)], False)],
    "shop": [([shelves(4.0), shelves(3.0)], False), ([shelves(4.0), shelves(3.0)], False), ([counter(2.0, False, False)], False),
             ([dining(4)], True)],
}
BY_NAME = {**{n: [([wc()], True), ([basin()], False)] for n in ("GENTS TOILET", "LADIES TOILET", "STAFF TOILET")},
           "CONFERENCE": [([dining(8), dining(6)], True)], "MD OFFICE": [([boss_desk()], True), ([wardrobe(1.8)], False)],
           "OPEN OFFICE": [([workstations(4), workstations(3)], True)] * 2 + [([shelves(2.0)], False)],
           "RECEPTION LOBBY": [([sofa(3), sofa(2)], True), ([counter(1.6, False, False)], False)], "UTILITY": [([washer()], True)],
           "WASH AREA": [([washer()], True), ([basin()], True)], "LAUNDRY": [([washer()], True), ([counter(1.2, True, False)], True)],
           "CHOKDI": [([basin()], True)], "DINING": [([dining(6), dining(4)], True)], "PANTRY": [([counter(w / 10, True, False) for w in (24, 20, 16, 12)], True)],
           "KITCHEN / DINING": [([counter(w / 10) for w in range(30, 16, -2)], True), ([fridge()], False), ([dining(4)], True)],
           "LIVING / BED ROOM": [([bed(1.5, 1.95), bed(1.0, 1.9)], True), ([wardrobe(1.2)], False), ([tv(1.2)], False)],
           "LIVING / DINING": [([sofa(3)], True), ([tv(1.2)], False), ([dining(4)], True)]}


def furnish(house, rnd):
    """-> [(room name, item's floor area, shapes in metres)]; nothing stands in a door's way."""
    out = []
    doors = []
    for d in house.doors:                                      # free floor on both sides of every door
        step = Polygon([house.to_world(d, u * d["w"] / 2, v) for u, v in ((-1, -.55), (1, -.55), (1, .55), (-1, .55))])
        doors.append(unary_union([d["swing"], step]))
    doors = unary_union(doors)
    views = unary_union([house._box(w["axis"], w["c"], w["m"] - w["w"] / 2, w["m"] + w["w"] / 2, w["t"] + .3) for w in house.windows])
    for r in house.plan["rooms"]:
        name, taken = r["name"], []
        room = house.clear[name].buffer(0.004)
        # places furniture may not lean: where this room is open to the next one
        x0, y0, x1, y1 = house.clear[name].bounds
        gaps = [box(*r["box"]).intersection(box(*house.rooms[(set(p) - {name}).pop()]["box"])).buffer(.1 if r["type"] == "dining" else .45)
                for p in house.plan["open"] if name in p]
        blocked = unary_union([doors, *gaps])
        insets = (0, house.ti / 2, house.te / 2) if gaps else (0,)     # an open side reaches the wall's middle line
        for choices, under_window in BY_NAME.get(name, WANTED.get(r["type"], [])):
            best = None
            for (w, depth), shapes in choices:
                for side, back in itertools.product("SNWE", insets):
                    span = (x0 + back, x1 - back) if side in "SN" else (y0 + back, y1 - back)
                    n = int((span[1] - span[0] - w) / .1)
                    if n < 0:
                        continue
                    for i in range(n + 2):
                        m = min(span[0] + w / 2 + .1 * i, span[1] - w / 2)
                        place = {"S": lambda u, v: (m + u, y0 + back + v), "N": lambda u, v: (m - u, y1 - back - v),
                                 "W": lambda u, v: (x0 + back + v, m - u), "E": lambda u, v: (x1 - back - v, m + u)}[side]
                        area = Polygon([place(-w / 2, 0), place(w / 2, 0), place(w / 2, depth), place(-w / 2, depth)])
                        if not room.contains(area) or area.intersection(blocked).area > .002 \
                                or any(area.intersection(t).area > .001 for t in taken):
                            continue
                        glass = area.intersects(views)
                        if glass and not under_window:
                            continue
                        aisle = Polygon([place(-w / 2, 0), place(w / 2, 0), place(w / 2, depth + .6), place(-w / 2, depth + .6)])
                        score = -3 * sum(aisle.intersection(t).area for t in taken) + 1.5 * min(1, room.intersection(aisle).area / aisle.area)
                        score += .4 * (i == 0 or m == span[1] - w / 2) if r["type"] != "bedroom" or depth < 1 else -.3 * abs(m - sum(span) / 2)
                        score += (.8 if r["type"] == "kitchen" and w > 1 else -.5) * glass + .2 * rnd.random()
                        if taken and r["type"] == "living_room" and w < 2 and depth < .5:       # the TV faces the sofa
                            score -= .8 * abs(taken[0].centroid.x - area.centroid.x if side in "SN" else taken[0].centroid.y - area.centroid.y)
                        if best is None or score > best[0]:
                            best = (score, area, [move(s, place) for s in shapes])
                if best:
                    break
            if best:
                taken.append(best[1])
                out.append((name, best[1], best[2]))
    return out


def move(shape, place):
    if shape[0] == "poly":
        return ("poly", [place(*p) for p in shape[1]])
    if shape[0] == "line":
        return ("line", place(*shape[1]), place(*shape[2]))
    if shape[0] == "circle":
        return ("circle", place(*shape[1]), shape[2])
    (cu, cv), a, b = shape[1], shape[2], shape[3]              # an ellipse, as a many-sided outline
    return ("poly", [place(cu + a * math.cos(k * math.pi / 12), cv + b * math.sin(k * math.pi / 12)) for k in range(24)])


def stairs(house):
    """Dog-legged flight: treads of about 25 cm, landing at the far end from the way in. -> list of lines, and the arrow"""
    lines, arrows = [], []
    for r in house.plan["rooms"]:
        if r["type"] != "stairs":
            continue
        x0, y0, x1, y1 = house.clear[r["name"]].bounds
        upright = y1 - y0 > x1 - x0
        near = [box(*house.rooms[(set(p) - {r["name"]}).pop()]["box"]).centroid for p in house.plan["open"] if r["name"] in p]
        a, b, c0, c1 = (y0, y1, x0, x1) if upright else (x0, x1, y0, y1)
        width = (c1 - c0) / 2
        target = sum((p.y if upright else p.x) for p in near) / len(near) if near else a
        landing_high = target < (a + b) / 2
        run = b - a - width - (.9 if b - a > 3 else 0)          # a way in at the near end
        n = max(7, int(run / .25))
        start = (b - width - n * .25) if landing_high else (a + width)
        put = (lambda along, across: (across, along)) if upright else (lambda along, across: (along, across))
        for i in range(n + 1):
            lines.append((put(start + i * .25, c0), put(start + i * .25, c1)))
        mid = (c0 + c1) / 2
        lines += [(put(start, mid - .04), put(start + n * .25, mid - .04)), (put(start, mid + .04), put(start + n * .25, mid + .04))]
        far, close = (start + n * .25, start) if landing_high else (start, start + n * .25)
        arrows.append((put(close, c0 + width / 2), put(far, c0 + width / 2)))
        r["treads"] = box(*put(start, c0), *put(start + n * .25, c1))
    return lines, arrows

