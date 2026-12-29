"""Which spaces are rooms, once the walls and the lines across open doorways are drawn. Raster, Y down.

Closing doorways (rooms.seal_gaps) cuts the plan into more pieces than it has rooms: a line is drawn from
almost every wall end, whether a doorway is there or not. Here the pieces are put back together:

  1. a piece too small for a room belongs to the space it opens to
  2. a piece open to the outside on two sides, without a door, is the outside (a passage between two buildings)
  3. an unnamed piece joins its neighbour when the opening is as wide as the piece itself: nothing narrows
     between them, so it is the same space (the entrance bay of a bedroom, the corner of a hall)

A passage keeps its own space beside an open living area, and two different printed names never end up in
one room because of this. Rooms with a printed name but no walls around them (terrace, balcony, parking)
are found by `outlined_room`: the area the drawing's own lines close around the name.
"""
import cv2
import numpy as np

SAME_WIDTH = 0.8          # an opening this share of a space's own width doesn't narrow it
PASSAGE = 1.5             # longer than this many times its opening: a passage, not a bay
PASSAGE_MAX_M = 2.2       # and no wider than this
MIN_SIDE_PX = 4           # shorter contacts are a corner touching, not an opening
PRIVATE = {"bedroom", "bath", "storage", "office", "closet", "pooja"}
OUTLINED_M2 = (1.5, 150.0)


class Piece:
    def __init__(self, area, box, outside):
        self.area, self.box, self.outside = area, box, outside
        self.names, self.doors = [], 0

    def across(self, horizontal):
        """Width of the space measured along an opening that runs horizontally / vertically (px)."""
        return self.box[2] - self.box[0] if horizontal else self.box[3] - self.box[1]

    def add(self, o):
        self.area += o.area
        self.box = (min(self.box[0], o.box[0]), min(self.box[1], o.box[1]),
                    max(self.box[2], o.box[2]), max(self.box[3], o.box[3]))
        self.names, self.doors = self.names + o.names, self.doors + o.doors


def boxes(labels):
    """{number: (rows, columns)} of every space, as slices. Working inside a space's own box instead of on the
    whole picture gives the same answer; on a 100 m building with 80 rooms it saves most of a minute."""
    n = int(labels.max()) + 1
    lo, hi = np.full((n, 2), max(labels.shape)), np.full((n, 2), -1)
    for axis, lines in ((0, labels), (1, labels.T)):       # row by row, then column by column
        for i, line in enumerate(lines):
            here = np.flatnonzero(np.bincount(line, minlength=n))
            lo[here, axis] = np.minimum(lo[here, axis], i)
            hi[here, axis] = i
    return {k: (slice(lo[k, 0], hi[k, 0] + 1), slice(lo[k, 1], hi[k, 1] + 1)) for k in range(1, n) if hi[k, 0] >= 0}


def _contacts(labels, seams):
    """-> ({(a, b): [(length, horizontal, seam id)]}: the spaces that face each other across a seam,
    the seams' own numbering, {seam: spaces it touches}, {seam: its box})."""
    H, W = labels.shape
    n, comp, stats, _ = cv2.connectedComponentsWithStats(seams.astype(np.uint8), connectivity=8)
    out, touching, where = {}, {}, {}
    for s in range(1, n):
        x, y, w, h, _ = (int(v) for v in stats[s])
        where[s] = (slice(y, y + h), slice(x, x + w))
        x0, y0, x1, y1 = max(0, x - 2), max(0, y - 2), min(W, x + w + 2), min(H, y + h + 2)
        here = (comp[y0:y1, x0:x1] == s).astype(np.uint8)
        ring = cv2.dilate(here, np.ones((3, 3), np.uint8)).astype(bool) & ~here.astype(bool)
        lab = labels[y0:y1, x0:x1]
        sides = {}
        for k in np.unique(lab[ring]):
            if k:
                ys, xs = np.nonzero(ring & (lab == k))
                sides[int(k)] = (np.ptp(xs) + 1, np.ptp(ys) + 1)
        touching[s] = set(sides)
        ks = sorted(sides)
        for i, a in enumerate(ks):
            for b in ks[i + 1:]:
                horizontal = sides[a][0] + sides[b][0] >= sides[a][1] + sides[b][1]
                length = min(sides[a][not horizontal], sides[b][not horizontal])
                if length >= MIN_SIDE_PX:
                    out.setdefault((a, b), []).append((int(length), bool(horizontal), s))
    return out, comp, touching, where


def join_pieces(labels, stats, seams, names, door_points, res, min_room_m2):
    """labels/stats: connected pieces with every doorway closed; seams: the pixels only the closing lines
    fill; names: [(x, y, type)] of printed room names; door_points: a list of (x, y) per door.
    -> labels with joined pieces (and the seams inside them) sharing a number; outside pieces are 0."""
    H, W = labels.shape
    P = {}
    for k in range(1, len(stats)):
        x, y, w, h, area = (int(v) for v in stats[k])
        P[k] = Piece(area, (x, y, x + w, y + h), x == 0 or y == 0 or x + w >= W or y + h >= H)
    for x, y, kind in names:
        if labels[y, x]:
            P[labels[y, x]].names.append(kind)
    for pts in door_points:
        for k in {int(labels[y, x]) for x, y in pts if 0 <= x < W and 0 <= y < H} - {0}:
            P[k].doors += 1
    links, comp, touching, where = _contacts(labels, seams)
    parent = {k: k for k in P}

    def root(k):
        while parent[k] != k:
            k = parent[k]
        return k

    def facing(k):
        """{neighbour: its openings to k}, with joined pieces counted as one."""
        found = {}
        for (a, b), ls in links.items():
            ra, rb = root(a), root(b)
            if ra != rb and k in (ra, rb):
                found.setdefault(rb if ra == k else ra, []).extend(ls)
        return found

    def join(k, into):
        P[into].add(P[k])
        parent[k] = into

    min_px = min_room_m2 * res * res
    changed = True
    while changed:
        changed = False
        for k in sorted((k for k in P if root(k) == k and not P[k].outside), key=lambda k: P[k].area):
            p, near = P[k], facing(k)
            inside = {j: ls for j, ls in near.items() if not P[j].outside}
            out_ways = {s for j, ls in near.items() if P[j].outside for _, _, s in ls}
            if p.area < min_px and not p.names:
                if inside:
                    join(k, max(inside, key=lambda j: max(l[0] for l in inside[j])))
                    changed = True
                    break
                continue
            if len(out_ways) >= 2 and not p.doors and not p.names:
                p.outside = changed = True
                break
            best = None
            for j, ls in inside.items():
                loose = k if not p.names else j            # the one without a name is asked
                near_loose = len(inside) if loose == k else sum(not P[i].outside for i in facing(j))
                if not _same_space(P[loose], P[j if loose == k else k], ls, near_loose, res):
                    continue
                size = max(l[0] for l in ls)
                if best is None or size > best[0]:
                    best = (size, j)
            if best:
                join(k, best[1])
                changed = True
                break
    out = np.zeros(max(P, default=0) + 1, labels.dtype)
    for k in P:
        out[k] = 0 if P[root(k)].outside else root(k)
    joined = out[labels]
    for s, around in touching.items():                     # a seam inside one room is floor again
        roots = {root(k) for k in around}
        if len(roots) == 1 and len(around) > 1:
            joined[where[s]][comp[where[s]] == s] = out[next(iter(around))]
    top = int(joined.max())
    for k, box in boxes(joined).items():                   # joined on paper, but a wall end still parts them
        n, part, st, _ = cv2.connectedComponentsWithStats((joined[box] == k).astype(np.uint8), connectivity=4)
        for i in sorted(range(1, n), key=lambda i: -st[i, 4])[1:]:
            top += int(st[i, 4] >= min_px)
            joined[box][part == i] = top if st[i, 4] >= min_px else 0
    return joined


def _same_space(p, q, openings, neighbours, res):
    """Is the unnamed piece p part of q? Only when the opening is as wide as one of the two."""
    if p.names:
        return False
    length, horizontal, _ = max(openings)
    if length < SAME_WIDTH * min(p.across(horizontal), q.across(horizontal)):
        return False
    if q.names and set(q.names) <= PRIVATE:
        return neighbours == 1
    long_way = p.across(not horizontal)
    return not (long_way >= PASSAGE * length and length <= PASSAGE_MAX_M * res)


def outlined_room(blocked, taken, x, y, res):
    """The area the drawing's lines close around (x, y), as a mask, or None: it runs off the drawing, has an
    unlikely size, or goes around rooms that are already there. blocked: walls, closing lines and every other
    line; taken: the rooms found so far."""
    H, W = blocked.shape
    if not (0 <= x < W and 0 <= y < H) or blocked[y, x] or taken[y, x]:
        return None
    img, mask = blocked.copy(), np.zeros((H + 2, W + 2), np.uint8)
    cv2.floodFill(img, mask, (x, y), 128, flags=4)
    area = (img == 128).astype(np.uint8)
    if area[0].any() or area[-1].any() or area[:, 0].any() or area[:, -1].any():
        return None
    cnts, _ = cv2.findContours(area, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    room = np.zeros((H, W), np.uint8)
    cv2.drawContours(room, cnts, -1, 1, -1)                # furniture standing in it is floor too
    if (room & taken).any() or not OUTLINED_M2[0] <= room.sum() / res ** 2 <= OUTLINED_M2[1]:
        return None
    return room
