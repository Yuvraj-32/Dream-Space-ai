/* Curved walls in 3D. Detection hands over a curve as short straight pieces tagged with a `curve`
 * number (cad/curves.py). Here pieces that touch are put back in a row, a smooth line is laid
 * through their ends, and everything that follows it is swept along that line: the wall, its
 * glass, window frames and skirting.
 *
 * Pure geometry in world metres (x right, z down the plan, y up), no three.js, so it is unit-tested
 * directly (tests/curvedWalls.test.mjs). CurvedWalls3D.jsx draws the result. A wall that isn't part
 * of a curve is never touched, and a piece with a door stays flat: a door leaf is flat too.
 */
import { wallThickness, openingHeights, roomAt, NO_SKIRTING, SKIRTING_H, SKIRTING_T } from './interior.js'

const TOUCH = 0.03                             // m: ends this close are the same point (image px are ~1 cm)
const KINK = (50 * Math.PI) / 180              // a sharper turn is a corner, not a curve
const STEP = (4 * Math.PI) / 180               // turn of the wall from one drawn strip to the next
const FLUSH = Math.cos((15 * Math.PI) / 180)   // a straight wall going on in the curve's own direction

const sub = (a, b) => [a[0] - b[0], a[1] - b[1]]
const len = (v) => Math.hypot(v[0], v[1])
const dist = (a, b) => len(sub(a, b))
const unit = (v) => { const l = len(v) || 1; return [v[0] / l, v[1] / l] }
const turn = (v, a) => [v[0] * Math.cos(a) - v[1] * Math.sin(a), v[0] * Math.sin(a) + v[1] * Math.cos(a)]
const angle = (a, b) => Math.atan2(a[0] * b[1] - a[1] * b[0], a[0] * b[0] + a[1] * b[1])     // from a to b

/** Pieces in a row: [{pieces: [{wall, flip}], pts, closed}]. flip: the piece runs against the row. */
function rows(items) {
  const at = (p) => items.filter((o) => dist(o.a, p) <= TOUCH || dist(o.b, p) <= TOUCH)
  const next = (it, end) => {                              // the one piece that carries on from this end
    const p = end ? it.b : it.a, others = at(p).filter((o) => o !== it)
    if (others.length !== 1) return null
    const o = others[0], atStart = dist(o.a, p) <= dist(o.b, p)
    const on = end ? unit(sub(it.b, it.a)) : unit(sub(it.a, it.b))
    const go = atStart ? unit(sub(o.b, o.a)) : unit(sub(o.a, o.b))
    return Math.abs(angle(on, go)) < KINK ? { o, end: atStart } : null
  }
  const left = new Set(items), out = []
  for (const first of items) {
    if (!left.has(first)) continue
    left.delete(first)
    const row = [{ it: first, flip: false }]
    let closed = false
    for (const forward of [true, false]) {
      let cur = first, end = forward
      for (;;) {
        const n = next(cur, end)
        if (!n) break
        if (!left.has(n.o)) { closed = n.o === first && row.length > 2; break }
        left.delete(n.o)
        row[forward ? 'push' : 'unshift']({ it: n.o, flip: forward ? !n.end : n.end })
        cur = n.o
        end = n.end
      }
      if (closed) break
    }
    const pts = row.map(({ it, flip }) => (flip ? it.b : it.a))
    const last = row[row.length - 1]
    pts.push(closed ? pts[0] : last.flip ? last.it.a : last.it.b)
    out.push({ pieces: row.map(({ it, flip }) => ({ wall: it.wall, flip })), pts, closed })
  }
  return out
}

/**
 * Direction of the smooth line at each point: that of the circle through it and its neighbours. Next to
 * a flat piece (flat[i]: from point i to i + 1) it is that piece's own, so the two meet flush.
 */
function tangents(pts, closed, lead, flat = []) {
  const n = pts.length, chord = pts.slice(1).map((p, i) => unit(sub(p, pts[i])))
  const size = pts.slice(1).map((p, i) => dist(p, pts[i]))
  const mid = (i, j) => (!!flat[i] !== !!flat[j] ? chord[flat[i] ? i : j] : turn(chord[i], (angle(chord[i], chord[j]) * size[i]) / (size[i] + size[j])))
  const out = pts.map((_, i) => (i > 0 && i < n - 1 ? mid(i - 1, i) : null))
  if (closed) out[0] = out[n - 1] = mid(n - 2, 0)
  else {                                       // at an end: the straight wall it runs into, or the same bend again
    out[0] = lead[0] || (n > 2 ? turn(chord[0], -angle(chord[0], out[1])) : chord[0])
    out[n - 1] = lead[1] || (n > 2 ? turn(chord[n - 2], angle(out[n - 2], chord[n - 2])) : chord[n - 2])
  }
  return out
}

/** Points on the smooth line from p to q: [{x, z, tx, tz}]. Follows a circle to well under a millimetre. */
function bend(p, q, tp, tq) {
  const L = dist(p, q), a = Math.abs(angle(tp, tq)), k = L / Math.cos(a / 4) ** 2
  const steps = Math.max(1, Math.ceil(Math.max(a, 2 * Math.abs(angle(tp, unit(sub(q, p))))) / STEP))
  const out = []
  for (let i = 0; i <= steps; i++) {
    const u = i / steps, u2 = u * u, u3 = u2 * u
    const at = (c) => (2 * u3 - 3 * u2 + 1) * p[c] + (u3 - 2 * u2 + u) * k * tp[c] + (3 * u2 - 2 * u3) * q[c] + (u3 - u2) * k * tq[c]
    const to = (c) => (6 * u2 - 6 * u) * (p[c] - q[c]) + (3 * u2 - 4 * u + 1) * k * tp[c] + (3 * u2 - 2 * u) * k * tq[c]
    const [tx, tz] = unit([to(0), to(1)])
    out.push({ x: at(0), z: at(1), tx, tz })
  }
  return out
}

/** The line at distance s along it; line: [{x, z, tx, tz, s}] in order of s. */
export function pointAt(line, s) {
  let i = 1
  while (i < line.length - 1 && line[i].s < s) i++
  const a = line[i - 1], b = line[i], u = Math.max(0, Math.min(1, (s - a.s) / ((b.s - a.s) || 1)))
  const [tx, tz] = unit([a.tx + (b.tx - a.tx) * u, a.tz + (b.tz - a.tz) * u])
  return { x: a.x + (b.x - a.x) * u, z: a.z + (b.z - a.z) * u, tx, tz, s: a.s + (b.s - a.s) * u }
}

const between = (line, s0, s1) => [pointAt(line, s0), ...line.filter((p) => p.s > s0 + 1e-4 && p.s < s1 - 1e-4), pointAt(line, s1)]

/**
 * All curved walls of a confirmed layout (image px).
 * -> {curves: [{id, length, thickness, parts, windows}], paint: Map(wall id -> {id, flip}), smooth: Set(wall id),
 *     ends: Map(wall id -> [start, end])}
 *   parts:   smooth stretches [{line, s0, s1, thickness}]; a door leaves a gap between two
 *   windows: [{s0, s1, ids}] along the curve
 *   paint:   which curve, and which way round, carries the colour of a piece
 *   ends:    how far a straight wall that flows into a curve reaches past its own end (null: as usual)
 */
export function findCurves(walls, openings, cx, cy, scale) {
  const world = (walls || []).map((wall) => ({
    wall, a: [(wall.x1 - cx) * scale, (wall.y1 - cy) * scale], b: [(wall.x2 - cx) * scale, (wall.y2 - cy) * scale],
  })).filter((o) => dist(o.a, o.b) >= 0.01)
  const out = { curves: [], paint: new Map(), smooth: new Set(), ends: new Map() }
  const straight = world.filter((o) => o.wall.curve == null)
  const has = (type, id) => (openings || []).filter((o) => o.wallId === id && (o.type === 'door') === (type === 'door'))

  for (const { pieces, pts, closed } of rows(world.filter((o) => o.wall.curve != null))) {
    if (pieces.length < 2) continue                          // one piece says nothing about how it bends
    const n = pts.length
    // Straight walls that go on where the curve stops: both are drawn up to the same point.
    const alone = tangents(pts, closed, [])
    const meets = [[pts[0], alone[0].map((v) => -v)], [pts[n - 1], alone[n - 1]]].map(([p, away]) => {
      if (closed) return null
      for (const o of straight) {
        for (const end of [0, 1]) {
          const here = end ? o.b : o.a, dir = unit(end ? sub(o.a, o.b) : sub(o.b, o.a)), gap = dist(here, p)
          if (gap <= 0.05 && dir[0] * away[0] + dir[1] * away[1] > FLUSH) return { id: o.wall.id, end, dir, gap }
        }
      }
      return null
    })
    const dirs = tangents(pts, closed, [meets[0] && meets[0].dir.map((v) => -v), meets[1] && meets[1].dir],
      pieces.map(({ wall }) => has('door', wall.id).length > 0))

    const curve = { id: pieces[0].wall.id, parts: [], windows: [] }
    let s = 0, part = null, weight = 0
    pieces.forEach(({ wall, flip }, i) => {
      const flat = has('door', wall.id).length > 0, thickness = wallThickness(wall, scale)
      const line = flat
        ? [pts[i], pts[i + 1]].map(([x, z]) => { const [tx, tz] = unit(sub(pts[i + 1], pts[i])); return { x, z, tx, tz } })
        : bend(pts[i], pts[i + 1], dirs[i], dirs[i + 1])
      line.forEach((p, k) => { s += k ? Math.hypot(p.x - line[k - 1].x, p.z - line[k - 1].z) : 0; p.s = s })
      out.paint.set(wall.id, { id: curve.id, flip })
      weight += thickness * (s - line[0].s)
      if (flat) {                                            // reaches just as far as the curve beside it
        const beside = [i - 1, i + 1].map((k) => pieces[closed ? (k + pieces.length) % pieces.length : k])
          .map((o) => (o && !has('door', o.wall.id).length ? 0 : null))
        out.ends.set(wall.id, flip ? beside.reverse() : beside)
        part = null
        return
      }
      out.smooth.add(wall.id)
      if (part && Math.abs(part.thickness - thickness) < 0.03) part.line.push(...line.slice(1))
      else curve.parts.push(part = { line, thickness })
      const L = dist(pts[i], pts[i + 1]), from = line[0].s, size = s - from
      for (const o of has('window', wall.id)) {
        const [dx, dz] = unit(sub(pts[i + 1], pts[i]))
        const mid = ((o.x - cx) * scale - pts[i][0]) * dx + ((o.y - cy) * scale - pts[i][1]) * dz
        const half = ((o.width_px || 90) * scale) / 2
        const ends = [mid - half, mid + half].map((t) => (t < 0.04 ? 0 : t > L - 0.04 ? 1 : t / L))
        if (ends[1] - ends[0] > 0.02 / L) curve.windows.push({ s0: from + ends[0] * size, s1: from + ends[1] * size, ids: [o.id] })
      }
    })
    curve.length = s
    curve.thickness = weight / s
    curve.windows.sort((a, b) => a.s0 - b.s0)
    for (const p of curve.parts) { p.s0 = p.line[0].s; p.s1 = p.line[p.line.length - 1].s }

    // The ends: up to the wall that goes on, or half a thickness further to fill the corner.
    if (!closed) {
      [[curve.parts[0], 0, pieces[0]], [curve.parts[curve.parts.length - 1], 1, pieces[pieces.length - 1]]].forEach(([p, end, piece]) => {
        if (!p || !out.smooth.has(piece.wall.id)) return
        const m = meets[end], more = m ? m.gap / 2 + 0.002 : p.thickness / 2
        const e = end ? p.line[p.line.length - 1] : p.line[0], sign = end ? 1 : -1
        const q = { x: e.x + sign * more * e.tx, z: e.z + sign * more * e.tz, tx: e.tx, tz: e.tz, s: e.s + sign * more }
        if (end) { p.line.push(q); p.s1 = q.s } else { p.line.unshift(q); p.s0 = q.s }
        if (m) {
          const reach = out.ends.get(m.id) || [null, null]
          reach[m.end] = more
          out.ends.set(m.id, reach)
        }
      })
    }
    if (curve.parts.length) out.curves.push(curve)
  }
  return out
}

/** Windows of a curve with their heights; panes side by side at one height are one window. */
export function curveWindows(curve, wallHeight, sides) {
  const out = []
  for (const w of curve.windows) {
    const { sill, head } = openingHeights('window', wallHeight, sides?.get(w.ids[0]))
    const p = out[out.length - 1]
    if (p && w.s0 - p.s1 < 0.03 && p.sill === sill && partOf(curve, w) === partOf(curve, p)) { p.s1 = Math.max(p.s1, w.s1); p.ids.push(...w.ids) }
    else out.push({ s0: p ? Math.max(w.s0, p.s1) : w.s0, s1: w.s1, ids: [...w.ids], sill, head })
  }
  return out.filter((w) => w.s1 - w.s0 > 0.02)
}
export const partOf = (curve, w) => curve.parts.find((p) => (w.s0 + w.s1) / 2 >= p.s0 && (w.s0 + w.s1) / 2 <= p.s1)

/** The solid parts around the windows: [{part, s0, s1, y0, y1}]. */
export function curveSolids(curve, wallHeight, windows) {
  const out = []
  for (const part of curve.parts) {
    let s = part.s0
    for (const w of windows) {
      if (partOf(curve, w) !== part) continue
      if (w.s0 - s > 0.001) out.push({ part, s0: s, s1: w.s0, y0: 0, y1: wallHeight })
      out.push({ part, s0: w.s0, s1: w.s1, y0: 0, y1: w.sill }, { part, s0: w.s0, s1: w.s1, y0: w.head, y1: wallHeight })
      s = w.s1
    }
    if (part.s1 - s > 0.001) out.push({ part, s0: s, s1: part.s1, y0: 0, y1: wallHeight })
  }
  return out
}

/* ─── Sweeping a box along the line ──────────────────────────────────────── */

/** Collects triangles by face: front (the +normal side), back, caps (top and bottom), ends. */
export function newMesh() {
  return { front: [], back: [], caps: [], ends: [] }       // each: quads [[x, y, z, nx, ny, nz, u, v] x 4]
}

/**
 * A box swept along part of a line. off: its middle, sideways from the line; depth: its thickness.
 * L, H: what the picture is spread over (u along the wall, v up it), so a pattern runs on unbroken.
 */
export function sweep(mesh, line, { s0, s1, y0, y1, off = 0, depth, L = 1, H = 1 }) {
  const pts = between(line, s0, s1), lo = off - depth / 2, hi = off + depth / 2
  const at = (p, o, y, n, u, v) => [p.x - p.tz * o, y, p.z + p.tx * o, ...n, u, v]
  for (let i = 1; i < pts.length; i++) {
    const a = pts[i - 1], b = pts[i], na = [-a.tz, 0, a.tx], nb = [-b.tz, 0, b.tx], ra = na.map((v) => -v), rb = nb.map((v) => -v)
    const ua = a.s / L, ub = b.s / L, va = y0 / H, vb = y1 / H, up = [0, 1, 0], down = [0, -1, 0]
    mesh.front.push([at(a, hi, y0, na, ua, va), at(b, hi, y0, nb, ub, va), at(b, hi, y1, nb, ub, vb), at(a, hi, y1, na, ua, vb)])
    mesh.back.push([at(b, lo, y0, rb, 1 - ub, va), at(a, lo, y0, ra, 1 - ua, va), at(a, lo, y1, ra, 1 - ua, vb), at(b, lo, y1, rb, 1 - ub, vb)])
    mesh.caps.push([at(a, hi, y1, up, ua, 0), at(b, hi, y1, up, ub, 0), at(b, lo, y1, up, ub, 1), at(a, lo, y1, up, ua, 1)])
    mesh.caps.push([at(a, lo, y0, down, ua, 0), at(b, lo, y0, down, ub, 0), at(b, hi, y0, down, ub, 1), at(a, hi, y0, down, ua, 1)])
  }
  const a = pts[0], b = pts[pts.length - 1], n0 = [-a.tx, 0, -a.tz], n1 = [b.tx, 0, b.tz], va = y0 / H, vb = y1 / H
  mesh.ends.push([at(a, lo, y0, n0, 0, va), at(a, hi, y0, n0, 1, va), at(a, hi, y1, n0, 1, vb), at(a, lo, y1, n0, 0, vb)])
  mesh.ends.push([at(b, hi, y0, n1, 0, va), at(b, lo, y0, n1, 1, va), at(b, lo, y1, n1, 1, vb), at(b, hi, y1, n1, 0, vb)])
}

/** The wall itself, as one mesh. */
export function wallMesh(curve, wallHeight, windows) {
  const mesh = newMesh()
  for (const { part, ...box } of curveSolids(curve, wallHeight, windows)) {
    sweep(mesh, part.line, { ...box, depth: part.thickness, L: curve.length, H: wallHeight })
  }
  return mesh
}

/** Lines around the wall and its windows, for the one that is selected: [x, y, z, x, y, z, ...] in pairs. */
export function outlineOf(curve, wallHeight, windows) {
  const out = []
  for (const part of curve.parts) {
    const half = part.thickness / 2 + 0.005
    const at = (p, o, y) => [p.x - p.tz * o, y, p.z + p.tx * o]
    const frame = (s0, s1, y0, y1) => {
      const pts = between(part.line, s0, s1), ends = [pts[0], pts[pts.length - 1]]
      for (const o of [half, -half]) {
        for (const y of [y0, y1]) for (let i = 1; i < pts.length; i++) out.push(...at(pts[i - 1], o, y), ...at(pts[i], o, y))
        for (const p of ends) out.push(...at(p, o, y0), ...at(p, o, y1))
      }
      for (const p of ends) for (const y of [y0, y1]) out.push(...at(p, half, y), ...at(p, -half, y))
    }
    frame(part.s0, part.s1, 0, wallHeight)
    for (const w of windows) if (partOf(curve, w) === part) frame(w.s0, w.s1, w.sill, w.head)
  }
  return out
}

/** Window frames and sill boards (as windowFrame in interior.js, but following the curve). */
export function frameMesh(mesh, curve, windows) {
  const f = 0.05, d = 0.06
  for (const w of windows) {
    const { line, thickness, s0, s1 } = partOf(curve, w), panes = Math.min(12, Math.max(1, Math.round((w.s1 - w.s0) / 0.8)))
    sweep(mesh, line, { s0: w.s0, s1: w.s1, y0: w.sill, y1: w.sill + f, depth: d })
    sweep(mesh, line, { s0: w.s0, s1: w.s1, y0: w.head - f, y1: w.head, depth: d })
    for (let i = 0; i <= panes; i++) {
      const s = Math.min(w.s1 - f, Math.max(w.s0, w.s0 + ((w.s1 - w.s0) * i) / panes - f / 2))
      sweep(mesh, line, { s0: s, s1: s + f, y0: w.sill + f, y1: w.head - f, depth: d })
    }
    sweep(mesh, line, { s0: Math.max(s0, w.s0 - 0.03), s1: Math.min(s1, w.s1 + 0.03), y0: w.sill - 0.009, y1: w.sill + 0.021, depth: thickness + 0.06 })
  }
}

/** Skirting along both sides, where there is a room that has it. */
export function skirtingMesh(mesh, curve, rooms) {
  for (const { line, thickness, s0, s1 } of curve.parts) {
    const n = Math.max(1, Math.round((s1 - s0) / 0.05)), step = (s1 - s0) / n
    for (const side of [1, -1]) {
      const look = side * (thickness / 2 + 0.07)
      let start = null
      for (let i = 0; i <= n; i++) {
        const p = i < n && pointAt(line, s0 + (i + 0.5) * step)
        const room = p && roomAt(rooms, p.x - p.tz * look, p.z + p.tx * look)
        const on = !!room && !NO_SKIRTING.has(room.type)
        if (on && start === null) start = s0 + i * step
        if (!on && start !== null) {
          const end = s0 + i * step
          if (end - start >= 0.1) sweep(mesh, line, { s0: start, s1: end, y0: 0, y1: SKIRTING_H, off: side * (thickness / 2 + SKIRTING_T / 2), depth: SKIRTING_T })
          start = null
        }
      }
    }
  }
}

/**
 * Rooms (image px) whose outline follows the smooth walls: detection drew it along the flat pieces,
 * which leaves a sliver of bare floor under a curve. Same objects when no wall is curved.
 */
export function bendRooms(rooms, walls, found, cx, cy, scale) {
  if (!rooms || !found.curves.length) return rooms
  const pieces = (walls || []).filter((w) => found.smooth.has(w.id)).map((w) => {
    const a = [(w.x1 - cx) * scale, (w.y1 - cy) * scale], b = [(w.x2 - cx) * scale, (w.y2 - cy) * scale]
    const curve = found.curves.find((c) => c.id === found.paint.get(w.id).id)
    return { a, b, t: wallThickness(w, scale), part: curve.parts.find((p) => [a, b].every((e) => p.line.some((q) => dist([q.x, q.z], e) < 1e-6))) }
  }).filter((p) => p.part)
  const move = (p) => {
    for (const { a, b, t, part } of pieces) {
      const L = dist(a, b), d = unit(sub(b, a)), v = sub(p, a), along = v[0] * d[0] + v[1] * d[1], off = v[1] * d[0] - v[0] * d[1]
      if (along < 0 || along > L || Math.abs(off) > t / 2 + 0.12) continue
      const flat = [a[0] + d[0] * along, a[1] + d[1] * along]
      let best = null                                      // where the smooth line crosses, straight out from here
      for (let i = 1; i < part.line.length; i++) {
        const q = part.line[i - 1], r = part.line[i], qa = (q.x - a[0]) * d[0] + (q.z - a[1]) * d[1], ra = (r.x - a[0]) * d[0] + (r.z - a[1]) * d[1]
        if ((qa - along) * (ra - along) > 0 || Math.abs(ra - qa) < 1e-9) continue
        const u = (along - qa) / (ra - qa), hit = sub([q.x + (r.x - q.x) * u, q.z + (r.z - q.z) * u], flat)
        if (!best || len(hit) < len(best)) best = hit
      }
      if (best && len(best) < 0.4) return [p[0] + best[0], p[1] + best[1]]
    }
    return p
  }
  return rooms.map((room) => {
    if (!(room.polygon?.length >= 3)) return room
    const pg = room.polygon.map(([x, y]) => [(x - cx) * scale, (y - cy) * scale]), out = []
    let moved = false
    pg.forEach((a, i) => {
      const b = pg[(i + 1) % pg.length], n = Math.max(1, Math.ceil(dist(a, b) / 0.08)), row = []
      for (let k = 0; k < n; k++) row.push([a[0] + ((b[0] - a[0]) * k) / n, a[1] + ((b[1] - a[1]) * k) / n])
      const bent = row.map(move), any = bent.some((p, k) => dist(p, row[k]) > 0.002)
      moved ||= any
      out.push(...(any ? bent : [bent[0]]))
    })
    return moved ? { ...room, polygon: out.map(([x, z]) => [x / scale + cx, z / scale + cy]) } : room
  })
}
