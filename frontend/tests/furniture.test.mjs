// Static furniture planner checks. Run: npm test
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { planFurniture, furnitureObstaclesPx, roomKind } from '../src/components/furniture.js'
import { planTour } from '../src/components/cinematicTour.js'

const PLANS = ['3br_cad', 'truoba_render']
const load = (name) => JSON.parse(readFileSync(new URL(`./fixtures/${name}.detection.json`, import.meta.url)))

function sceneScale(det) {
  const xs = det.walls.flatMap((w) => [w.x1, w.x2])
  const ys = det.walls.flatMap((w) => [w.y1, w.y2])
  const b = { minX: Math.min(...xs), maxX: Math.max(...xs), minY: Math.min(...ys), maxY: Math.max(...ys) }
  const longPx = Math.max(b.maxX - b.minX, b.maxY - b.minY)
  let scale = det.stats?.scale_ft_per_px ? det.stats.scale_ft_per_px * 0.3048 : null
  if (!scale || longPx * scale < 3 || longPx * scale > 60) scale = 12 / longPx
  return { scale, cx: (b.minX + b.maxX) / 2, cy: (b.minY + b.maxY) / 2 }
}

// Corners and edge points of a piece's footprint, in plan metres.
function outline(it, step = 0.1) {
  const ux = Math.cos(it.yaw), uz = -Math.sin(it.yaw), nx = Math.sin(it.yaw), nz = Math.cos(it.yaw)
  const pts = []
  for (let a = -it.w / 2; a <= it.w / 2 + 1e-9; a += Math.min(step, it.w)) {
    for (let b = -it.d / 2; b <= it.d / 2 + 1e-9; b += Math.min(step, it.d)) pts.push([it.x + ux * a + nx * b, it.z + uz * a + nz * b])
  }
  return pts
}
const inside = (it, [px, pz]) => {
  const dx = px - it.x, dz = pz - it.z
  return Math.abs(dx * Math.cos(it.yaw) - dz * Math.sin(it.yaw)) < it.w / 2 - 0.01 &&
    Math.abs(dx * Math.sin(it.yaw) + dz * Math.cos(it.yaw)) < it.d / 2 - 0.01
}
function distToSegment(px, pz, x1, z1, x2, z2) {
  const dx = x2 - x1, dz = z2 - z1, L = dx * dx + dz * dz
  const t = L ? Math.max(0, Math.min(1, ((px - x1) * dx + (pz - z1) * dz) / L)) : 0
  return Math.hypot(px - x1 - t * dx, pz - z1 - t * dz)
}

test('room names map to furniture sets', () => {
  assert.equal(roomKind({ type: 'bedroom' }), 'bedroom')
  assert.equal(roomKind({ type: 'undefined', label: 'MASTER BEDROOM 12x14' }), 'bedroom')
  assert.equal(roomKind({ type: 'living_room', label: 'LIVING / DINING' }), 'living_dining')
  assert.equal(roomKind({ type: 'bath' }), 'bath')
  assert.equal(roomKind({ type: 'wardrobe' }), null)
  assert.equal(roomKind({ type: 'undefined' }), null)        // unknown rooms stay empty
})

for (const name of PLANS) {
  const det = load(name)
  const { scale, cx, cy } = sceneScale(det)
  const layout = { walls: det.walls, openings: det.openings }
  const items = planFurniture(det, layout, scale)
  const solid = items.filter((it) => it.kind !== 'rug' && it.kind !== 'coffee_table')

  test(`${name}: furniture only in recognised rooms`, () => {
    const kinds = new Map(det.rooms.map((r) => [r.id, roomKind(r)]))
    for (const it of items) assert.ok(kinds.get(it.roomId), `${it.id} placed in an unrecognised room`)
    if ([...kinds.values()].some((k) => k === 'bedroom')) assert.ok(items.some((it) => it.kind === 'bed'), 'bedrooms get a bed')
  })

  test(`${name}: pieces stay clear of walls`, () => {
    const bad = []
    for (const it of items) {
      for (const [x, z] of outline(it)) {
        for (const w of det.walls) {
          if (distToSegment(x, z, w.x1 * scale, w.y1 * scale, w.x2 * scale, w.y2 * scale) < 0.075) { bad.push(`${it.id} hits ${w.id}`); break }
        }
      }
    }
    assert.deepEqual([...new Set(bad)], [])
  })

  test(`${name}: pieces do not overlap each other`, () => {
    const bad = []
    for (const a of solid) for (const b of solid) {
      if (a !== b && outline(a).some((p) => inside(b, p))) bad.push(`${a.id} overlaps ${b.id}`)
    }
    assert.deepEqual(bad, [])
  })

  test(`${name}: doorways are kept clear`, () => {
    const doors = det.openings.filter((o) => o.type === 'door')
    const bad = []
    for (const it of solid) {
      for (const d of doors) {
        const half = Math.max((d.width_px || 0) * scale, 0.7) / 2
        if (outline(it).some(([x, z]) => Math.hypot(x - d.x * scale, z - d.y * scale) < half + 0.1)) bad.push(`${it.id} blocks ${d.id}`)
      }
    }
    assert.deepEqual([...new Set(bad)], [])
  })

  test(`${name}: the guided tour walks around the furniture`, () => {
    const plain = planTour(det, layout, cx, cy, scale)
    const furnished = planTour(det, layout, cx, cy, scale, { obstacles: furnitureObstaclesPx(items, scale, 0.15) })
    assert.equal(furnished.stops.length, plain.stops.length, 'furniture must not cost the tour a room')
    const hits = []
    for (const leg of furnished.route) {
      for (let k = 1; k < leg.length; k++) {
        const a = leg[k - 1], b = leg[k]
        const n = Math.ceil(Math.hypot(b.x - a.x, b.y - a.y) * scale / 0.05)
        for (let s = 0; s <= n; s++) {
          const p = [(a.x + ((b.x - a.x) * s) / n) * scale, (a.y + ((b.y - a.y) * s) / n) * scale]
          for (const it of solid) if (inside(it, p)) hits.push(it.id)
        }
      }
    }
    assert.deepEqual([...new Set(hits)], [])
  })
}
