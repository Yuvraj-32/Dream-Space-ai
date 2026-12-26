/* The lights that are on in the evening: recessed ceiling lights in every room and the bedside lamps.
 * Pure geometry in world metres, no three.js: tests/evening.test.mjs. Evening3D.jsx draws them,
 * lightVolume.js works out what they light. */
import { hasCeiling, pointInPoly } from './interior.js'

const APART = 2.2            // m, about, between ceiling lights
const MOST = 9               // in one room
const FROM_WALL = 0.35       // m
const CEILING_POWER = 8, SHADE_POWER = 1.6
const SHADE_Y = 0.72         // m, middle of a bedside lamp's shade

function fromOutline(x, z, pg) {
  let least = Infinity
  for (let i = 0; i < pg.length; i++) {
    const [ax, az] = pg[i], [bx, bz] = pg[(i + 1) % pg.length], dx = bx - ax, dz = bz - az
    const L2 = dx * dx + dz * dz, t = L2 ? Math.max(0, Math.min(1, ((x - ax) * dx + (z - az) * dz) / L2)) : 0
    least = Math.min(least, Math.hypot(x - ax - t * dx, z - az - t * dz))
  }
  return least
}

/** Where a room's ceiling lights go: an even grid as an electrician would set it out, or the most open spot. */
export function ceilingSpots(room) {
  const [x0, z0, x1, z1] = room.box, w = x1 - x0, d = z1 - z0
  let nx = Math.max(1, Math.round(w / APART)), nz = Math.max(1, Math.round(d / APART))
  while (nx * nz > MOST) { if (nx > nz) nx--; else nz-- }
  const spots = []
  for (let i = 0; i < nx; i++) {
    for (let k = 0; k < nz; k++) {
      const x = x0 + (w * (i + 0.5)) / nx, z = z0 + (d * (k + 0.5)) / nz
      if (pointInPoly(x, z, room.pg) && fromOutline(x, z, room.pg) >= Math.min(FROM_WALL, w / 4, d / 4)) spots.push([x, z])
    }
  }
  if (spots.length) return spots
  let best = null
  for (let i = 1; i < 12; i++) {
    for (let k = 1; k < 12; k++) {
      const x = x0 + (w * i) / 12, z = z0 + (d * k) / 12
      if (!pointInPoly(x, z, room.pg)) continue
      const far = fromOutline(x, z, room.pg)
      if (!best || far > best[0]) best = [far, x, z]
    }
  }
  return best ? [[best[1], best[2]]] : []
}

/**
 * rooms: worldRooms; furniture: planFurniture's items, with (ox, oz) between their origin and the world's.
 * -> [{kind: 'ceiling' | 'shade', x, z, y, power}], y null = at the ceiling.
 */
export function planLamps(rooms, furniture = [], ox = 0, oz = 0) {
  const lamps = []
  for (const r of rooms) {
    if (!hasCeiling(r)) continue
    const spots = ceilingSpots(r)
    const area = (r.box[2] - r.box[0]) * (r.box[3] - r.box[1])
    const each = CEILING_POWER * Math.min(1.2, Math.max(0.5, area / spots.length / (APART * APART)))      // small rooms: smaller lamps
    for (const [x, z] of spots) lamps.push({ kind: 'ceiling', x, z, y: null, power: r.type === 'outdoor' ? each * 0.5 : each })
  }
  for (const f of furniture) {
    if (f.kind !== 'bed') continue
    const { bedWidth = f.w, stands = 0 } = f.variant || {}
    const across = stands === 2 ? [-(bedWidth / 2 + 0.25), bedWidth / 2 + 0.25] : stands === 1 ? [f.w / 2 - 0.25] : []   // as Bed in Furniture3D
    const back = -f.d / 2 + 0.22, c = Math.cos(f.yaw), s = Math.sin(f.yaw)
    for (const a of across) lamps.push({ kind: 'shade', x: f.x - ox + a * c + back * s, z: f.z - oz - a * s + back * c, y: SHADE_Y, power: SHADE_POWER })
  }
  return lamps
}
