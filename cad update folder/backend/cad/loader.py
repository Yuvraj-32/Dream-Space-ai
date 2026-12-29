"""Read a DXF with ezdxf and flatten it into lightweight records.

Each record carries only what later stages need (effective layer, entity type,
2D bbox, line segments, text, arc info), so layers/clusters/thumbnails never
walk the ezdxf document again. Block references (INSERT) are expanded
recursively: content drawn on layer "0" inside a block inherits the INSERT's
layer, which is how AutoCAD itself displays it.
"""
import logging
import math

# ezdxf logs a warning per unsupported sub-object (e.g. "copy process ignored
# FIELD") while expanding blocks — thousands of lines, none actionable here.
logging.getLogger("ezdxf").setLevel(logging.ERROR)

MAX_RECORDS = 600_000
MAX_BLOCK_DEPTH = 4

_UNIT_M = {1: 0.0254, 2: 0.3048, 4: 0.001, 5: 0.01, 6: 1.0, 7: 1000.0, 10: 0.9144, 14: 0.1}
_UNIT_NAME = {1: "in", 2: "ft", 4: "mm", 5: "cm", 6: "m", 7: "km", 10: "yd", 14: "dm"}
NAME_TO_M = {"mm": 0.001, "cm": 0.01, "m": 1.0, "in": 0.0254, "ft": 0.3048}

_PATH_KINDS = {"LWPOLYLINE", "POLYLINE", "ARC", "CIRCLE", "ELLIPSE", "SPLINE"}


class Rec:
    __slots__ = ("layer", "kind", "block", "bbox", "segs", "text", "arc", "top", "middle", "curves")

    def __init__(self, layer, kind, block, bbox, segs=None, text=None, arc=None, top=-1, middle=None, curves=None):
        self.layer, self.kind, self.block, self.bbox = layer, kind, block, bbox
        self.segs, self.text, self.arc, self.top = segs, text, arc, top
        self.middle = middle                     # of a text: about where its middle is printed
        self.curves = curves                     # curved parts of a polyline, spline or oval: rows of close points

    @property
    def center(self):
        b = self.bbox
        return ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)


def load_doc(dxf_path):
    """Normal reader first (~2x faster); the tolerant `recover` reader only if
    the DXF is malformed (possible with converter output)."""
    import ezdxf
    from ezdxf import recover
    try:
        return ezdxf.readfile(dxf_path), {"reader": "standard", "audit_errors": 0, "audit_fixes": 0}
    except Exception:
        doc, auditor = recover.readfile(dxf_path)
        return doc, {"reader": "recover", "audit_errors": len(auditor.errors),
                     "audit_fixes": len(auditor.fixes)}


def header_units(doc):
    """(code, name, metres_per_unit) from $INSUNITS; name is None if unitless/unknown."""
    code = int(doc.header.get("$INSUNITS", 0) or 0)
    return code, _UNIT_NAME.get(code), _UNIT_M.get(code)


def _bbox_of_points(pts):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def _segments_from_points(pts, closed=False):
    segs = [(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1]) for i in range(len(pts) - 1)]
    if closed and len(pts) > 2:
        segs.append((pts[-1][0], pts[-1][1], pts[0][0], pts[0][1]))
    return segs


def _fast_bbox(e):
    from ezdxf import bbox as ezbbox
    try:
        box = ezbbox.extents([e], fast=True)
    except Exception:
        return None
    if not box.has_data:
        return None
    return (box.extmin.x, box.extmin.y, box.extmax.x, box.extmax.y)


def _bulge_arc(e):
    """Door swings are often a polyline with one curved ("bulge") segment rather
    than an ARC (Big House sample). Return the most door-like curved segment as
    an arc tuple (cx, cy, r, sweep, sx, sy, ex, ey) in world coords, or None."""
    from ezdxf.math import Vec2, bulge_to_arc
    try:
        pts = list(e.get_points("xyb"))
    except Exception:
        return None
    if e.closed and pts:
        pts = pts + [pts[0]]
    ocs = e.ocs()
    best = None
    for (x1, y1, b), (x2, y2, _) in zip(pts, pts[1:]):
        if abs(b) < 1e-6:
            continue
        sweep = math.degrees(4.0 * math.atan(abs(b)))
        center, _, _, radius = bulge_to_arc(Vec2(x1, y1), Vec2(x2, y2), b)
        c = ocs.to_wcs((center.x, center.y, 0))
        s = ocs.to_wcs((x1, y1, 0))
        t = ocs.to_wcs((x2, y2, 0))
        cand = (c.x, c.y, float(radius), sweep, s.x, s.y, t.x, t.y)
        if best is None or abs(sweep - 90.0) < abs(best[3] - 90.0):
            best = cand
    return best


def _ellipse_arc(e):
    """Some CAD tools draw door swings as ELLIPSE entities (AR_261009). A circular one
    (minor/major ratio ~1) is an arc: return (cx, cy, r, sweep, sx, sy, ex, ey) in WCS."""
    try:
        if abs(e.dxf.ratio - 1.0) > 0.02:
            return None
        sweep = math.degrees((e.dxf.end_param - e.dxf.start_param) % (2 * math.pi))
        if sweep < 1.0 or sweep > 359.0:
            return None          # a full ellipse is a circle, not a swing
        c = e.dxf.center
        sp, ep = e.start_point, e.end_point
        return (c.x, c.y, float(e.dxf.major_axis.magnitude), sweep, sp.x, sp.y, ep.x, ep.y)
    except Exception:
        return None


LETTER_WIDTH = 0.8        # of the text height, about, for CAD fonts


def _text_middle(e, kind, text):
    """Middle of a text from its alignment, height and length; None if it can't be told."""
    try:
        if kind == "TEXT":
            h, w = e.dxf.height, len(text) * e.dxf.height * LETTER_WIDTH * e.dxf.get("width", 1.0)
            turn, col, row = math.radians(e.dxf.get("rotation", 0.0)), e.dxf.get("halign", 0), e.dxf.get("valign", 0)
            at = e.dxf.insert if col == row == 0 or not e.dxf.hasattr("align_point") else e.dxf.align_point
            if col in (3, 5):                                  # fitted between two points
                at = e.dxf.insert
            right = {1: 0.0, 2: -0.5, 4: 0.0}.get(col, 0.5) * w
            up = 0.0 if col == 4 else {2: 0.0, 3: -0.5}.get(row, 0.5) * h
        else:
            h, lines = e.dxf.char_height, [l for l in e.plain_text().split("\n") if l.strip()] or [text]
            w, tall = max(map(len, lines)) * h * LETTER_WIDTH, len(lines) * h * 1.5
            if e.dxf.get("width", 0.0) > 0:                    # longer lines wrap at the column's edge
                w = min(w, e.dxf.width)
            turn, at, place = math.radians(e.get_rotation()), e.dxf.insert, e.dxf.get("attachment_point", 1) - 1
            right, up = (0.5 - 0.5 * (place % 3)) * w, (-0.5 + 0.5 * (place // 3)) * tall
        c, s = math.cos(turn), math.sin(turn)
        return at.x + right * c - up * s, at.y + right * s + up * c
    except Exception:
        return None


def _curved_parts(path, tol):
    """The curved stretches of a path as rows of points `tol` from the true curve; big ones only."""
    from ezdxf.path import Command, Path

    out, run, at = [], None, path.start
    for cmd in path.commands():
        if cmd.type in (Command.CURVE3_TO, Command.CURVE4_TO):
            if run is None:
                run = Path(at)
            if cmd.type == Command.CURVE4_TO:
                run.curve4_to(cmd.end, cmd.ctrl1, cmd.ctrl2)
            else:
                run.curve3_to(cmd.end, cmd.ctrl)
        elif run is not None:
            out.append(run)
            run = None
        at = cmd.end
    if run is not None:
        out.append(run)
    rows = [[(v.x, v.y) for v in p.flattening(tol)] for p in out]
    return [r for r in rows if max(b - a for a, b in zip(*[(f(p[0] for p in r), f(p[1] for p in r)) for f in (min, max)]))
            >= 100 * tol] or None


def _record_for(e, layer, block, top, flat_tol):
    """One flattened record for a non-INSERT entity, or None to skip."""
    from ezdxf import path as ezpath

    kind = e.dxftype()
    if kind == "LINE":
        s, t = e.dxf.start, e.dxf.end
        seg = (s.x, s.y, t.x, t.y)
        return Rec(layer, kind, block, _bbox_of_points([(s.x, s.y), (t.x, t.y)]), segs=[seg], top=top)

    if kind in _PATH_KINDS:
        try:
            path = ezpath.make_path(e)
            pts = [(v.x, v.y) for v in path.flattening(flat_tol)]
        except Exception:
            return None
        if len(pts) < 2:
            return None
        arc = None
        if kind == "LWPOLYLINE":
            arc = _bulge_arc(e)
        elif kind == "ARC":
            # World coordinates: mirrored door blocks put arcs in a flipped OCS,
            # so raw dxf.center / angles would be wrong.
            sweep = (e.dxf.end_angle - e.dxf.start_angle) % 360.0
            c = e.ocs().to_wcs(e.dxf.center)
            sp, ep = e.start_point, e.end_point
            arc = (c.x, c.y, float(e.dxf.radius), sweep, sp.x, sp.y, ep.x, ep.y)
        elif kind == "ELLIPSE":
            arc = _ellipse_arc(e)
        curves = None
        if kind != "CIRCLE" and not (arc and kind != "LWPOLYLINE"):
            curves = _curved_parts(path, flat_tol / 8.0)       # curves.py reads curved walls from these
        return Rec(layer, kind, block, _bbox_of_points(pts), segs=_segments_from_points(pts), arc=arc, top=top,
                   curves=curves)

    if kind in ("TEXT", "MTEXT"):
        try:
            text = e.dxf.text if kind == "TEXT" else e.plain_text()
            p = e.dxf.insert
        except Exception:
            return None
        text = " ".join((text or "").split())
        if not text:
            return None
        return Rec(layer, kind, block, (p.x, p.y, p.x, p.y), text=text, top=top, middle=_text_middle(e, kind, text))

    if kind == "DIMENSION":
        pts = []
        for attr in ("defpoint", "defpoint2", "defpoint3", "text_midpoint"):
            if e.dxf.hasattr(attr):
                v = e.dxf.get(attr)
                pts.append((v.x, v.y))
        return Rec(layer, kind, block, _bbox_of_points(pts), top=top) if pts else None

    box = _fast_bbox(e)
    return Rec(layer, kind, block, box, top=top) if box else None


class Insert:
    """A block reference and the slice of records its content produced."""
    __slots__ = ("name", "layer", "top", "start", "end")

    def __init__(self, name, layer, top, start, end):
        self.name, self.layer, self.top, self.start, self.end = name, layer, top, start, end


def flatten(doc, metres_per_unit):
    """Model space -> (records, stats, inserts)."""
    flat_tol = 0.02 / metres_per_unit  # ~2 cm chord error when approximating curves
    records = []
    inserts = []
    stats = {"top_level_entities": 0, "block_refs_expanded": 0, "truncated": False}

    def visit(entity, parent_layer, block, top, depth):
        if len(records) >= MAX_RECORDS:
            stats["truncated"] = True
            return
        layer = entity.dxf.get("layer", "0") or "0"
        if layer == "0" and parent_layer:
            layer = parent_layer
        if entity.dxftype() == "INSERT":
            if depth >= MAX_BLOCK_DEPTH:
                return
            stats["block_refs_expanded"] += 1
            try:
                children = list(entity.virtual_entities())
            except Exception:
                return
            name = entity.dxf.get("name", None)
            start = len(records)
            for child in children:
                visit(child, layer, name, top, depth + 1)
            if len(records) > start:
                inserts.append(Insert(name or "", layer, top, start, len(records)))
            return
        rec = _record_for(entity, layer, block, top, flat_tol)
        if rec is not None:
            records.append(rec)

    for idx, e in enumerate(doc.modelspace()):
        stats["top_level_entities"] += 1
        visit(e, None, None, idx, 0)
        if stats["truncated"]:
            break
    stats["records"] = len(records)
    return records, stats, inserts


def seg_length(s):
    return math.hypot(s[2] - s[0], s[3] - s[1])
