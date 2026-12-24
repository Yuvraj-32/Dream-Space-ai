/* Where to stand in a room, and which way to look, the way an interior photographer would:
 * back near a wall or corner, looking across the longest part of the room at its main piece
 * (bed, sofa, dining table), with windows in the picture and nothing big right in front.
 *
 * Pure geometry in plan metres (image px × scale; x right, z down the plan), no three.js, so
 * it is unit-tested directly (tests/roomViews.test.mjs). Used by walk mode (start point and
 * room picker) and by the guided tour (where it stops and what it ends on). */

import { pointInPoly } from './interior.js'
import { isSliding } from './slidingDoor.js'

const GRID = 0.25              // spacing of the places tried, m
const WALL_GAP = 0.35          // keep this far from wall faces …
const PIECE_GAP = 0.25         // … and from furniture
const TIGHT = [[WALL_GAP, PIECE_GAP], [0.25, 0.12], [0.2, 0]]   // small rooms: accept less
const RAYS = 72                // sight lines around each place
const HALF_VIEW = 9            // rays each side of the middle: 90° across
const FAR = 7                  // looking further than this adds nothing, m
const EYE_BLOCK = 1.45         // furniture at least this tall hides what is behind it, m
const ALL_ROUND = new Set(['dining', 'bistro'])               // look right from any side; the rest have a front
const HEROES = { bed: 1, sofa: 1, dining: 0.8, counter: 0.7, wc: 0.4, desk: 0.6, tv: 0.4, bistro: 0.6 }

// Furniture footprint as centre, half sizes and axes.
const footprint = (it) => ({
  x: it.x, z: it.z, hw: it.w / 2, hd: it.d / 2, tall: (it.h || 0) >= EYE_BLOCK,
  ux: Math.cos(it.yaw), uz: -Math.sin(it.yaw), nx: Math.sin(it.yaw), nz: Math.cos(it.yaw),
})

function gapTo(f, x, z) {
  const a = Math.abs((x - f.x) * f.ux + (z - f.z) * f.uz) - f.hw
  const b = Math.abs((x - f.x) * f.nx + (z - f.z) * f.nz) - f.hd
  return Math.hypot(Math.max(a, 0), Math.max(b, 0))
}

// Distance along a ray to a footprint, or Infinity.
function rayToPiece(f, x, z, dx, dz) {
  let near = -Infinity, far = Infinity
  for (const [ax, az, h] of [[f.ux, f.uz, f.hw], [f.nx, f.nz, f.hd]]) {
    const o = (x - f.x) * ax + (z - f.z) * az, d = dx * ax + dz * az
    if (Math.abs(d) < 1e-9) { if (Math.abs(o) > h) return Infinity; continue }
    const a = (-h - o) / d, b = (h - o) / d
    near = Math.max(near, Math.min(a, b)); far = Math.min(far, Math.max(a, b))
  }
  return near <= far && far > 0 ? Math.max(near, 0) : Infinity
}

function segmentDistance(x, z, s) {
  const dx = s.x2 - s.x1, dz = s.z2 - s.z1, L = dx * dx + dz * dz
  const t = L ? Math.max(0, Math.min(1, ((x - s.x1) * dx + (z - s.z1) * dz) / L)) : 0
  return Math.hypot(x - s.x1 - t * dx, z - s.z1 - t * dz)
}

function rayToSegment(s, x, z, dx, dz) {
  const ex = s.x2 - s.x1, ez = s.z2 - s.z1, den = dx * ez - dz * ex
  if (Math.abs(den) < 1e-9) return Infinity
  const t = ((s.x1 - x) * ez - (s.z1 - z) * ex) / den
  const u = ((s.x1 - x) * dz - (s.z1 - z) * dx) / den
  return t > 0 && u >= -0.001 && u <= 1.001 ? t : Infinity
}

/**
 * The views of one room, best first: [{ x, z, yaw, down, score }].
 * pg: outline; walls: [{ x1, z1, x2, z2, t }] (t = thickness); windows: [{ x, z }] on this
 * room's walls; items: furniture (furniture.js); leaves: open door leaves (openLeaves).
 * The camera looks along (sin yaw, -down, cos yaw): lower when the main piece is close.
 */
export function viewsOfRoom({ pg, walls, windows = [], items = [], leaves = [] }) {
  const xs = pg.map((p) => p[0]), zs = pg.map((p) => p[1])
  const box = [Math.min(...xs), Math.min(...zs), Math.max(...xs), Math.max(...zs)]
  const near = walls.filter((w) => Math.max(w.x1, w.x2) > box[0] - 1 && Math.min(w.x1, w.x2) < box[2] + 1
    && Math.max(w.z1, w.z2) > box[1] - 1 && Math.min(w.z1, w.z2) < box[3] + 1)
  const outline = pg.map((p, i) => { const q = pg[(i + 1) % pg.length]; return { x1: p[0], z1: p[1], x2: q[0], z2: q[1] } })
  const pieces = [
    ...items.filter((it) => it.kind !== 'rug').map((it) => ({ ...footprint(it), hero: HEROES[it.kind] || 0, round: ALL_ROUND.has(it.kind) })),
    ...leaves.filter((l) => l.x > box[0] - 1 && l.x < box[2] + 1 && l.z > box[1] - 1 && l.z < box[3] + 1),
  ]
  const heroes = pieces.filter((p) => p.hero)
  const heroMost = Math.max(...heroes.map((h) => h.hero), 1e-9)
  const area = Math.abs(pg.reduce((s, [x, z], i) => { const q = pg[(i + 1) % pg.length]; return s + x * q[1] - q[0] * z }, 0)) / 2

  let places = []
  for (const [wallGap, pieceGap] of TIGHT) {
    const step = Math.max(GRID, Math.sqrt(area / 250))      // big halls: fewer, wider spaced
    for (let x = box[0] + step / 2; x < box[2]; x += step) {
      for (let z = box[1] + step / 2; z < box[3]; z += step) {
        if (!pointInPoly(x, z, pg)) continue
        if (near.some((w) => segmentDistance(x, z, w) < w.t / 2 + wallGap)) continue
        if (pieces.some((p) => gapTo(p, x, z) < pieceGap)) continue
        places.push([x, z])
      }
    }
    if (places.length) break
  }

  const dirs = Array.from({ length: RAYS }, (_, k) => { const a = (k / RAYS) * 2 * Math.PI; return [Math.sin(a), Math.cos(a)] })
  const slice = Math.PI / RAYS                               // half a ray's angle: area of a sector = d² · slice
  const views = []
  for (const [x, z] of places) {
    const depth = new Float64Array(RAYS), close = new Uint8Array(RAYS)
    dirs.forEach(([dx, dz], k) => {
      let d = Infinity
      for (const s of outline) d = Math.min(d, rayToSegment(s, x, z, dx, dz))
      for (const w of near) d = Math.min(d, rayToSegment(w, x, z, dx, dz) - w.t / 2)
      let piece = Infinity
      for (const p of pieces) {
        const r = rayToPiece(p, x, z, dx, dz)
        piece = Math.min(piece, r)
        if (p.tall) d = Math.min(d, r)
      }
      depth[k] = Math.max(d, 0)
      close[k] = d < 0.8 || piece < 0.6 ? 1 : 0
    })
    const seen = (px, pz) => {                              // [turn from straight ahead in rays, distance] or null when hidden
      const d = Math.hypot(px - x, pz - z), k = (Math.atan2(px - x, pz - z) / (2 * Math.PI)) * RAYS
      return { k: (k + RAYS) % RAYS, d, clear: depth[Math.round(k + RAYS) % RAYS] > d - 0.9 }
    }
    const turn = (a, b) => { const t = Math.abs(a - b) % RAYS; return Math.min(t, RAYS - t) }
    const subjects = heroes.map((h) => {
      const s = seen(h.x, h.z)
      const front = h.round ? 1 : ((x - h.x) * h.nx + (z - h.z) * h.nz) / (s.d || 1)     // 1 straight in front, -1 behind
      return { ...s, w: (h.hero / heroMost) * Math.min(1, 0.7 + 0.6 * front) }
    }).filter((s) => s.clear)
    const lights = windows.map((w) => seen(w.x, w.z)).filter((s) => s.clear)

    let best = null
    for (let k = 0; k < RAYS; k++) {
      let floor = 0, blocked = 0, middle = 0
      for (let m = -HALF_VIEW; m <= HALF_VIEW; m++) {
        const r = (k + m + RAYS) % RAYS, d = Math.min(depth[r], FAR)
        floor += d * d * slice
        blocked += close[r]
        if (Math.abs(m) <= 2) middle += d / 5
      }
      let hero = 0, subject = null
      for (const s of subjects) {
        const off = turn(s.k, k)
        if (off > HALF_VIEW - 1) continue
        const size = s.d < 1.8 ? s.d / 1.8 : s.d > 5 ? 5 / s.d : 1       // neither cropped nor tiny
        const h = s.w * size * (off <= 4 ? 1 : 0.7)
        if (h > hero) { hero = h; subject = s }
      }
      const window = lights.some((s) => turn(s.k, k) <= HALF_VIEW - 1) ? 1 : 0
      const score = 1.2 * Math.min(1, floor / Math.min(area, 30)) + 0.5 * Math.min(1, middle / 4)
        + 0.9 * hero + 0.3 * window - 1.2 * (blocked / (2 * HALF_VIEW + 1))
      if (!best || score > best.score) best = { x, z, yaw: (k / RAYS) * 2 * Math.PI, down: subject ? Math.min(0.4, Math.max(0.1, 0.5 / subject.d)) : 0.12, score }
    }
    views.push(best)
  }
  return views.sort((a, b) => b.score - a.score)
}

/**
 * Hinged doors standing open, as tall thin footprints: they hide what is behind them. Hung
 * the way SceneCanvas draws them (hinge_end, swing_side, one leaf or two).
 */
export function openLeaves(walls, openings, scale) {
  const byId = new Map((walls || []).map((w) => [w.id, w]))
  return (openings || []).filter((o) => o.type === 'door' && !isSliding(o)).flatMap((o) => {
    const w = byId.get(o.wallId ?? o.wall_id)
    const L = w ? Math.hypot(w.x2 - w.x1, w.y2 - w.y1) : 0
    if (!L) return []
    const ux = (w.x2 - w.x1) / L, uz = (w.y2 - w.y1) / L
    const side = o.swing_side === -1 ? -1 : 1, nx = -uz * side, nz = ux * side
    const width = (o.width_px || 90) * scale, two = (o.leaves || 1) > 1, len = two ? width / 2 : width
    const ends = two ? [-1, 1] : [o.hinge_end === 'end' ? 1 : -1]
    return ends.map((e) => ({
      x: o.x * scale + (ux * e * width) / 2 + (nx * len) / 2, z: o.y * scale + (uz * e * width) / 2 + (nz * len) / 2,
      hw: 0.03, hd: len / 2, ux, uz, nx, nz, tall: true, hero: 0,
    }))
  })
}

/** Views of every room with an outline: Map(room id -> views, best first), in plan metres. */
export function planViews({ rooms, walls, openings, furniture = [], scale }) {
  const W = (walls || []).map((w) => ({ x1: w.x1 * scale, z1: w.y1 * scale, x2: w.x2 * scale, z2: w.y2 * scale, t: Math.max(w.thickness ? w.thickness * scale : 0.15, 0.05) }))
  const windows = (openings || []).filter((o) => o.type === 'window').map((o) => ({ x: o.x * scale, z: o.y * scale }))
  const leaves = openLeaves(walls, openings, scale)
  const out = new Map()
  for (const r of rooms || []) {
    const raw = typeof r.polygon === 'string' ? JSON.parse(r.polygon) : r.polygon
    if (!Array.isArray(raw) || raw.length < 3) continue
    const pg = raw.map(([x, y]) => [x * scale, y * scale])
    const beside = (o) => pg.some((p, i) => { const q = pg[(i + 1) % pg.length]; return segmentDistance(o.x, o.z, { x1: p[0], z1: p[1], x2: q[0], z2: q[1] }) < 0.6 })
    const views = viewsOfRoom({ pg, walls: W, windows: windows.filter(beside), items: furniture.filter((it) => it.roomId === r.id), leaves })
    if (views.length) out.set(r.id, views)
  }
  return out
}

/** The room a visitor should see first: the biggest living room, else the biggest indoor room. */
export function firstRoom(rooms, views) {
  const rank = (r) => (r.type === 'living_room' ? 2 : r.type === 'outdoor' || r.type === 'garage' ? 0 : 1)
  return (rooms || []).filter((r) => views.has(r.id))
    .sort((a, b) => rank(b) - rank(a) || (b.area_sqft || b.area || 0) - (a.area_sqft || a.area || 0))[0] || null
}
