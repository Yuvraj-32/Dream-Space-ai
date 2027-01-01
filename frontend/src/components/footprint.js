// The ground a building really covers, so an L-shaped home gets no floor in its open corner.
// Worked out on a grid: everything that can be reached from outside without crossing a wall is not floor.
import { wallThickness } from './interior.js'

const CLOSE = 0.6        // m: a gap in the walls up to twice this wide still counts as closed
const MIN_SHARE = 0.4    // less floor than this share of the whole rectangle: the walls leak, don't trust it
const FULL_SHARE = 0.98  // as good as a plain rectangle

const inPolygon = (x, y, p) => {
  let inside = false
  for (let i = 0, j = p.length - 1; i < p.length; j = i++) {
    if ((p[i][1] > y) !== (p[j][1] > y) && x < ((p[j][0] - p[i][0]) * (y - p[i][1])) / (p[j][1] - p[i][1]) + p[i][0]) inside = !inside
  }
  return inside
}

/** Floor rectangles [x0, z0, x1, z1] in scene metres, or null when one plain rectangle does the job. */
export function buildingFootprint({ walls, rooms, cx, cy, scale, width, depth }) {
  if (!walls?.length || !(width > 0) || !(depth > 0)) return null
  const cell = Math.max(0.05, Math.max(width, depth) / 300)
  const pad = Math.ceil((CLOSE + 0.5) / cell) + 2              // room to walk all the way round the thickest wall
  const nx = Math.ceil(width / cell) + 2 * pad, nz = Math.ceil(depth / cell) + 2 * pad
  const x0 = -width / 2 - pad * cell, z0 = -depth / 2 - pad * cell
  const solid = new Uint8Array(nx * nz), near = new Uint8Array(nx * nz)
  const cells = (ax, az, bx, bz, visit) => {
    for (let k = Math.max(0, Math.floor((az - z0) / cell)); k <= Math.min(nz - 1, Math.floor((bz - z0) / cell)); k++) {
      for (let i = Math.max(0, Math.floor((ax - x0) / cell)); i <= Math.min(nx - 1, Math.floor((bx - x0) / cell)); i++) {
        visit(k * nx + i, x0 + (i + 0.5) * cell, z0 + (k + 0.5) * cell)
      }
    }
  }

  for (const w of walls) {
    const ax = (w.x1 - cx) * scale, az = (w.y1 - cy) * scale, bx = (w.x2 - cx) * scale, bz = (w.y2 - cy) * scale
    const L = Math.hypot(bx - ax, bz - az), half = wallThickness(w, scale) / 2, reach = half + CLOSE
    if (L < 0.05) continue
    const ux = (bx - ax) / L, uz = (bz - az) / L
    cells(Math.min(ax, bx) - reach, Math.min(az, bz) - reach, Math.max(ax, bx) + reach, Math.max(az, bz) + reach, (c, x, z) => {
      const past = Math.abs((x - ax) * ux + (z - az) * uz - L / 2) - L / 2
      const off = Math.abs(-(x - ax) * uz + (z - az) * ux)
      if (past <= reach && off <= reach) near[c] = 1
      if (past <= half && off <= half) solid[c] = 1
    })
  }
  for (const r of rooms || []) {
    if (!r.polygon || r.polygon.length < 3) continue
    const p = r.polygon.map(([x, y]) => [(x - cx) * scale, (y - cy) * scale])
    const xs = p.map((q) => q[0]), zs = p.map((q) => q[1])
    cells(Math.min(...xs), Math.min(...zs), Math.max(...xs), Math.max(...zs), (c, x, z) => {
      if (inPolygon(x, z, p)) solid[c] = near[c] = 1
    })
  }

  // From outside inwards, first only where there is plenty of room, then close up to the walls.
  const outside = new Uint8Array(nx * nz)
  const spread = (front, blocked, steps) => {
    for (let s = 0; front.length && s < steps; s++) {
      const next = []
      for (const c of front) {
        const i = c % nx
        for (const d of [i > 0 ? c - 1 : -1, i < nx - 1 ? c + 1 : -1, c - nx, c + nx]) {
          if (d >= 0 && d < outside.length && !outside[d] && !blocked[d]) { outside[d] = 1; next.push(d) }
        }
      }
      front = next
    }
  }
  outside[0] = 1
  spread([0], near, Infinity)
  const reached = []
  outside.forEach((v, c) => { if (v) reached.push(c) })
  spread(reached, solid, Math.ceil((CLOSE * 2.2) / cell))     // steps go sideways, so an inner corner is twice as far

  // Rows of floor, joined with the same row below where they line up.
  const rects = [], open = new Map()
  let count = 0
  for (let k = pad; k < nz - pad; k++) {
    for (let i = pad; i < nx - pad; i++) {
      if (outside[k * nx + i]) continue
      const from = i
      while (i < nx - pad && !outside[k * nx + i]) i++
      count += i - from
      const key = `${from}-${i}`, above = open.get(key)
      if (above?.row === k - 1) { above.row = k; above.rect[3] = z0 + (k + 1) * cell } else {
        const rect = [x0 + from * cell, z0 + k * cell, x0 + i * cell, z0 + (k + 1) * cell]
        rects.push(rect)
        open.set(key, { row: k, rect })
      }
    }
  }
  const share = count / ((nx - 2 * pad) * (nz - 2 * pad))
  return share < MIN_SHARE || share > FULL_SHARE ? null : rects
}
