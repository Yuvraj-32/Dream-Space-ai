"""Curved walls, and the windows and doors in them. Metres, Y up.

A curved wall is drawn as two curved lines one wall thickness apart, and those lines can be
anything: ARC, ELLIPSE or SPLINE entities, curved ("bulge") parts of a polyline, or a polyline
with many short sides. walls.py pairs straight lines only, so everything curved is read here:

1. collect()       every curved line of the drawing as a row of close points (a Face)
2. find_curves()   pair the ones on wall layers: the wall runs along the middle (a Bend)
3. add_single()    one curved line that closes the gap between two walls is a wall too
4. connect()       straight walls and curves that meet share their end point
5. cut_openings()  windows and doors drawn on top of a curved wall that runs on underneath
   fill_gaps()     curved glass lines, or a door swing, between two wall ends: a window or door
6. pieces()        the rest of the app knows straight walls only, so a Bend leaves as short
                   straight pieces, each tagged with its curve so it can be drawn smooth again

Pieces never go through the straight-wall rules: those would join them into straight walls,
or throw the short ones out as stubs.
"""
import math

MIN_T, MAX_T = 0.06, 0.65         # wall thickness, as in walls.py
MIN_RADIUS = 0.45                 # tighter bends are rounded corners, columns and furniture
MIN_LENGTH = 0.30                 # of a curved wall
LOOSE_MAX = 2.0                   # a curve shorter than this must be built against walls at both ends
STEP = 0.05                       # distance between the points of a Face
MAX_POINTS = 9000                 # of all wall faces together (time limit for odd drawings)
SAME_T = 0.035                    # the two faces stay this evenly apart
HOLE = 0.45                       # a partition may interrupt one face for this long
PARALLEL = math.sin(math.radians(12.0))
PIECE_TURN = math.radians(15.0)   # a piece turns this much at most ...
PIECE_SAG = 0.02                  # ... and stays this close to the true curve
PANEL_TURN, PANEL_SAG = math.radians(40.0), 0.15      # the same for one flat pane of curved glass
FACET_TURN = (math.radians(1.5), math.radians(26.0))  # corner between two sides of a many-sided curve
FACET_MAX, FACET_MIN_CORNERS = 1.2, 4
WINDOW_GAP, DOOR_GAP = (0.35, 7.0), (0.55, 2.6)


def _dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _unit(a, b):
    d = _dist(a, b) or 1e-9
    return (b[0] - a[0]) / d, (b[1] - a[1]) / d


def _turns(pts):
    """Signed change of direction at every inner point."""
    dirs = [math.atan2(q[1] - p[1], q[0] - p[0]) for p, q in zip(pts, pts[1:])]
    return [(b - a + math.pi) % (2 * math.pi) - math.pi for a, b in zip(dirs, dirs[1:])]


def _length(pts):
    return sum(_dist(p, q) for p, q in zip(pts, pts[1:]))


def _spaced(pts, step=STEP):
    """The same line with points `step` apart (both ends kept)."""
    total = _length(pts)
    n = max(2, int(math.ceil(total / step)))
    out, k, left = [pts[0]], 0, 0.0
    for i in range(1, n):
        want = total * i / n
        while k < len(pts) - 2 and left + _dist(pts[k], pts[k + 1]) < want:
            left += _dist(pts[k], pts[k + 1])
            k += 1
        u = (want - left) / (_dist(pts[k], pts[k + 1]) or 1e-9)
        out.append((pts[k][0] + (pts[k + 1][0] - pts[k][0]) * u, pts[k][1] + (pts[k + 1][1] - pts[k][1]) * u))
    return out + [pts[-1]]


def arc_points(a, step=STEP):
    """(cx, cy, r, sweep_deg, sx, sy, ex, ey) -> points along the arc, whichever way it was mirrored."""
    cx, cy, r, sweep = a[0], a[1], a[2], math.radians(a[3])
    a0, a1 = math.atan2(a[5] - cy, a[4] - cx), math.atan2(a[7] - cy, a[6] - cx)
    ccw = (a1 - a0) % (2 * math.pi)
    sign = 1.0 if abs(ccw - sweep) <= abs((2 * math.pi - ccw) - sweep) else -1.0
    n = max(4, min(400, int(math.ceil(r * sweep / step))))
    return [(cx + r * math.cos(a0 + sign * sweep * k / n), cy + r * math.sin(a0 + sign * sweep * k / n))
            for k in range(n + 1)]


class Face:
    """One curved line of the drawing."""
    __slots__ = ("pts", "role", "arc", "symbol", "length", "turn", "used")

    def __init__(self, pts, role, arc=None, symbol=None):
        self.pts, self.role, self.arc, self.symbol = _spaced(pts), role, arc, symbol
        self.length, self.turn = _length(self.pts), sum(abs(t) for t in _turns(self.pts))
        self.used = [False] * len(self.pts)

    @property
    def radius(self):
        return self.length / self.turn if self.turn > 1e-6 else math.inf

    @property
    def closed(self):
        return _dist(self.pts[0], self.pts[-1]) < 0.02 and self.length > 0.5

    def door_like(self):
        """A quarter circle one door wide."""
        return 0.5 <= self.radius <= 1.35 and math.radians(65) <= self.turn <= math.radians(105)


class Bend:
    """A curved wall: its centre line, thickness, and the windows/doors standing at its ends."""
    __slots__ = ("pts", "t")

    def __init__(self, pts, t):
        self.pts, self.t = pts, t


def _smooth_runs(pts):
    """Split a curve where it has a real corner or stops bending."""
    out, start = [], 0
    for k, turn in enumerate(_turns(pts), 1):
        if abs(turn) > math.radians(30):
            out.append(pts[start:k + 1])
            start = k
    return out + [pts[start:]]


def _facet_runs(segs):
    """Runs of short sides that keep turning the same way: a curve drawn as a many-sided line."""
    runs, run, side = [], [], 0
    for s in segs:
        ok = 0.02 < _dist(s[:2], s[2:]) <= FACET_MAX
        if ok and run and _dist(run[-1], s[:2]) < 1e-3:
            turn = _turns([run[-2], run[-1], s[2:]])[0]
            if FACET_TURN[0] <= abs(turn) <= FACET_TURN[1] and (not side or (turn > 0) == (side > 0)):
                run.append(s[2:])
                side = turn
                continue
        if len(run) >= FACET_MIN_CORNERS + 2:
            runs.append(run)
        run, side = ([s[:2], s[2:]] if ok else []), 0
    if len(run) >= FACET_MIN_CORNERS + 2:
        runs.append(run)
    return runs


def collect(records, members, roles, symbol_kind, to_m, scale):
    """Every curved line big enough to matter, in metres. `scale`: metres per drawing unit."""
    faces = []
    for i in members:
        r = records[i]
        if r.text or r.kind in ("LINE", "HATCH") or not (r.segs or r.arc):
            continue
        if max(r.bbox[2] - r.bbox[0], r.bbox[3] - r.bbox[1]) * scale < 0.25:
            continue
        role = symbol_kind.get(i) or roles.get(r.layer, "ignore")
        symbol = symbol_kind.get(i)
        arc = None
        if r.kind == "CIRCLE":
            x, y = to_m(*r.center)
            rad = (r.bbox[2] - r.bbox[0]) / 2.0 * scale
            runs = [arc_points((x, y, rad, 360.0, x + rad, y, x + rad, y))]
        elif r.arc and r.kind in ("ARC", "ELLIPSE"):
            a = r.arc
            arc = (*to_m(a[0], a[1]), a[2] * scale, a[3], *to_m(a[4], a[5]), *to_m(a[6], a[7]))
            runs = [arc_points(arc)]
        else:
            runs = [run for c in (r.curves or ()) for run in _smooth_runs([to_m(*p) for p in c])]
            if not runs:
                runs = _facet_runs([(*to_m(s[0], s[1]), *to_m(s[2], s[3])) for s in r.segs])
        for pts in runs:
            if len(pts) < 2 or _length(pts) < 0.25:
                continue
            f = Face(pts, role, arc, symbol)
            if f.radius >= MIN_RADIUS and f.turn >= math.radians(4.0) and f.radius < 200.0:
                faces.append(f)
    return faces


# ── 2. two faces -> a wall ────────────────────────────────────────────────
def _tangents(pts):
    n = len(pts)
    out = [_unit(pts[max(0, k - 1)], pts[min(n - 1, k + 1)]) for k in range(n)]
    if n > 3:                                        # at the ends: carry on bending as the line does
        for k, a, b in ((0, 1, 2), (n - 1, n - 2, n - 3)):
            x, y = 2 * out[a][0] - out[b][0], 2 * out[a][1] - out[b][1]
            d = math.hypot(x, y) or 1.0
            out[k] = (x / d, y / d)
    return out


def _opposite(p, tan, face, tans):
    """Where the line across the wall from p meets `face`: (signed distance, sample index) or None."""
    nx, ny = -tan[1], tan[0]
    best = None
    pts = face.pts
    for k in range(len(pts) - 1):
        ax, ay, bx, by = *pts[k], *pts[k + 1]
        s1 = (ax - p[0]) * tan[0] + (ay - p[1]) * tan[1]
        s2 = (bx - p[0]) * tan[0] + (by - p[1]) * tan[1]
        slack = 0.04 if k in (0, len(pts) - 2) else 1e-3       # at the very end the line across just misses
        if s1 * s2 > 0 and min(abs(s1), abs(s2)) > slack:
            continue
        u = 0.5 if abs(s1 - s2) < 1e-9 else max(0.0, min(1.0, s1 / (s1 - s2)))
        d = (ax + (bx - ax) * u - p[0]) * nx + (ay + (by - ay) * u - p[1]) * ny
        if abs(d) > MAX_T or (best is not None and abs(d) >= abs(best[0])):
            continue
        if abs(tan[0] * tans[k][1] - tan[1] * tans[k][0]) <= PARALLEL:
            best = (d, k)
    return best


def _boxes_near(a, b, reach):
    ax, ay, bx, by = [p[0] for p in a.pts], [p[1] for p in a.pts], [p[0] for p in b.pts], [p[1] for p in b.pts]
    return (min(ax) - reach <= max(bx) and min(bx) - reach <= max(ax)
            and min(ay) - reach <= max(by) and min(by) - reach <= max(ay))


def find_curves(faces):
    """Pair the curved lines on wall layers. Returns the Bends; the faces remember what was used."""
    wall = sorted((f for f in faces if f.role == "wall" and not (f.closed and f.radius < 1.0)), key=lambda f: -f.length)
    total, kept = 0, []
    for f in wall:                                   # the longest first, should there be too many
        total += len(f.pts)
        if total > MAX_POINTS:
            break
        kept.append(f)
    tans = {id(f): _tangents(f.pts) for f in kept}
    bends = []
    for a in kept:
        near = [b for b in kept if b is not a and _boxes_near(a, b, MAX_T)]
        if a.door_like():                            # a swing: only a true twin makes it a wall
            near = [b for b in near if a.arc and b.arc and math.hypot(a.arc[0] - b.arc[0], a.arc[1] - b.arc[1]) < 0.05]
        if not near:
            continue
        hits = []
        for k, p in enumerate(a.pts):
            best = None
            if not a.used[k]:
                for b in near:
                    h = _opposite(p, tans[id(a)][k], b, tans[id(b)])
                    if h and MIN_T <= abs(h[0]) and not b.used[h[1]] and (best is None or abs(h[0]) < abs(best[0])):
                        best = (*h, b)
            hits.append(best)
        for lo, hi, d in _runs(hits, a):
            pts = []
            for k in range(lo, hi + 1):
                tx, ty = tans[id(a)][k]
                pts.append((a.pts[k][0] - ty * d / 2.0, a.pts[k][1] + tx * d / 2.0))
                a.used[k] = True
                if hits[k]:
                    j, b = hits[k][1], hits[k][2]
                    for m in range(max(0, j - 1), min(len(b.used), j + 3)):
                        b.used[m] = True
            bends.append(Bend(pts, abs(d)))
    return bends


def _runs(hits, face):
    """Stretches of a face whose opposite face stays evenly far away: [(first, last, distance)]."""
    out, k, n = [], 0, len(hits)
    while k < n:
        if hits[k] is None:
            k += 1
            continue
        lo = last = k
        ds = [hits[k][0]]
        k += 1
        while k < n:
            mid = sorted(ds)[len(ds) // 2]
            if hits[k] is not None and abs(hits[k][0] - mid) <= SAME_T:
                last = k
                ds.append(hits[k][0])
            elif _length(face.pts[last:k + 1]) > HOLE or face.used[k]:
                break
            k += 1
        k = last + 1
        if _length(face.pts[lo:last + 1]) >= MIN_LENGTH:
            out.append((lo, last, sorted(ds)[len(ds) // 2]))
    return out


def unused_segments(segs, faces, role="wall", tol=0.03):
    """Lines that are not part of a curve already used (they'd be read a second time)."""
    taken = [f for f in faces if f.role == role and any(f.used)]
    if not taken:
        return segs

    def covered(s):
        for f in taken:
            on = 0
            for u in (0.1, 0.5, 0.9):
                p = (s[0] + (s[2] - s[0]) * u, s[1] + (s[3] - s[1]) * u)
                k = min(range(len(f.pts)), key=lambda i: _dist(p, f.pts[i]))
                on += f.used[k] and _dist(p, f.pts[k]) <= STEP / 2 + tol
            if on == 3:
                return True
        return False

    return [s for s in segs if _dist(s[:2], s[2:]) > FACET_MAX * 2 or not covered(s)]


def unused_arcs(arcs, faces):
    taken = {f.arc for f in faces if f.arc and any(f.used)}
    return [a for a in arcs if tuple(a[:8]) not in taken]


# ── 3-5. joining things up ────────────────────────────────────────────────
class End:
    """One end of a wall: where it is, which way the wall was going, how thick it is."""
    __slots__ = ("p", "out", "t", "owner", "k")

    def __init__(self, p, out, t, owner, k):
        self.p, self.out, self.t, self.owner, self.k = p, out, t, owner, k      # owner: Bend, or a straight wall's index


def _ends(walls, bends):
    out = []
    for i, w in enumerate(walls):
        a, b = (w[0], w[1]), (w[2], w[3])
        out += [End(a, _unit(b, a), w[4], i, 0), End(b, _unit(a, b), w[4], i, 1)]
    for b in bends:
        if _dist(b.pts[0], b.pts[-1]) > 0.02:
            j = min(3, len(b.pts) - 1)
            out += [End(b.pts[0], _unit(b.pts[j], b.pts[0]), b.t, b, 0),
                    End(b.pts[-1], _unit(b.pts[-1 - j], b.pts[-1]), b.t, b, 1)]
    return out


def _open_ends(walls, bends):
    """The ends where a wall really stops: not where it carries on as the next wall."""
    ends = _ends(walls, bends)
    return [e for e in ends if not any(
        o.owner is not e.owner and _dist(e.p, o.p) <= 0.12 and e.out[0] * o.out[0] + e.out[1] * o.out[1] < -0.8
        for o in ends)]


def _between(face_pts, ends, slack=0.12, max_turn=30.0):
    """The two wall ends a curved line runs between, leaving each in the direction the wall was
    going: (End at its start, End at its finish), or None."""
    found = []
    j = min(3, len(face_pts) - 1)
    for p, q in ((face_pts[0], face_pts[j]), (face_pts[-1], face_pts[-1 - j])):
        d = _unit(p, q)
        best = None
        for e in ends:
            off = _dist(p, e.p)
            if off <= e.t / 2.0 + slack and d[0] * e.out[0] + d[1] * e.out[1] >= math.cos(math.radians(max_turn)):
                if best is None or off < best[0]:
                    best = (off, e)
        if best is None:
            return None
        found.append(best[1])
    a, b = found
    return None if a is b or (a.owner is b.owner and not isinstance(a.owner, Bend)) else (a, b)


def _bent_to(pts, start, end):
    """A curve moved so that it begins and finishes exactly at two points. The move follows the
    curve: a line drawn along the outer face ends up in the middle of the wall all the way round."""
    n = len(pts) - 1
    tans = _tangents(pts)

    def local(k, p):                                 # the move at one end: along the curve, across it
        dx, dy, (tx, ty) = p[0] - pts[k][0], p[1] - pts[k][1], tans[k]
        return dx * tx + dy * ty, dy * tx - dx * ty

    (a0, c0), (a1, c1) = local(0, start), local(n, end)
    out = []
    for k, ((x, y), (tx, ty)) in enumerate(zip(pts, tans)):
        a, c = a0 + (a1 - a0) * k / n, c0 + (c1 - c0) * k / n
        out.append((x + tx * a - ty * c, y + ty * a + tx * c))
    return out


def drop_loose(bends, walls):
    """Folds of a bedspread, pillows, a car's bonnet: two curved lines evenly apart, like a little curved wall. Short
    curves that carry on in one another (with windows or doors between) count as one; those that stay shorter than
    LOOSE_MAX are kept only when they run from wall to wall."""
    ends = [_ends([], [b]) for b in bends]
    group = list(range(len(bends)))

    def root(i):
        while group[i] != i:
            i = group[i]
        return i

    def carries_on(e, o):
        gap = _dist(e.p, o.p)
        if gap > WINDOW_GAP[1] / 2 or e.out[0] * o.out[0] + e.out[1] * o.out[1] > -0.5:
            return False
        return gap < 0.1 or min((o.p[0] - e.p[0]) * e.out[0] + (o.p[1] - e.p[1]) * e.out[1],
                                (e.p[0] - o.p[0]) * o.out[0] + (e.p[1] - o.p[1]) * o.out[1]) > 0.8 * gap

    for i in range(len(bends)):
        for j in range(i):
            if any(carries_on(e, o) for e in ends[i] for o in ends[j]):
                group[root(i)] = root(j)
    long_walls = [w for w in walls if math.hypot(w[2] - w[0], w[3] - w[1]) >= 1.5]
    drop = set()
    for g in {root(i) for i in range(len(bends))}:
        ids = [i for i in range(len(bends)) if root(i) == g]
        if sum(_length(bends[i].pts) for i in ids) >= LOOSE_MAX:
            continue
        met = sum(any(_seg_dist(e.p, w) <= w[4] / 2.0 + 0.1 for w in long_walls) for i in ids for e in ends[i])
        if met < 2:
            drop.update(ids)
    return [b for i, b in enumerate(bends) if i not in drop]


def add_single(bends, walls, faces, single_line):
    """A lone curved line on a wall layer that runs from one wall end to another is a wall drawn as
    one line. Door swings and rounded corners are too small to be mistaken for one."""
    ends = _open_ends(walls, bends)
    added = []
    for f in faces:
        if f.role != "wall" or f.symbol or f.closed or sum(f.used) > 0.2 * len(f.used) or f.door_like():
            continue
        if f.radius < (0.8 if single_line else 1.4) or f.length < 0.8:
            continue
        pair = _between(f.pts, ends)
        if pair:
            added.append(Bend(_bent_to(f.pts, pair[0].p, pair[1].p), max(pair[0].t, pair[1].t)))
            f.used = [True] * len(f.pts)
    return bends + added


def connect(bends, walls, extend):
    """Close the small gap where a wall runs into a curve or a curve into a wall. `extend`:
    walls.extend_to_junctions, which moves wall ends onto the centre line they run into."""
    if not bends:
        return walls
    for b in bends:                                  # a curve that carries on as a straight wall (or curve)
        for e in [x for x in _ends([], [b])]:
            for o in _ends(walls, [c for c in bends if c is not b]):
                gap = _dist(e.p, o.p)
                if 1e-6 < gap <= HOLE and e.out[0] * o.out[0] + e.out[1] * o.out[1] < -0.9:
                    side = abs((o.p[0] - e.p[0]) * -e.out[1] + (o.p[1] - e.p[1]) * e.out[0])
                    if side <= 0.06:
                        b.pts = [o.p] + b.pts[1:] if e.k == 0 else b.pts[:-1] + [o.p]
                        break
    flat = [(p, b) for b in bends for p in _flat(b)]
    moved = extend(list(walls) + [p for p, _ in flat])
    out = []
    for w, m in zip(walls, moved):                   # straight walls: only ends that now reach a curve
        w = list(w)
        for i in (0, 2):
            if (m[i], m[i + 1]) != (w[i], w[i + 1]) and any(_seg_dist((m[i], m[i + 1]), p) < 0.02 for p, _ in flat):
                w[i], w[i + 1] = m[i], m[i + 1]
        out.append(tuple(w))
    n = len(walls)
    for b in bends:                                  # curves: their two ends only
        own = [m for (_, o), m in zip(flat, moved[n:]) if o is b]
        if _dist(b.pts[0], b.pts[-1]) > 0.02:
            first, last = (own[0][0], own[0][1]), (own[-1][2], own[-1][3])
            if _dist(first, b.pts[0]) > 1e-6:
                b.pts = [first] + b.pts
            if _dist(last, b.pts[-1]) > 1e-6:
                b.pts = b.pts + [last]
    return out


def _seg_dist(p, w):
    dx, dy = w[2] - w[0], w[3] - w[1]
    l2 = dx * dx + dy * dy
    u = max(0.0, min(1.0, ((p[0] - w[0]) * dx + (p[1] - w[1]) * dy) / l2)) if l2 else 0.0
    return math.hypot(p[0] - (w[0] + u * dx), p[1] - (w[1] + u * dy))


def _joined(faces):
    """Glass drawn in several panes end to end becomes one line."""
    chains = [(list(f.pts), f) for f in faces]
    changed = True
    while changed:
        changed = False
        for i in range(len(chains)):
            for j in range(i + 1, len(chains)):
                a, b = chains[i][0], chains[j][0]
                for p, q in ((a, b), (a, b[::-1]), (a[::-1], b), (a[::-1], b[::-1])):
                    if _dist(p[-1], q[0]) <= 0.08:
                        u, v = _unit(p[-3], p[-1]), _unit(q[0], q[2])
                        if u[0] * v[0] + u[1] * v[1] > 0.94:
                            chains[i] = (p + q, chains[i][1] if chains[i][1].role == "window" else chains[j][1])
                            del chains[j]
                            changed = True
                            break
                if changed:
                    break
            if changed:
                break
    return chains


def _along(pts):
    out = [0.0]
    for p, q in zip(pts, pts[1:]):
        out.append(out[-1] + _dist(p, q))
    return out


def _part(pts, at, lo, hi):
    """The stretch of a curve between two positions along it."""
    def point(s):
        k = next((i for i in range(1, len(at) - 1) if at[i] >= s), len(at) - 1)
        u = max(0.0, min(1.0, (s - at[k - 1]) / ((at[k] - at[k - 1]) or 1e-9)))
        return pts[k - 1][0] + (pts[k][0] - pts[k - 1][0]) * u, pts[k - 1][1] + (pts[k][1] - pts[k - 1][1]) * u
    return [point(lo)] + [p for p, s in zip(pts, at) if lo + 1e-6 < s < hi - 1e-6] + [point(hi)]


def _spot(p, bend, at):
    """Where a point is on a curved wall: (distance from its centre line, position along it)."""
    k = min(range(len(bend.pts)), key=lambda i: _dist(p, bend.pts[i]))
    return _dist(p, bend.pts[k]), at[k]


def cut_openings(bends, walls, faces, swings):
    """Doors and windows drawn on a curved wall whose lines run on underneath them. The wall is cut
    there. `swings`: door arcs, with a ninth value telling which end is the open leaf when known.
    Returns (bends, panels, taken swings)."""
    out, panels, taken = [], [], []
    for b in bends:
        at, spans = _along(b.pts), []
        reach = b.t / 2.0 + 0.2
        for s in swings:
            if not (60.0 <= s[3] <= 105.0 and 0.5 <= s[2] <= 1.35) or s[:8] in taken or _length(b.pts) < 0.8 * s[2]:
                continue
            d, h = _spot(s[:2], b, at)
            if d > reach:
                continue
            tips = [(s[4], s[5]), (s[6], s[7])]
            on = [_spot(p, b, at) for p in tips]
            shut = min((0, 1), key=lambda i: on[i][0])
            leaf = tips[1 - shut]
            if on[shut][0] > reach or on[1 - shut][0] < 0.4 or (len(s) > 8 and s[8] == shut):
                continue                             # the leaf rests on the curve: a door in another wall
            if not 0.75 * s[2] <= abs(on[shut][1] - h) <= 1.3 * s[2]:
                continue
            if any(_seg_dist(leaf, w) <= w[4] / 2.0 + 0.15 and _seg_dist(s[:2], w) <= w[4] / 2.0 + 0.3 for w in walls):
                continue                             # it could as well close along that straight wall
            spans.append([min(h, on[shut][1]), max(h, on[shut][1]), "door", [(h, on[shut][1], leaf)], True, 0])
            taken.append(s[:8])
        spans.sort(key=lambda x: x[:2])
        for i in range(len(spans) - 1, 0, -1):       # two leaves that meet: one double door
            a, c = spans[i - 1], spans[i]
            if abs(c[0] - a[1]) < 0.15 and a[3][0][0] < a[3][0][1] and c[3][0][0] > c[3][0][1]:
                a[1], a[3] = c[1], a[3] + c[3]
                del spans[i]

        glass = {}
        for f in faces:
            if f.role == "wall" or f.closed or f.door_like() or f.length < WINDOW_GAP[0] or any(f.used):
                continue
            lo, mid, hi = (_spot(f.pts[k], b, at) for k in (0, len(f.pts) // 2, -1))
            if max(lo[0], mid[0], hi[0]) > b.t / 2.0 - 0.015:
                continue                             # outside the wall, or drawn over the wall's own faces
            lo, hi = sorted((lo[1], hi[1]))
            if hi - lo < WINDOW_GAP[0] or (f.role != "window" and hi - lo > 0.9 * at[-1]):
                continue                             # a line all along the wall: its middle, plaster, insulation
            key = next((k for k in glass if abs(k[0] - lo) < 0.15 and abs(k[1] - hi) < 0.15), (lo, hi))
            glass.setdefault(key, []).append(f)
        for (lo, hi), lines in glass.items():
            known = any(f.role == "window" for f in lines)
            if (len(lines) >= 2 or known) and not any(lo < s[1] and hi > s[0] for s in spans):
                spans.append([lo, hi, "window", None, known or len(lines) >= 3, len(lines)])
                for f in lines:
                    f.used = [True] * len(f.pts)

        done = 0.0
        for lo, hi, kind, leaves, sure, lines in sorted(spans, key=lambda x: x[:2]):
            if lo < done - 0.05:
                continue
            if lo - done > 0.05:
                out.append(Bend(_part(b.pts, at, done, lo), b.t))
            pts = _part(b.pts, at, lo, hi)
            panel = {"type": kind, "pts": pts, "t": b.t, "sure": sure, "lines": lines}
            if kind == "door":
                h, o = (pts[0], pts[-1]) if leaves[0][0] <= leaves[0][1] else (pts[-1], pts[0])
                panel.update(pts=[h, o], chord=(*h, *o), leaf_end=leaves[0][2], leaves=len(leaves))
            panels.append(panel)
            done = hi
        if not spans:
            out.append(b)
        elif at[-1] - done > 0.05:
            out.append(Bend(_part(b.pts, at, done, at[-1]), b.t))
    return out, panels, taken


def fill_gaps(bends, walls, faces, swings):
    """Windows and doors in curved walls. `swings`: the drawing's door arcs (metres).
    Returns (panels, taken swings): a panel is {"pts", "t", "opening" fields}."""
    ends = _open_ends(walls, bends)
    panels, taken, busy = [], [], set()

    # Doors: a swing hinged at one side of a gap next to a curve, as wide as the gap.
    curved = [e for e in ends if isinstance(e.owner, Bend)]
    for a in curved:
        for b in ends:
            gap = _dist(a.p, b.p)
            if b is a or id(a) in busy or id(b) in busy or not DOOR_GAP[0] <= gap <= DOOR_GAP[1]:
                continue
            to_b = _unit(a.p, b.p)
            if a.out[0] * to_b[0] + a.out[1] * to_b[1] < 0.8 or b.out[0] * to_b[0] + b.out[1] * to_b[1] > -0.8:
                continue                             # the two ends don't face each other
            leaves = []
            for s in swings:
                if not 50.0 <= s[3] <= 110.0 or s in taken:
                    continue
                for h, o in ((a, b), (b, a)):
                    if _dist(s[:2], h.p) <= h.t / 2.0 + 0.2 and _dist(s[:2], h.p) < _dist(s[:2], o.p):
                        leaves.append((s, h, o))
            one = [x for x in leaves if abs(x[0][2] - gap) <= 0.25 * gap]
            two = [x for x in leaves if abs(x[0][2] - gap / 2.0) <= 0.2 * gap]
            use = one[:1] or (two[:2] if len(two) >= 2 and two[0][1] is not two[1][1] else [])
            if not use:
                continue
            s, h, o = use[0]
            tips = ((s[4], s[5]), (s[6], s[7]))
            tip = max(tips, key=lambda p: _dist(p, o.p))
            panels.append({"type": "door", "pts": [h.p, o.p], "t": max(a.t, b.t), "lines": 0,
                           "chord": (*h.p, *o.p), "leaf_end": tip, "leaves": len(use)})
            taken += [x[0] for x in use]
            busy.update((id(a), id(b)))

    # Windows: two or more curved lines running from one wall end to the other.
    glass = [f for f in faces if f.role != "wall" and not f.closed and not any(f.used)
             and (f.role == "window" or not f.door_like()
                  and any(_dist(q, e.p) <= e.t / 2.0 + 0.6 for q in (f.pts[0], f.pts[-1]) for e in ends))]
    gaps = {}
    for pts, f in _joined(glass[:400]):
        pair = _between(pts, ends)
        if pair is None or id(pair[0]) in busy or id(pair[1]) in busy:
            continue
        if not WINDOW_GAP[0] <= _dist(pair[0].p, pair[1].p) <= WINDOW_GAP[1]:
            continue
        a, b = pair
        if id(a) > id(b):
            a, b, pts = b, a, pts[::-1]
        gaps.setdefault((id(a), id(b)), []).append((_dist(pts[0], a.p), pts, f, a, b))
    for lines in gaps.values():
        lines.sort(key=lambda x: x[0])
        a, b = lines[0][3], lines[0][4]
        mids = []
        for _, pts, _, _, _ in lines:                # the same line drawn twice counts once
            m = pts[len(pts) // 2]
            if all(_dist(m, q) > 0.01 for q in mids):
                mids.append(m)
        if len(mids) < 2 and not any(f.role == "window" for _, _, f, _, _ in lines):
            continue
        panels.append({"type": "window", "pts": _bent_to(lines[0][1], a.p, b.p), "t": max(a.t, b.t),
                       "lines": len(mids), "sure": len(mids) >= 3 or any(f.role == "window" for _, _, f, _, _ in lines)})
        for _, _, f, _, _ in lines:
            f.used = [True] * len(f.pts)
    return panels, taken


def on_panel(points, panels):
    """True if a window symbol sits on a curved window already placed."""
    x, y = sum(p[0] for p in points) / max(1, len(points)), sum(p[1] for p in points) / max(1, len(points))
    return bool(points) and any(p["type"] == "window" and min(_dist((x, y), q) for q in p["pts"]) < 0.35 for p in panels)


# ── 6. straight pieces for the rest of the app ────────────────────────────
def _split(pts, max_turn, max_sag):
    """A curve as the fewest straight pieces that stay close to it, each turning equally."""
    turns = [0.0] + [abs(t) for t in _turns(pts)] + [0.0]
    total, length = sum(turns), _length(pts)
    n = max(1, math.ceil(total / max_turn - 1e-6), math.ceil(math.sqrt(length * total / (8 * max_sag)) - 1e-6))
    if n == 1 or total < 1e-6:
        return [pts[0], pts[-1]]
    # equal shares of the bend; the small share of length keeps straight stretches from collapsing
    cost = [0.0]
    for k in range(1, len(pts)):
        cost.append(cost[-1] + (turns[k - 1] + turns[k]) / 2.0 / total + 0.05 * _dist(pts[k - 1], pts[k]) / length)
    out, k = [pts[0]], 0
    for i in range(1, n):
        want = cost[-1] * i / n
        while cost[k + 1] < want:
            k += 1
        u = (want - cost[k]) / ((cost[k + 1] - cost[k]) or 1e-9)
        out.append((pts[k][0] + (pts[k + 1][0] - pts[k][0]) * u, pts[k][1] + (pts[k + 1][1] - pts[k][1]) * u))
    return out + [pts[-1]]


def _flat(bend):
    pts = _split(bend.pts, PIECE_TURN, PIECE_SAG)
    return [(*p, *q, bend.t) for p, q in zip(pts, pts[1:]) if _dist(p, q) > 0.02]


def pieces(bends, panels):
    """Returns (walls, curve number of each wall, openings)."""
    walls, tags, openings = [], [], []
    for n, b in enumerate(bends):
        for w in _flat(b):
            walls.append(w)
            tags.append(n)
    for n, p in enumerate(panels, len(bends)):
        pts = _split(p["pts"], PANEL_TURN, PANEL_SAG)
        for a, b in zip(pts, pts[1:]):
            walls.append((*a, *b, p["t"]))
            tags.append(n)
            o = {"type": p["type"], "x": (a[0] + b[0]) / 2.0, "y": (a[1] + b[1]) / 2.0, "width": _dist(a, b)}
            if p["type"] == "door":
                o.update(chord=p["chord"], leaf_end=p["leaf_end"], leaves=p["leaves"], curved={"sure": True})
            else:
                o["curved"] = {"sure": p["sure"], "lines": p["lines"]}
            openings.append(o)
    return walls, tags, openings


def score(o):
    """Confidence of an opening found here (there are too few labelled ones to measure it as
    confidence.py does): sure with three glass lines, a window layer, or a door swing that fits."""
    if o["curved"]["sure"]:
        return {"confidence": 0.95, "confidence_level": "high", "reasons": []}
    return {"confidence": 0.7, "confidence_level": "medium",
            "reasons": [f"curved window read from only {o['curved']['lines']} lines between two walls"]}
