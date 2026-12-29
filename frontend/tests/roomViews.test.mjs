// Where walk mode starts and the guided tour stops, what rooms are called, and the tour's
// use of both. Run: npm test
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { viewsOfRoom, planViews, openLeaves, firstRoom } from '../src/components/roomViews.js'
import { roomName, roomDims, roomLabels } from '../src/components/roomNames.js'
import { imageName } from '../src/components/saveImage.js'
import { planTour } from '../src/components/cinematicTour.js'
import { planFurniture, tourObstaclesPx, furnitureFocusPx } from '../src/components/furniture.js'
import { pointInPoly } from '../src/components/interior.js'

const box = (w, d) => ({
  pg: [[0, 0], [w, 0], [w, d], [0, d]],
  walls: [[0, 0, w, 0], [w, 0, w, d], [w, d, 0, d], [0, d, 0, 0]].map(([x1, z1, x2, z2]) => ({ x1, z1, x2, z2, t: 0.15 })),
})
const bed = { kind: 'bed', x: 2, z: 1.1, yaw: 0, w: 1.6, d: 2, h: 0.9 }      // headboard on the top wall, foot towards +z
const looksAt = (v, x, z) => Math.cos(v.yaw - Math.atan2(x - v.x, z - v.z))
const poly = (r) => (typeof r.polygon === 'string' ? JSON.parse(r.polygon) : r.polygon)

test('a bedroom is seen from the foot of the bed, looking at the bed', () => {
  const [v] = viewsOfRoom({ ...box(4, 5), items: [bed] })
  assert.ok(v.z > 2.5, `stands at z ${v.z}`)
  assert.ok(looksAt(v, bed.x, bed.z) > 0.8)
})

test('a long empty room is seen along its length', () => {
  const [v] = viewsOfRoom(box(3, 8))
  assert.ok(Math.abs(Math.cos(v.yaw)) > 0.85)
  assert.ok(v.z < 2.5 || v.z > 5.5, 'from one end')
})

test('a wardrobe or an open door never stands right in front of the camera', () => {
  const wardrobe = { kind: 'wardrobe', x: 2, z: 3, yaw: 0, w: 1.6, d: 0.6, h: 2.1 }
  const walls = [{ id: 'w', x1: 0, y1: 5, x2: 4, y2: 5 }]
  const leaves = openLeaves(walls, [{ type: 'door', wallId: 'w', x: 2, y: 5, width_px: 0.9, swing_side: -1 }], 1)
  assert.equal(leaves.length, 1)
  assert.ok(leaves[0].z < 5, 'opens into the room')
  const [v] = viewsOfRoom({ ...box(4, 5), items: [bed, wardrobe], leaves })
  for (const p of [wardrobe, leaves[0]]) {
    assert.ok(Math.hypot(p.x - v.x, p.z - v.z) > 1 || looksAt(v, p.x, p.z) < 0.7)
  }
})

test('sliding doors have no leaf in the way; double doors have two', () => {
  const walls = [{ id: 'w', x1: 0, y1: 0, x2: 4, y2: 0 }]
  const door = { type: 'door', wall_id: 'w', x: 2, y: 0, width_px: 1.6 }
  assert.equal(openLeaves(walls, [{ ...door, door_style: 'sliding', leaves: 2 }], 1).length, 0)
  assert.equal(openLeaves(walls, [{ ...door, leaves: 2 }], 1).length, 2)
})

test('a very small room still gets a place to stand', () => {
  assert.ok(viewsOfRoom(box(0.9, 1.2)).length > 0)
})

test('room names come from the plan, without the size, with their number', () => {
  const name = (label, type = 'bedroom') => roomName({ label, type })
  assert.equal(name("MASTER BEDROOM 12'-8\" x 12'-0\""), 'MASTER BEDROOM')
  assert.equal(name('BEDROOM #2'), 'BEDROOM 2')
  assert.equal(name("BED ROOM - 1 16'-0\"X14'-0\""), 'BED ROOM 1')
  assert.equal(name('Bedroom 3'), 'BEDROOM 3')
  assert.equal(name('Hall 3.50 x 4.20'), 'HALL')
  assert.equal(name("12' X 14'"), 'BEDROOM')
  assert.equal(name(null, 'bath'), 'BATHROOM')
  assert.equal(name(null, 'undefined'), null)
})

test('an open-plan space is named after all its parts', () => {
  const zones = ['kitchen', 'dining', 'living_room'].map((type) => ({ type }))
  assert.equal(roomName({ type: 'living_room', label: 'KITCHEN', zones }), 'LIVING, DINING & KITCHEN')
})

test('the size caption is only the size, and only when it is this room\'s', () => {
  assert.equal(roomDims({ label_dim: "BED ROOM - 1 16'-0\"X14'-0\"", computed_dim_ft: [16, 14] }, 224), "16'-0\"X14'-0\"")
  assert.equal(roomDims({ label_dim: "9'-0\" x 16'-4\"", label_dim_ft: [9, 16.3], computed_dim_ft: [32.7, 15.9] }, 515), '32.7 × 15.9 ft')
})

test('names in the room list never repeat', () => {
  const r = (id, label, area_sqft) => ({ id, label, type: 'bedroom', area_sqft })
  const labels = roomLabels([r(1, 'Bedroom', 120), r(2, 'Bedroom', 120), r(3, 'Bedroom', 150), r(4, 'Study', 90)]).map((x) => x.label)
  assert.equal(new Set(labels).size, 4)
  assert.equal(labels[3], 'Study')
})

test('saved images get a valid file name', () => {
  assert.equal(imageName('3br_cad.jpg', 'Master Bedroom'), '3br_cad - Master Bedroom.png')
  assert.equal(imageName('a/b: "c".dwg', 'Living, Dining & Kitchen'), 'a b c - Living, Dining & Kitchen.png')
  assert.equal(imageName(undefined, undefined), 'DreamSpace.png')
})

for (const plan of ['3br_cad', 'truoba_render']) {
  const det = JSON.parse(readFileSync(new URL(`./fixtures/${plan}.detection.json`, import.meta.url)))
  const scale = det.stats.scale_ft_per_px * 0.3048
  const layout = { walls: det.walls, openings: det.openings }
  const furniture = planFurniture(det, layout, scale)
  const views = planViews({ rooms: det.rooms, ...layout, furniture, scale })
  const options = { obstacles: tourObstaclesPx(furniture, scale), focus: furnitureFocusPx(furniture, scale), views }
  const tour = planTour(det, layout, 0, 0, scale, options)

  test(`${plan}: every room has a view from inside it, clear of walls`, () => {
    for (const r of det.rooms) {
      const [v] = views.get(r.id)
      assert.ok(pointInPoly(v.x / scale, v.z / scale, poly(r)), r.id)
      assert.ok(Number.isFinite(v.yaw) && v.down > 0)
    }
    assert.ok(firstRoom(det.rooms, views))
  })

  test(`${plan}: the tour rests on each room from inside that room, under its own name`, () => {
    const before = planTour(det, layout, 0, 0, scale, { ...options, views: undefined })
    assert.equal(tour.stops.length, before.stops.length, 'no room lost')
    const reveals = tour.frames.filter((f) => f.kind === 'reveal')
    assert.equal(reveals.length, tour.stops.length)
    reveals.forEach((f, i) => {
      assert.ok(pointInPoly(f.pos.x / scale, f.pos.z / scale, tour.stops[i].pg), tour.stops[i].id)
      assert.equal(f.name, tour.stops[i].name)
    })
  })

  test(`${plan}: with chosen views the tour still only passes walls at doors`, () => {
    const doors = det.openings.filter((o) => o.type === 'door')
    for (const leg of tour.route) {
      for (let k = 1; k < leg.length; k++) {
        const a = leg[k - 1], b = leg[k]
        for (const w of det.walls) {
          const den = (b.x - a.x) * (w.y2 - w.y1) - (b.y - a.y) * (w.x2 - w.x1)
          if (Math.abs(den) < 1e-9) continue
          const t = ((w.x1 - a.x) * (w.y2 - w.y1) - (w.y1 - a.y) * (w.x2 - w.x1)) / den
          const u = ((w.x1 - a.x) * (b.y - a.y) - (w.y1 - a.y) * (b.x - a.x)) / den
          if (t < 0 || t > 1 || u < 0 || u > 1) continue
          const x = a.x + t * (b.x - a.x), y = a.y + t * (b.y - a.y)
          assert.ok(doors.some((d) => Math.hypot(x - d.x, y - d.y) <= (d.width_px || 30) / 2 + 6), `${w.id} crossed at ${Math.round(x)}, ${Math.round(y)}`)
        }
      }
    }
  })
}
