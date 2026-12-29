/**
 * Reading a plan again gives new walls and rooms, and their ids may mean something else than before.
 * These helpers move the designer's finishes to the walls and rooms that are in the same place (all in image px).
 */
import { doubtOf, unsettledOf } from '../components/openingDoubts.js'

const points = (r) => { const p = typeof r.polygon === 'string' ? JSON.parse(r.polygon) : r.polygon; return Array.isArray(p) && p.length > 2 ? p : null }
function inside([x, y], poly) {
  let hit = false
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [ax, ay] = poly[i], [bx, by] = poly[j]
    if (ay > y !== by > y && x < ((bx - ax) * (y - ay)) / (by - ay) + ax) hit = !hit
  }
  return hit
}

/** How well wall b lies on wall a: the shared length as a part of the shorter one, 0 when they are apart. dir is -1 if b runs the other way. */
function match(a, b, slack) {
  const ax = a.x2 - a.x1, ay = a.y2 - a.y1, bx = b.x2 - b.x1, by = b.y2 - b.y1, la = Math.hypot(ax, ay), lb = Math.hypot(bx, by)
  if (!la || !lb) return { share: 0 }
  const ux = ax / la, uy = ay / la, cos = (ux * bx + uy * by) / lb
  if (Math.abs(cos) < 0.985) return { share: 0 }                                        // more than about 10 degrees apart
  const along = (x, y) => (x - a.x1) * ux + (y - a.y1) * uy, off = Math.abs(((b.x1 + b.x2) / 2 - a.x1) * -uy + ((b.y1 + b.y2) / 2 - a.y1) * ux)
  if (off > slack) return { share: 0 }
  const s = [along(b.x1, b.y1), along(b.x2, b.y2)].sort((p, q) => p - q), shared = Math.min(la, s[1]) - Math.max(0, s[0])
  return { share: shared / Math.min(la, lb), dir: Math.sign(cos) }
}

/** from, to: {walls, rooms}; width: of the plan picture. Returns the surfaces for `to`. */
export function carryFinishes(surfaces = {}, from, to, width = 1000) {
  const out = surfaces.floor ? { floor: surfaces.floor } : {}
  for (const wall of to.walls || []) {
    let best = { share: 0.5 }, look = null
    for (const old of from.walls || []) {
      if (!surfaces[old.id]) continue
      const m = match(old, wall, width * 0.015)
      if (m.share > best.share) { best = m; look = surfaces[old.id] }
    }
    if (look) out[wall.id] = best.dir < 0 ? { ...(look.back ? { front: look.back } : {}), ...(look.front ? { back: look.front } : {}) } : look
  }
  for (const room of from.rooms || []) {
    const look = surfaces[`room:${room.id}`], p = points(room)
    if (!look || !p) continue
    const c = room.centroid ? (Array.isArray(room.centroid) ? room.centroid : [room.centroid.x, room.centroid.y]) : [0, 1].map((k) => p.reduce((s, q) => s + q[k], 0) / p.length)
    const now = (to.rooms || []).find((r) => { const q = points(r); return q && inside(c, q) })
    if (now) out[`room:${now.id}`] = look
  }
  return out
}

/** The layout a freshly read plan starts with, as the editor would report it. */
export function firstLayout(found) {
  const own = ({ wall_id, ...o }) => ({ ...o, wallId: wall_id })
  const all = [...(found.openings || []), ...(found.possible_openings || []).map((o) => ({ ...o, possible: true }))]
  const unsettled = unsettledOf(all.map((o) => ({ ...own(o), doubt: doubtOf(o), possible: !!o.possible })))
  return {
    walls: (found.walls || []).map(({ id, x1, y1, x2, y2, wall_type, thickness, curve }) => ({ id, x1, y1, x2, y2, wall_type, ...(thickness ? { thickness } : {}), ...(curve != null ? { curve } : {}) })),
    openings: (found.openings || []).map(own),
    ...(unsettled.length ? { unsettled } : {}),
    confirmed: false,
  }
}
