// node src/geometry/roomsFromWalls.test.mjs   (no test framework needed)
import assert from 'node:assert/strict'
import { roomsFromWalls, updateRooms, _internals } from './roomsFromWalls.js'

const imageSize = { width: 1000, height: 800 }
const ftPerPx = 0.05                   // 1 px = 0.05 ft  ->  1000 px = 50 ft
const T = 6                            // wall thickness, px
const wall = (id, x1, y1, x2, y2) => ({ id, x1, y1, x2, y2, thickness: T })
// Two rooms side by side: outer box 100..900 x 100..700, partition at x=500 with a door
const box = [
  wall('top', 100, 100, 900, 100), wall('bottom', 100, 700, 900, 700),
  wall('left', 100, 100, 100, 700), wall('right', 900, 100, 900, 700),
]
const partitionWithGap = [wall('p1', 500, 100, 500, 350), wall('p2', 500, 430, 500, 700)]
const door = { id: 'd1', wallId: 'p1', x: 500, y: 390, width_px: 80, type: 'door' }
const old = [
  { id: 'room_0', type: 'bedroom', label: "BED 12'x15'", label_dim: "12'x15'", label_dim_ft: [12, 15],
    centroid: { x: 300, y: 400 }, bbox: { x: 100, y: 100, w: 400, h: 600 }, area: 240000 },
  { id: 'room_1', type: 'kitchen', centroid: { x: 700, y: 400 }, bbox: { x: 500, y: 100, w: 400, h: 600 }, area: 240000 },
]
const walls = [...box, ...partitionWithGap]
const run = (ws, ops = [door]) => roomsFromWalls({ walls: ws, openings: ops, imageSize, oldRooms: old, detectedWalls: ws, ftPerPx })

let tests = 0
const test = (name, fn) => { fn(); tests++; console.log('ok -', name) }

test('two rooms, doorway closed by its door, identities carried over', () => {
  const r = run(walls)
  assert.equal(r.length, 2)
  assert.deepEqual(r.map(x => x.id), ['room_0', 'room_1'])
  assert.equal(r[0].type, 'bedroom'); assert.equal(r[0].label_dim, "12'x15'"); assert.equal(r[1].type, 'kitchen')
  // interior ~ (400-T) x (600-T) px  ->  ~19.7 ft x 29.7 ft
  const want = (400 - T) * (600 - T) * ftPerPx * ftPerPx
  assert.ok(Math.abs(r[0].area_sqft - want) / want < 0.04, `area ${r[0].area_sqft} vs ${want}`)
  assert.ok(r[0].polygon.length >= 4 && r[0].polygon.length <= 8, `polygon has ${r[0].polygon.length} points`)
})

test('a doorway with no door drawn is still sealed (as the CAD room finder does)', () => {
  assert.equal(run(walls, []).length, 2)
})

test('an opening wider than a doorway (6 m) joins the rooms (largest identity wins)', () => {
  const wide = [...box, wall('p1', 500, 100, 500, 150), wall('p2', 500, 650, 500, 700)]
  const r = run(wide, [])
  assert.equal(r.length, 1)
  assert.equal(r[0].id, 'room_0')
  assert.deepEqual(r[0].merged_from.sort(), ['room_0', 'room_1'])
})

test('deleting the partition merges the rooms', () => {
  const r = run(box)
  assert.equal(r.length, 1)
})

test('a new wall splits a room: the part with the old centre keeps it, the other is new', () => {
  const r = run([...walls, wall('new', 100, 550, 500, 550)])
  assert.equal(r.length, 3)
  const ids = r.map(x => x.id)
  assert.ok(ids.includes('room_0') && ids.includes('room_1') && ids.includes('room_edit_0'), ids.join(','))
  const fresh = r.find(x => x.id === 'room_edit_0')
  assert.equal(fresh.type, 'room')
  assert.ok(fresh.centroid.y > 550)
})

test('a gap in the outer wall leaks to the outside: that room is dropped, not invented', () => {
  const leaky = [wall('top', 100, 100, 900, 100), wall('bottom', 100, 700, 900, 700),
    wall('left', 100, 100, 100, 300), wall('left2', 100, 500, 100, 700), wall('right', 900, 100, 900, 700),
    ...partitionWithGap]
  const r = run(leaky)
  assert.deepEqual(r.map(x => x.id), ['room_1'])
})

test('opening without a wall id is attached to the closest wall', () => {
  const r = run(walls, [{ ...door, wallId: undefined, wall_id: null }])
  assert.equal(r.length, 2)
})

test('no scale: rooms still found, no square feet', () => {
  const r = roomsFromWalls({ walls, openings: [door], imageSize, oldRooms: old, detectedWalls: walls })
  assert.equal(r.length, 2)
  assert.equal(r[0].area_sqft, undefined)
})

test('a rotated (45 deg) square room is traced', () => {
  const c = [500, 400], R = 250
  const pts = [0, 1, 2, 3].map(i => [c[0] + R * Math.cos(Math.PI / 2 * i), c[1] + R * Math.sin(Math.PI / 2 * i)])
  const ws = pts.map((p, i) => wall('w' + i, ...p, ...pts[(i + 1) % 4]))
  const r = roomsFromWalls({ walls: ws, imageSize, ftPerPx })
  assert.equal(r.length, 1)
  const area = _internals.polygonArea(r[0].polygon)
  const want = (R * Math.SQRT2 - T) ** 2         // the room inside the walls' faces
  assert.ok(Math.abs(area - want) / want < 0.04, `polygon area ${area} vs ${want}`)
})

test('nothing to work with', () => {
  assert.deepEqual(roomsFromWalls({ walls: [], imageSize }), [])
  assert.deepEqual(roomsFromWalls({ walls, imageSize: null }), [])
})

test('speed: 40 walls on a 4000 px plan in well under a frame budget for editing', () => {
  const big = { width: 4000, height: 3000 }
  const ws = []
  for (let i = 0; i <= 10; i++) ws.push(wall('h' + i, 200, 200 + i * 250, 3800, 200 + i * 250))
  for (let i = 0; i <= 10; i++) ws.push(wall('v' + i, 200 + i * 360, 200, 200 + i * 360, 2700))
  const t0 = performance.now()
  const r = roomsFromWalls({ walls: ws, imageSize: big, ftPerPx: 0.02 })
  const ms = performance.now() - t0
  assert.equal(r.length, 100)
  console.log(`   (${ms.toFixed(0)} ms for ${r.length} rooms)`)
  assert.ok(ms < 400)
})

/* ── updateRooms: keep detected rooms the edit does not touch ── */
// "Detected" rooms carry polygons that differ a little from what the grid would trace,
// so we can tell a kept room (same object) from a recalculated one.
const detected = {
  image_size: imageSize, walls, openings: [{ ...door, wall_id: 'p1' }],
  rooms: [
    { ...old[0], polygon: [[103, 103], [497, 103], [497, 697], [103, 697]] },
    { ...old[1], polygon: [[503, 103], [897, 103], [897, 697], [503, 697]] },
  ],
}
const edit = (ws, ops = [door]) => updateRooms({ detected, walls: ws, openings: ops, ftPerPx })

test('unedited plan: exactly the detected rooms', () => {
  const { rooms, changed } = edit(walls)
  assert.equal(changed, false)
  assert.equal(rooms, detected.rooms)
})

test('a wall added in one room: that room is recalculated, the other kept untouched', () => {
  const { rooms, changed } = edit([...walls, wall('new', 100, 550, 500, 550)])
  assert.equal(changed, true)
  assert.equal(rooms.length, 3)
  assert.equal(rooms.find(r => r.id === 'room_1'), detected.rooms[1])       // same object
  const r0 = rooms.find(r => r.id === 'room_0')
  assert.ok(r0.recalculated && r0.type === 'bedroom' && r0.centroid.y < 550)
  assert.ok(rooms.some(r => r.id.startsWith('room_edit') && r.centroid.y > 550))
})

test('the partition deleted: one merged room keeps the larger identity', () => {
  const { rooms } = edit(box, [])
  assert.equal(rooms.length, 1)
  assert.equal(rooms[0].id, 'room_0')
  assert.deepEqual(rooms[0].merged_from.sort(), ['room_0', 'room_1'])
})

test('a door moved along its wall changes no room', () => {
  const { rooms } = edit(walls, [{ ...door, y: 300 }])
  assert.equal(rooms.length, 2)
  // the door covers the doorway either way (seal), so both rooms stay the detected ones,
  // or are recalculated with the same identity; never lost
  assert.deepEqual(rooms.map(r => r.id).sort(), ['room_0', 'room_1'])
})

test('a new room closed off outside the old ones is added', () => {
  const annex = [wall('a1', 900, 300, 980, 300), wall('a2', 980, 300, 980, 500), wall('a3', 900, 500, 980, 500)]
  const { rooms } = edit([...walls, ...annex])
  assert.equal(rooms.length, 3)
  assert.equal(rooms[0], detected.rooms[0]); assert.equal(rooms[1], detected.rooms[1])
  assert.ok(rooms[2].id.startsWith('room_edit'))
})

console.log(`${tests} passed`)
