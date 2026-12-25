/* What turns bare walls into rooms: opening heights, window frames, skirting, ceilings.
 *
 * Pure geometry in world metres (x right, z down the plan, y up), no three.js, so it is
 * unit-tested directly (tests/interior.test.mjs). Interior3D.jsx draws the result.
 */

import { isSliding } from './slidingDoor.js'

// Real sizes, whatever the ceiling height. They only shrink under a very low ceiling.
export const DOOR_HEAD = 2.1
export const WINDOW_HEAD = 2.1
export const WINDOW_SILL = 0.9
const SILL_BY_ROOM = { bath: 1.4, kitchen: 1.05 }   // privacy; above the worktop
const LINTEL_MIN = 0.15

export const SKIRTING_H = 0.09
export const SKIRTING_T = 0.012
export const NO_SKIRTING = new Set(['bath', 'outdoor', 'garage'])   // tiled walls, or not a finished room

/** Bottom and top of an opening. `types`: room types on either side of its wall. */
export function openingHeights(kind, wallHeight, types = []) {
  const top = Math.min(kind === 'door' ? DOOR_HEAD : WINDOW_HEAD, wallHeight - LINTEL_MIN)
  if (kind === 'door') return { sill: 0, head: top }
  const wanted = Math.max(WINDOW_SILL, ...types.map((t) => SILL_BY_ROOM[t] ?? 0))
  return { sill: Math.min(wanted, top - 0.4), head: top }
}

export function pointInPoly(x, z, pg) {
  let inside = false
  for (let i = 0, j = pg.length - 1; i < pg.length; j = i++) {
    const [xi, zi] = pg[i], [xj, zj] = pg[j]
    if ((zi > z) !== (zj > z) && x < ((xj - xi) * (z - zi)) / (zj - zi) + xi) inside = !inside
  }
  return inside
}

/** Detected rooms (image px) as [{id, type, label, pg}] with outlines (pg) and their extent (box) in world metres. */
export function worldRooms(rooms, cx, cy, scale) {
  return (rooms || [])
    .filter((r) => r.polygon?.length >= 3)
    .map((r) => {
      const pg = r.polygon.map(([x, y]) => [(x - cx) * scale, (y - cy) * scale])
      const xs = pg.map((p) => p[0]), zs = pg.map((p) => p[1])
      return { id: r.id, type: r.type, label: r.label || '', pg, box: [Math.min(...xs), Math.min(...zs), Math.max(...xs), Math.max(...zs)] }
    })
}

export function roomAt(rooms, x, z) {
  return rooms.find(({ box, pg }) => x >= box[0] && x <= box[2] && z >= box[1] && z <= box[3] && pointInPoly(x, z, pg)) || null
}

/** Balconies, verandahs and porches have a slab over them; a terrace is open to the sky. */
export function hasCeiling(room) {
  return room.type !== 'outdoor' || /balcon|verand|porch|sit/i.test(room.label)
}

/** Rooms on the front (+normal) and back side of a wall at distance t along it. */
export function roomsBeside(rooms, wall, t) {
  const { x, z, ux, uz, thickness } = wall
  const off = thickness / 2 + 0.2
  const px = x + t * ux, pz = z + t * uz
  return {
    front: roomAt(rooms, px - uz * off, pz + ux * off),
    back: roomAt(rooms, px + uz * off, pz - ux * off),
  }
}

/**
 * Stretches of a wall that carry skirting: [{side: 1 | -1, t1, t2}], side 1 = front.
 * wall: {x, z, ux, uz, length, thickness} from its start; doors: [[t1, t2]] without skirting.
 */
export function skirtingRuns(rooms, wall, doors = []) {
  const { x, z, ux, uz, length, thickness } = wall
  const STEP = 0.05, off = thickness / 2 + 0.07
  const n = Math.max(1, Math.round(length / STEP)), step = length / n
  const runs = []
  for (const side of [1, -1]) {
    let start = null
    for (let i = 0; i <= n; i++) {
      const t = (i + 0.5) * step
      let on = false
      if (i < n && !doors.some(([a, b]) => t > a && t < b)) {
        const room = roomAt(rooms, x + t * ux - uz * off * side, z + t * uz + ux * off * side)
        on = !!room && !NO_SKIRTING.has(room.type)
      }
      if (on && start === null) start = i * step
      if (!on && start !== null) {
        if (i * step - start >= 0.1) runs.push({ side, t1: start, t2: i * step })
        start = null
      }
    }
  }
  return runs
}

/** Frame, mullions and sill of a window: boxes {x, y, z, sx, sy, sz} around its centre at floor level. */
export function windowFrame(width, sill, head, thickness) {
  const f = 0.05, d = 0.06, h = head - sill, mid = (sill + head) / 2
  const panes = Math.min(6, Math.max(1, Math.round(width / 0.8)))
  const boxes = [
    { x: 0, y: sill + f / 2, z: 0, sx: width, sy: f, sz: d },
    { x: 0, y: head - f / 2, z: 0, sx: width, sy: f, sz: d },
  ]
  for (let i = 0; i <= panes; i++) {
    const x = Math.min(width / 2 - f / 2, Math.max(-width / 2 + f / 2, -width / 2 + (width * i) / panes))
    boxes.push({ x, y: mid, z: 0, sx: f, sy: h - 2 * f, sz: d })
  }
  boxes.push({ x: 0, y: sill + 0.006, z: 0, sx: width + 0.06, sy: 0.03, sz: thickness + 0.06 })   // sill board
  return boxes
}

/** Outline moved outwards by d (corners mitred), so a ceiling reaches into the walls around it. */
export function growOutline(pg, d) {
  const n = pg.length
  let area = 0
  for (let i = 0; i < n; i++) {
    const [ax, az] = pg[i], [bx, bz] = pg[(i + 1) % n]
    area += ax * bz - bx * az
  }
  const s = area > 0 ? 1 : -1
  const edges = pg.map(([ax, az], i) => {
    const [bx, bz] = pg[(i + 1) % n]
    const L = Math.hypot(bx - ax, bz - az)
    return L > 1e-9 ? [(s * (bz - az)) / L, (-s * (bx - ax)) / L] : null       // outward normal
  })
  return pg.map(([x, z], i) => {
    const a = edges[(i - 1 + n) % n] || edges[i], b = edges[i] || a
    if (!a) return [x, z]
    const mx = a[0] + b[0], mz = a[1] + b[1], m2 = mx * mx + mz * mz
    const k = m2 > 0.5 ? (2 * d) / m2 : d                                       // cap very sharp corners
    return [x + mx * k, z + mz * k]
  })
}

/**
 * Direction towards the sun for looking around indoors: from the side with most window
 * area facing outside, so it shines into the rooms. The plan doesn't say where north is.
 * windows: [{nx, nz, area}] with the outward normal.
 */
export function sunDirection(windows, elevationDeg = 36) {
  let best = [0.8, 0.6], top = 0
  for (let k = 0; k < 16; k++) {
    const a = ((k + 0.5) * Math.PI) / 8, dx = Math.cos(a), dz = Math.sin(a)
    const score = windows.reduce((s, w) => s + w.area * Math.max(0, w.nx * dx + w.nz * dz), 0)
    if (score > top + 1e-6) { top = score; best = [dx, dz] }
  }
  const e = (elevationDeg * Math.PI) / 180, L = Math.hypot(...best)
  return [(best[0] / L) * Math.cos(e), Math.sin(e), (best[1] / L) * Math.cos(e)]
}

/** Wall thickness in metres: as detected, 15 cm when unknown, kept to what real walls are. */
export function wallThickness(wall, scale) {
  const t = wall.thickness > 0 ? wall.thickness * scale : 0.15
  return Math.min(0.6, Math.max(0.07, t))
}

const LIGHT_HEIGHT = 3      // the daylight is worked out for a normal ceiling, not again per height

/**
 * Everything above for a confirmed layout (image px) at once. curves: findCurves (curvedWalls.js); the
 * skirting and window frames of curved walls are left to them.
 * -> {rooms, sides: Map(opening id -> room types beside it), skirting: [box], doorsAndWindows,
 *     light: input for buildLightVolume, sun: [x, y, z]}
 */
export function planInterior({ walls, openings, rooms: detected, cx, cy, scale, curves }) {
  const rooms = worldRooms(detected, cx, cy, scale)
  const sides = new Map(), skirting = [], found = [], lightWindows = [], lightDoors = [], sunWindows = []
  const indoors = (r) => !!r && r.type !== 'outdoor' && r.type !== 'garage'
  const lightWalls = []
  for (const w of walls || []) {
    const x1 = (w.x1 - cx) * scale, z1 = (w.y1 - cy) * scale, x2 = (w.x2 - cx) * scale, z2 = (w.y2 - cy) * scale
    const length = Math.hypot(x2 - x1, z2 - z1)
    if (length < 0.05) continue
    const thickness = wallThickness(w, scale), ux = (x2 - x1) / length, uz = (z2 - z1) / length
    const wall = { x: x1, z: z1, ux, uz, length, thickness }, yaw = -Math.atan2(uz, ux)
    lightWalls.push({ x1, z1, x2, z2, thickness })
    const doors = [], curved = !!curves?.smooth.has(w.id)
    for (const op of openings || []) {
      if (op.wallId !== w.id) continue
      const at = ((op.x - cx) * scale - x1) * ux + ((op.y - cy) * scale - z1) * uz
      const width = (op.width_px || 90) * scale
      const t1 = Math.max(-thickness / 2, at - width / 2), t2 = Math.min(length + thickness / 2, at + width / 2)
      if (t2 - t1 <= 0.02) continue
      const t = (t1 + t2) / 2, x = x1 + t * ux, z = z1 + t * uz
      const { front, back } = roomsBeside(rooms, wall, t)
      const types = [front?.type, back?.type].filter(Boolean)
      sides.set(op.id, types)
      const kind = op.type === 'door' ? 'door' : 'window'
      if (!curved) found.push({ id: op.id, kind, x, z, yaw, width: t2 - t1, thickness, types })
      if (kind === 'door') { doors.push([t1, t2]); lightDoors.push({ x, z, width: t2 - t1 }) }
      if (kind === 'door' && !isSliding(op)) continue
      const inside = rooms.length ? [front && indoors(front) && 1, back && indoors(back) && -1].filter(Boolean) : [1, -1]
      if (kind === 'door' && inside.length > 1) continue               // glass door between two rooms
      const { sill, head } = openingHeights(kind, LIGHT_HEIGHT, types)
      if (inside.length) lightWindows.push({ x, z, ux, uz, width: t2 - t1, sill, head, thickness, sides: inside })
      if (rooms.length && inside.length === 1) {
        sunWindows.push({ nx: uz * inside[0], nz: -ux * inside[0], area: (t2 - t1) * (head - sill) })
      }
    }
    if (curved) continue
    for (const r of skirtingRuns(rooms, wall, doors)) {
      const t = (r.t1 + r.t2) / 2, off = r.side * (thickness / 2 + SKIRTING_T / 2)
      skirting.push({ x: x1 + t * ux - uz * off, y: SKIRTING_H / 2, z: z1 + t * uz + ux * off, sx: r.t2 - r.t1, sy: SKIRTING_H, sz: SKIRTING_T, yaw })
    }
  }
  const spaceAt = (x, z) => {
    const r = roomAt(rooms, x, z)
    return r ? (indoors(r) ? 'in' : 'out') : null
  }
  return {
    rooms, sides, skirting, doorsAndWindows: found, sun: sunDirection(sunWindows),
    light: { walls: lightWalls, doors: lightDoors, windows: lightWindows, height: LIGHT_HEIGHT, spaceAt },
  }
}

const turned = (o, boxes) => boxes.map((b) => ({
  ...b, x: o.x + b.x * Math.cos(o.yaw) + b.z * Math.sin(o.yaw), z: o.z - b.x * Math.sin(o.yaw) + b.z * Math.cos(o.yaw), yaw: o.yaw,
}))

/** Window frames and door casings as boxes, for this ceiling height. */
export function frameBoxes(doorsAndWindows, wallHeight) {
  const windows = [], doors = []
  for (const o of doorsAndWindows) {
    const { sill, head } = openingHeights(o.kind, wallHeight, o.types)
    if (o.kind === 'window') windows.push(...turned(o, windowFrame(o.width, sill, head, o.thickness)))
    else {
      const d = o.thickness + 0.03, f = 0.04
      doors.push(...turned(o, [
        { x: -o.width / 2 + f / 2, y: head / 2, z: 0, sx: f, sy: head, sz: d },
        { x: o.width / 2 - f / 2, y: head / 2, z: 0, sx: f, sy: head, sz: d },
        { x: 0, y: head - f / 2, z: 0, sx: o.width - 2 * f, sy: f, sz: d },
      ]))
    }
  }
  return { windows, doors }
}
