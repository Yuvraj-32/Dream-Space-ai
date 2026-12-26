/* Daylight inside the rooms, worked out once when the 3D model is built.
 *
 * A coarse 3D grid over the building holds how much soft light reaches each point: a base
 * level (room lights and light bounced off the walls), what comes straight from the windows
 * that point can see, and less of both in corners. The shader (Interior3D.jsx) multiplies the
 * scene's ambient light by it. Costs one texture read per pixel, so it stays fast on laptops
 * where screen-space ambient occlusion would not. No three.js here: tests/interior.test.mjs.
 */
export const LEVELS = 4                 // samples from floor to ceiling
const CELL = 0.125, MAX_CELLS = 16000   // m; per level
const BASE = 0.95                       // a room with no window at all
const DAYLIGHT = 1.5                    // strength of light straight from the windows
const BOUNCE = 1.1                      // and of that light after it has spread through the room
const OUTSIDE = 1.3                     // under the open sky
const CORNER_M = 0.45                   // a wall this near takes away part of the soft light
const NIGHT = { base: 0.1, outside: 0.12, bounce: 0.75 }    // the same with lamps instead of daylight

/**
 * walls: [{x1, z1, x2, z2, thickness}] in world m; doors: [{x, z, width}] (light passes through);
 * windows: [{x, z, ux, uz, width, sill, head, thickness, sides: [1, -1]}] sides = where it lights;
 * spaceAt(x, z): 'in' = room with a ceiling, 'out' = open to daylight, null = no room there;
 * those places count as outside when they connect to the edge of the plan.
 * -> {data, nx, ny, nz, min: [x, z], size: [w, d], height, roof}: RGBA floats, x fastest, then z,
 *    then level; RGB = direction the window light comes from times its strength, A = soft light.
 *    roof: [[x1, z1, x2, z2]] everything not under the open sky, walls included.
 * lamps: [{x, z, y, power, kind}] (evening.js) light the rooms instead of the windows.
 */
export function buildLightVolume({ walls, doors = [], windows = [], height, spaceAt = () => null, lamps = null }) {
  if (lamps) windows = []
  const { base, outside, bounce } = lamps ? NIGHT : { base: BASE, outside: OUTSIDE, bounce: BOUNCE }
  const xs = walls.flatMap((w) => [w.x1, w.x2]), zs = walls.flatMap((w) => [w.z1, w.z2])
  const min = [Math.min(...xs) - 0.5, Math.min(...zs) - 0.5]
  const size = [Math.max(...xs) + 0.5 - min[0], Math.max(...zs) + 0.5 - min[1]]
  const cell = Math.max(CELL, Math.sqrt((size[0] * size[1]) / MAX_CELLS))
  const nx = Math.ceil(size[0] / cell), nz = Math.ceil(size[1] / cell)
  size[0] = nx * cell; size[1] = nz * cell
  const X = (i) => min[0] + (i + 0.5) * cell, Z = (k) => min[1] + (k + 0.5) * cell

  const solid = new Uint8Array(nx * nz)
  for (const w of walls) {
    const dx = w.x2 - w.x1, dz = w.z2 - w.z1, L2 = dx * dx + dz * dz
    if (L2 < 1e-9) continue
    const r = Math.max(w.thickness / 2, cell * 0.55)              // never thinner than the grid can see
    const i0 = Math.max(0, Math.floor((Math.min(w.x1, w.x2) - r - min[0]) / cell)), i1 = Math.min(nx - 1, Math.ceil((Math.max(w.x1, w.x2) + r - min[0]) / cell))
    const k0 = Math.max(0, Math.floor((Math.min(w.z1, w.z2) - r - min[1]) / cell)), k1 = Math.min(nz - 1, Math.ceil((Math.max(w.z1, w.z2) + r - min[1]) / cell))
    for (let k = k0; k <= k1; k++) {
      for (let i = i0; i <= i1; i++) {
        const t = Math.max(0, Math.min(1, ((X(i) - w.x1) * dx + (Z(k) - w.z1) * dz) / L2))
        if (Math.hypot(X(i) - w.x1 - t * dx, Z(k) - w.z1 - t * dz) <= r) solid[k * nx + i] = 1
      }
    }
  }
  const space = new Uint8Array(nx * nz)                           // 1 = in a room, 2 = daylight
  for (let k = 0; k < nz; k++) {
    for (let i = 0; i < nx; i++) {
      const at = spaceAt(X(i), Z(k))
      space[k * nx + i] = at === 'in' ? 1 : at === 'out' ? 2 : 0
    }
  }
  const stack = [0]
  space[0] = 2
  while (stack.length) {
    const c = stack.pop(), i = c % nx, k = (c - i) / nx
    for (const [q, ok] of [[c - 1, i > 0], [c + 1, i < nx - 1], [c - nx, k > 0], [c + nx, k < nz - 1]]) {
      if (ok && !space[q] && !solid[q]) { space[q] = 2; stack.push(q) }
    }
  }
  const roof = []
  for (let k = 0; k < nz; k++) {
    for (let i = 0; i < nx; i++) {
      const from = i
      while (i < nx && space[k * nx + i] !== 2) i++
      if (i > from) roof.push([X(from) - cell / 2, Z(k) - cell / 2, X(i - 1) + cell / 2, Z(k) + cell / 2])
    }
  }
  const closed = solid.slice()                                    // doorways too: there is wall above them
  for (const d of doors) {
    const r = d.width / 2
    for (let k = Math.max(0, Math.floor((d.z - r - min[1]) / cell)); k <= Math.min(nz - 1, (d.z + r - min[1]) / cell); k++) {
      for (let i = Math.max(0, Math.floor((d.x - r - min[0]) / cell)); i <= Math.min(nx - 1, (d.x + r - min[0]) / cell); i++) {
        if (Math.hypot(X(i) - d.x, Z(k) - d.z) < r) solid[k * nx + i] = 0
      }
    }
  }
  const blocked = (i, k, p) => {                                  // cell centre to a point on the plan
    const n = Math.ceil(Math.hypot(p.i - i, p.k - k) / 0.8), di = (p.i - i) / n, dk = (p.k - k) / n
    let a = i + 0.5, b = k + 0.5
    for (let s = 1; s < n; s++) {
      a += di; b += dk
      if (solid[(b | 0) * nx + (a | 0)]) return true
    }
    return false
  }

  // Light straight from the windows, split in patches so that a wide one lights softly.
  const patches = windows.flatMap((w) => {
    const n = Math.min(4, Math.max(1, Math.round(w.width / 0.8)))
    return w.sides.flatMap((side) => Array.from({ length: n }, (_, j) => {
      const t = ((j + 0.5) / n - 0.5) * w.width, off = side * (w.thickness / 2 + cell)
      const x = w.x + t * w.ux - w.uz * off, z = w.z + t * w.uz + w.ux * off
      return {
        x, z, y: (w.sill + w.head) / 2, i: (x - min[0]) / cell - 0.5, k: (z - min[1]) / cell - 0.5,
        inX: -w.uz * side, inZ: w.ux * side, area: (w.width / n) * (w.head - w.sill),
      }
    }))
  })
  const bulbs = (lamps || []).map((l) => ({ ...l, y: l.y ?? height, i: (l.x - min[0]) / cell - 0.5, k: (l.z - min[1]) / cell - 0.5 }))
  const data = new Float32Array(nx * nz * LEVELS * 4)
  let light = new Float32Array(nx * nz)                            // mean over the levels, then spread
  for (let k = 0; k < nz; k++) {
    for (let i = 0; i < nx; i++) {
      const c = k * nx + i
      if (solid[c] || space[c] === 2) continue
      const x = X(i), z = Z(k)
      for (const p of patches) {
        const dx = p.x - x, dz = p.z - z, flat = -(dx * p.inX + dz * p.inZ)
        if (flat <= 0 || dx * dx + dz * dz > 100 || blocked(i, k, p)) continue
        for (let l = 0; l < LEVELS; l++) {
          const dy = p.y - (height * (l + 0.5)) / LEVELS, r2 = dx * dx + dy * dy + dz * dz, r = Math.sqrt(r2)
          const e = (p.area * (flat / r)) / (Math.PI * r2 + p.area)
          const o = (l * nx * nz + c) * 4
          data[o] += (dx / r) * e; data[o + 1] += (dy / r) * e; data[o + 2] += (dz / r) * e
          light[c] += e / LEVELS
        }
      }
      for (const b of bulbs) {
        const dx = b.x - x, dz = b.z - z, flat2 = dx * dx + dz * dz
        if (flat2 > 36 || blocked(i, k, b)) continue
        for (let l = 0; l < LEVELS; l++) {
          const dy = b.y - (height * (l + 0.5)) / LEVELS, r = Math.sqrt(flat2 + dy * dy)
          const beam = b.kind === 'ceiling' ? Math.max(0, dy / r) : 1          // a ceiling light shines down, a shade all around
          const e = (b.power * beam) / (Math.PI * r * r + 1.2)
          const o = (l * nx * nz + c) * 4
          data[o] += (dx / r) * e; data[o + 1] += (dy / r) * e; data[o + 2] += (dz / r) * e
          light[c] += e / LEVELS
        }
      }
    }
  }

  // Bounced light: spreads around corners and through doorways, never through walls.
  const direct = light, free = []
  for (let k = 1; k < nz - 1; k++) for (let i = 1; i < nx - 1; i++) if (!solid[k * nx + i] && space[k * nx + i] !== 2) free.push(k * nx + i)
  for (let n = 0; n < 60; n++) {
    const next = new Float32Array(nx * nz)
    for (const c of free) {
      const a = solid[c - 1] ^ 1, b = solid[c + 1] ^ 1, d = solid[c - nx] ^ 1, e = solid[c + nx] ^ 1, m = a + b + d + e
      next[c] = 0.04 * direct[c] + (m ? (0.96 * (a * light[c - 1] + b * light[c + 1] + d * light[c - nx] + e * light[c + nx])) / m : 0)
    }
    light = next
  }

  // Corners: how much of the soft light the walls close by take away, looking in 12 directions.
  const dirs = Array.from({ length: 12 }, (_, a) => [Math.cos((a * Math.PI) / 6), Math.sin((a * Math.PI) / 6)])
  const reach = Math.ceil((CORNER_M * 2.5) / cell)
  const soft = new Float32Array(nx * nz)
  for (let k = 0; k < nz; k++) {
    for (let i = 0; i < nx; i++) {
      const c = k * nx + i
      if (space[c] === 2) { soft[c] = outside; continue }
      if (closed[c]) continue
      let near = 0
      for (const [ax, az] of dirs) {
        for (let s = 1; s <= reach; s++) {
          const qi = Math.floor(i + 0.5 + ax * s), qk = Math.floor(k + 0.5 + az * s)
          if (qi < 0 || qk < 0 || qi >= nx || qk >= nz) break
          if (closed[qk * nx + qi]) { near += Math.exp((-s * cell) / CORNER_M) / 12; break }
        }
      }
      soft[c] = (base + bounce * light[c]) * (1 - 0.75 * near)
    }
  }
  // Inside a wall: as beside it, so that no light line shows where surfaces meet the wall.
  for (let k = 1; k < nz - 1; k++) {
    for (let i = 1; i < nx - 1; i++) {
      const c = k * nx + i
      if (!closed[c] || space[c] === 2) continue
      let least = base * 0.7
      for (const q of [c - 1, c + 1, c - nx, c + nx, c - nx - 1, c - nx + 1, c + nx - 1, c + nx + 1]) {
        if (!closed[q] && space[q] !== 2) least = Math.min(least, soft[q])
      }
      soft[c] = least
    }
  }
  for (let o = 0, n = nx * nz * LEVELS; o < n; o++) {
    const c = o % (nx * nz)
    for (let j = 0; j < 3; j++) data[o * 4 + j] *= closed[c] ? 0 : DAYLIGHT
    data[o * 4 + 3] = soft[c]
  }
  return { data, nx, ny: LEVELS, nz, min, size, height, roof }
}
