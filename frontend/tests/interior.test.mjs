// Rooms at eye level: opening heights, skirting, frames, ceilings and daylight. Run: npm test
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import {
  openingHeights, skirtingRuns, windowFrame, frameBoxes, growOutline, sunDirection, planInterior,
  worldRooms, wallThickness, hasCeiling, pointInPoly, SKIRTING_H,
} from '../src/components/interior.js'
import { buildLightVolume } from '../src/components/lightVolume.js'

const near = (a, b, eps = 1e-6) => assert.ok(Math.abs(a - b) <= eps, `${a} != ${b}`)

// Two 4 x 4 m rooms side by side (scale 0.01 m/px, centred on 0): a window in the left room's
// outer wall, a door between them, nothing in the right room.
const room = (id, type, x1, x2) => ({ id, type, polygon: [[x1, 10], [x2, 10], [x2, 390], [x1, 390]] })
const PLAN = {
  walls: [
    { id: 'n', x1: 0, y1: 0, x2: 800, y2: 0, thickness: 20 }, { id: 's', x1: 0, y1: 400, x2: 800, y2: 400, thickness: 20 },
    { id: 'w', x1: 0, y1: 0, x2: 0, y2: 400, thickness: 20 }, { id: 'e', x1: 800, y1: 0, x2: 800, y2: 400, thickness: 20 },
    { id: 'mid', x1: 400, y1: 0, x2: 400, y2: 400, thickness: 10 },
  ],
  openings: [
    { id: 'win', wallId: 'w', type: 'window', x: 0, y: 200, width_px: 160 },
    { id: 'door', wallId: 'mid', type: 'door', x: 400, y: 300, width_px: 90 },
  ],
  rooms: [room('a', 'bedroom', 10, 395), room('b', 'bath', 405, 790)],
  cx: 400, cy: 200, scale: 0.01,
}

test('doors and windows keep their real height under any ceiling', () => {
  for (const h of [2.6, 3, 4.5]) {
    assert.deepEqual(openingHeights('door', h), { sill: 0, head: 2.1 })
    assert.deepEqual(openingHeights('window', h, ['bedroom']), { sill: 0.9, head: 2.1 })
  }
  assert.equal(openingHeights('window', 3, ['bath', 'bedroom']).sill, 1.4)
  assert.equal(openingHeights('window', 3, ['kitchen']).sill, 1.05)
  const low = openingHeights('window', 2.0, ['bath'])
  assert.ok(low.head < 2 && low.sill < low.head)
})

test('wall thickness: detected, limited, 15 cm when unknown', () => {
  near(wallThickness({ thickness: 23 }, 0.01), 0.23)
  near(wallThickness({}, 0.01), 0.15)
  near(wallThickness({ thickness: 500 }, 0.01), 0.6)
})

test('skirting runs along rooms only, not over doors or in bathrooms', () => {
  const rooms = worldRooms(PLAN.rooms, 400, 200, 0.01)
  const mid = { x: 0, z: -2, ux: 0, uz: 1, length: 4, thickness: 0.1 }
  const runs = skirtingRuns(rooms, mid, [[2.55, 3.45]])
  assert.ok(runs.length === 2 && runs.every((r) => r.side === 1), JSON.stringify(runs))   // bedroom side; bath is tiled
  assert.ok(runs.every((r) => r.t2 <= 2.6 || r.t1 >= 3.4))
  assert.deepEqual(skirtingRuns([], mid), [])
})

test('window frame fills the opening and its sill sticks out', () => {
  const b = windowFrame(1.6, 0.9, 2.1, 0.2)
  near(Math.max(...b.slice(0, -1).map((x) => x.x + x.sx / 2)), 0.8)
  near(Math.max(...b.map((x) => x.y + x.sy / 2)), 2.1)
  assert.ok(b.at(-1).sz > 0.2)
  assert.ok(windowFrame(3, 0.9, 2.1, 0.2).length > b.length)       // more panes when wider
})

test('outline grows outwards whichever way round it is drawn', () => {
  const sq = [[0, 0], [2, 0], [2, 2], [0, 2]]
  for (const pg of [sq, [...sq].reverse()]) {
    const g = growOutline(pg, 0.1)
    near(Math.min(...g.map((p) => p[0])), -0.1); near(Math.max(...g.map((p) => p[1])), 2.1)
  }
})

test('sun comes from the side with most window area, always above the horizon', () => {
  const s = sunDirection([{ nx: -1, nz: 0, area: 4 }, { nx: 1, nz: 0, area: 1 }])
  assert.ok(s[0] < -0.5 && s[1] > 0.4)
  near(Math.hypot(...sunDirection([])), 1)
})

test('balconies have a slab above them, terraces do not', () => {
  assert.ok(hasCeiling({ type: 'outdoor', label: 'BALCONY' }) && hasCeiling({ type: 'bedroom', label: '' }))
  assert.ok(!hasCeiling({ type: 'outdoor', label: 'OPEN TERRACE' }))
})

test('whole plan: frames, sides and sun', () => {
  const p = planInterior(PLAN)
  assert.deepEqual(p.sides.get('win'), ['bedroom'])
  assert.ok(p.sun[0] < 0)                                          // the window looks to the left
  assert.equal(p.light.windows.length, 1)
  assert.ok(p.skirting.every((b) => b.sy === SKIRTING_H && b.x < 0.01))
  const f = frameBoxes(p.doorsAndWindows, 3)
  assert.equal(f.doors.length, 3)
  near(f.windows[0].x, -4); near(f.windows[0].z, 0)
})

test('daylight: strongest by the window, less in the far room, nothing through walls', () => {
  const p = planInterior(PLAN)
  const at = (v, x, z) => {
    const c = Math.floor((z - v.min[1]) / v.size[1] * v.nz) * v.nx + Math.floor((x - v.min[0]) / v.size[0] * v.nx)
    return Array.from(v.data.slice((v.nx * v.nz + c) * 4, (v.nx * v.nz + c) * 4 + 4))
  }
  const v = buildLightVolume(p.light)
  assert.ok(v.data.every(Number.isFinite))
  const by = at(v, -3, 0), far = at(v, -0.5, 0), corner = at(v, -0.15, -1.8), other = at(v, 3.5, -1.5)
  assert.ok(by[3] > far[3] && far[3] > corner[3] && by[3] > other[3], [by, far, corner, other].join(' | '))
  assert.ok(by[0] < -0.1, 'light comes from the window side')
  assert.deepEqual(other.slice(0, 3), [0, 0, 0])
  assert.ok(at(v, -4.4, 0)[3] > 1.2, 'outside is under the open sky')
  // every place indoors is covered, also when no rooms were detected
  const covered = (u, x, z) => u.roof.some(([x1, z1, x2, z2]) => x >= x1 && x <= x2 && z >= z1 && z <= z2)
  const bare = buildLightVolume(planInterior({ ...PLAN, rooms: [] }).light)
  for (const u of [v, bare]) {
    for (let x = -3.95; x < 4; x += 0.1) for (let z = -1.95; z < 2; z += 0.1) assert.ok(covered(u, x, z), `${x}, ${z}`)
    assert.ok(!covered(u, -4.4, 0))
  }
})

for (const name of ['3br_cad', 'truoba_render']) {
  test(`${name}: every piece lies on its wall, quickly`, () => {
    const det = JSON.parse(readFileSync(new URL(`./fixtures/${name}.detection.json`, import.meta.url)))
    const xs = det.walls.flatMap((w) => [w.x1, w.x2]), ys = det.walls.flatMap((w) => [w.y1, w.y2])
    const cx = (Math.min(...xs) + Math.max(...xs)) / 2, cy = (Math.min(...ys) + Math.max(...ys)) / 2
    const scale = det.stats.scale_ft_per_px * 0.3048
    const t0 = performance.now()
    const p = planInterior({ walls: det.walls, openings: det.openings.map((o) => ({ ...o, wallId: o.wallId ?? o.wall_id })), rooms: det.rooms, cx, cy, scale })
    const v = buildLightVolume(p.light)
    assert.ok(performance.now() - t0 < 3000)
    assert.ok(v.data.every(Number.isFinite) && v.data.length === v.nx * v.ny * v.nz * 4)
    assert.ok(p.skirting.length > 0)
    assert.equal(p.doorsAndWindows.length, new Set(p.doorsAndWindows.map((o) => o.id)).size)
    for (const b of p.skirting) {
      const w = det.walls.some((q) => {
        const ax = (q.x1 - cx) * scale, az = (q.y1 - cy) * scale, dx = (q.x2 - q.x1) * scale, dz = (q.y2 - q.y1) * scale
        const t = Math.max(0, Math.min(1, ((b.x - ax) * dx + (b.z - az) * dz) / (dx * dx + dz * dz)))
        return Math.abs(Math.hypot(b.x - ax - t * dx, b.z - az - t * dz) - wallThickness(q, scale) / 2) < 0.02
      })
      assert.ok(w)
    }
    assert.ok(p.rooms.every((r) => r.pg.length < 3 || typeof pointInPoly(0, 0, r.pg) === 'boolean'))
  })
}
