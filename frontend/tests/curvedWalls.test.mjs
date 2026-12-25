import test from 'node:test'
import assert from 'node:assert/strict'
import { findCurves, curveWindows, curveSolids, wallMesh, frameMesh, skirtingMesh, outlineOf, newMesh, pointAt, bendRooms } from '../src/components/curvedWalls.js'
import { planInterior } from '../src/components/interior.js'

// A round wall as detection sends it (1 px = 1 cm): short pieces with their ends on the wall's middle line.
const R = 400, S = 0.01, T = 23, C = [1000, 500]
const on = (deg, r = R) => [C[0] + r * Math.cos((deg * Math.PI) / 180), C[1] + r * Math.sin((deg * Math.PI) / 180)]
const piece = (id, a, b, curve = 0, more) => {
  const [p, q] = [on(a), on(b)]
  return { id, x1: p[0], y1: p[1], x2: q[0], y2: q[1], thickness: T, curve, ...more }
}
const bow = (from, to, n, name = 'c', curve = 0) =>
  Array.from({ length: n }, (_, i) => piece(`${name}${i}`, from + ((to - from) * i) / n, from + ((to - from) * (i + 1)) / n, curve))
const flip = (w) => ({ ...w, x1: w.x2, y1: w.y2, x2: w.x1, y2: w.y1 })
const windowIn = (w, id, width) => ({ id, wallId: w.id, type: 'window', x: (w.x1 + w.x2) / 2, y: (w.y1 + w.y2) / 2, width_px: width })
const find = (walls, openings = []) => findCurves(walls, openings, 0, 0, S)
const off = (p) => Math.abs(Math.hypot(p.x - C[0] * S, p.z - C[1] * S) - R * S)       // metres away from the true circle
const near = (a, b, tol = 0.002) => assert.ok(Math.abs(a - b) <= tol, `${a} is not ${b}`)
const inner = (part) => part.line.filter((p) => p.s >= 0)

test('pieces become one wall that follows the drawn circle', () => {
  const f = find(bow(-90, 90, 12))
  assert.equal(f.curves.length, 1)
  const [c] = f.curves
  assert.equal(c.parts.length, 1)
  near(c.length, Math.PI * R * S, 0.005)
  near(c.thickness, 0.23)
  const line = inner(c.parts[0]).filter((p) => p.s <= c.length)
  assert.ok(Math.max(...line.map(off)) < 0.002)
  for (let i = 1; i < line.length; i++) assert.ok(line[i].tx * line[i - 1].tx + line[i].tz * line[i - 1].tz > Math.cos(0.08))
  assert.equal(f.smooth.size, 12)
})

test('order and direction of the pieces do not matter', () => {
  const walls = bow(-90, 90, 12).map((w, i) => (i % 3 === 1 ? flip(w) : w)).reverse()
  const f = find(walls)
  assert.equal(f.curves.length, 1)
  near(f.curves[0].length, Math.PI * R * S, 0.005)
  // Each piece knows whether its own front is the front of the whole curve.
  const line = f.curves[0].parts[0].line
  for (const w of walls) {
    const mid = { x: ((w.x1 + w.x2) / 2) * S, z: ((w.y1 + w.y2) / 2) * S }
    const p = line.reduce((a, b) => (Math.hypot(a.x - mid.x, a.z - mid.z) < Math.hypot(b.x - mid.x, b.z - mid.z) ? a : b))
    const same = p.tx * (w.x2 - w.x1) + p.tz * (w.y2 - w.y1) > 0
    assert.equal(f.paint.get(w.id).flip, !same)
    assert.equal(f.paint.get(w.id).id, f.curves[0].id)
  }
})

test('a full circle closes, without ends sticking out', () => {
  const f = find(bow(0, 360, 24))
  assert.equal(f.curves.length, 1)
  const { line } = f.curves[0].parts[0], a = line[0], b = line[line.length - 1]
  near(Math.hypot(a.x - b.x, a.z - b.z), 0, 1e-6)
  near(a.tx * b.tx + a.tz * b.tz, 1, 1e-6)
  assert.ok(Math.max(...line.map(off)) < 0.002)
})

test('two curves, a corner and a moved piece stay apart; straight walls are left alone', () => {
  const far = bow(-90, 0, 6, 'd', 1).map((w) => ({ ...w, x1: w.x1 + 3000, x2: w.x2 + 3000 }))
  assert.equal(find([...bow(-90, 90, 12), ...far]).curves.length, 2)
  const moved = bow(-90, 90, 12)
  moved[6] = { ...moved[6], x1: moved[6].x1 + 80, x2: moved[6].x2 + 80 }
  const f = find(moved)
  assert.equal(f.curves.length, 2)
  assert.ok(!f.smooth.has('c6') && !f.paint.has('c6'))             // drawn as the straight wall it now is
  const plain = bow(-90, 90, 12).map(({ curve, ...w }) => w)       // eslint-disable-line no-unused-vars
  assert.deepEqual(find(plain).curves, [])
  assert.equal(find(undefined, undefined).curves.length, 0)
})

test('a straight wall that runs on into the curve joins it without a step', () => {
  const top = { id: 'top', x1: 200, y1: 100, x2: 1000, y2: 100, thickness: T }
  const corner = { id: 'corner', x1: 1000, y1: 900, x2: 1000, y2: 1500, thickness: T }
  const f = find([top, corner, ...bow(-90, 90, 12)])
  assert.deepEqual([...f.ends.keys()], ['top'])
  assert.ok(f.ends.get('top')[0] === null && f.ends.get('top')[1] < 0.01)
  const { line, s0, s1 } = f.curves[0].parts[0]
  near(line[1].tx, 1, 1e-6)                                        // leaves in the wall's own direction
  near(s0, 0, 0.01)
  near(s1, f.curves[0].length + 0.115)                             // fills the corner at the other end
})

test('panes side by side are one curved window; the wall is cut around it', () => {
  const walls = bow(-90, 90, 6)                                    // 30 degrees each
  const width = Math.hypot(walls[2].x2 - walls[2].x1, walls[2].y2 - walls[2].y1)
  const f = find(walls, [windowIn(walls[2], 'a', width), windowIn(walls[3], 'b', width), windowIn(walls[5], 'n', 80)])
  const [c] = f.curves, w = curveWindows(c, 3, null)
  assert.deepEqual(w.map((x) => x.ids), [['a', 'b'], ['n']])
  near(w[0].s1 - w[0].s0, (Math.PI / 3) * R * S, 0.003)
  near(w[1].s1 - w[1].s0, 0.8, 0.02)
  const solids = curveSolids(c, 3, w), { s0, s1 } = c.parts[0]
  const area = solids.reduce((a, b) => a + (b.s1 - b.s0) * (b.y1 - b.y0), 0)
  const hole = w.reduce((a, b) => a + (b.s1 - b.s0) * (b.head - b.sill), 0)
  near(area + hole, (s1 - s0) * 3, 0.01)
})

test('a door stays flat, in a gap of the smooth wall, and is painted with it', () => {
  const walls = bow(-90, 90, 12)
  const f = find(walls, [{ id: 'd', wallId: 'c2', type: 'door', x: 0, y: 0, width_px: 90 }])
  const [c] = f.curves
  assert.equal(c.parts.length, 2)
  assert.ok(!f.smooth.has('c2') && f.paint.get('c2').id === c.id)
  const gap = Math.hypot(walls[2].x2 - walls[2].x1, walls[2].y2 - walls[2].y1) * S
  near(c.parts[1].s0 - c.parts[0].s1, gap)
  // The curve arrives in line with the flat piece, and neither reaches into the other.
  const a = c.parts[0].line.at(-1), b = c.parts[1].line[0], way = [walls[2].x2 - walls[2].x1, walls[2].y2 - walls[2].y1].map((v) => (v * S) / gap)
  for (const p of [a, b]) near(p.tx * way[0] + p.tz * way[1], 1, 1e-6)
  assert.deepEqual(f.ends.get('c2'), [0, 0])
  assert.ok(Math.max(...inner(c.parts[0]).map(off)) < 0.025)            // at the cost of 2 cm right beside the door
})

test('every face of the mesh looks the way its normal says', () => {
  const walls = bow(-90, 90, 6), f = find(walls, [windowIn(walls[2], 'a', 100)]), [c] = f.curves
  const windows = curveWindows(c, 3, null), mesh = wallMesh(c, 3, windows)
  frameMesh(mesh, c, windows)
  let n = 0
  for (const quads of Object.values(mesh)) {
    for (const [a, b, d] of quads) {
      const u = [0, 1, 2].map((i) => b[i] - a[i]), v = [0, 1, 2].map((i) => d[i] - a[i])
      const cross = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]
      assert.ok(cross[0] * a[3] + cross[1] * a[4] + cross[2] * a[5] > 0)
      n++
    }
  }
  assert.ok(n > 100)
  for (const q of wallMesh(c, 3, windows).front) for (const p of q) assert.ok(p[6] >= -0.05 && p[6] <= 1.05 && p[7] >= 0 && p[7] <= 1)
  const out = outlineOf(c, 3, windows)
  assert.ok(out.length % 6 === 0 && out.every(Number.isFinite))
})

test('skirting only where there is a room; the straight one leaves the curve to it', () => {
  const walls = bow(-90, 90, 12), f = find(walls)
  const room = { id: 'r', type: 'living', polygon: [[600, 100], ...Array.from({ length: 13 }, (_, i) => on(-90 + 15 * i)), [600, 900]], bbox: { x: 600, y: 100, w: 800, h: 800 } }
  const both = planInterior({ walls, openings: [], rooms: [room], cx: 0, cy: 0, scale: S, curves: f })
  const mesh = newMesh()
  skirtingMesh(mesh, f.curves[0], both.rooms)
  assert.ok(mesh.front.length > 0)
  for (const q of mesh.front) for (const [x, , z] of q) assert.ok(Math.hypot(x - 10, z - 5) < R * S)     // all on the inside
  assert.equal(both.skirting.length, 0)
  assert.ok(planInterior({ walls, openings: [], rooms: [room], cx: 0, cy: 0, scale: S }).skirting.length > 0)
})

test('floors follow the smooth wall, other rooms are untouched', () => {
  const walls = bow(-90, 90, 6), f = find(walls)
  const round = { id: 'r', polygon: [[600, 100], ...Array.from({ length: 7 }, (_, i) => on(-90 + 30 * i)), [600, 900]] }
  const square = { id: 's', polygon: [[0, 0], [500, 0], [500, 500], [0, 500]] }
  const [r, s] = bendRooms([round, square], walls, f, 0, 0, S)
  assert.equal(s, square)
  const arc = r.polygon.filter(([x]) => x > 1010)
  assert.ok(arc.length > 60)
  assert.ok(Math.max(...arc.map(([x, y]) => Math.abs(Math.hypot(x - C[0], y - C[1]) - R))) < 1)          // within 1 cm
  assert.equal(bendRooms([square], [], find([]), 0, 0, S)[0], square)
})

test('a point along the curve', () => {
  const { line } = find(bow(-90, 90, 12)).curves[0].parts[0], p = pointAt(line, (Math.PI / 2) * R * S)
  near(p.x, 14, 0.005)
  near(p.z, 5, 0.005)
})
