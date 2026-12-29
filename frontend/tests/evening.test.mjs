// The evening lights: where they go and what they light. Run: npm test
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { ceilingSpots, planLamps } from '../src/components/evening.js'
import { worldRooms, pointInPoly } from '../src/components/interior.js'
import { buildLightVolume } from '../src/components/lightVolume.js'

const room = (pg, type = 'bedroom', label = '') => worldRooms([{ id: 'r', type, label, polygon: pg }], 0, 0, 1)[0]
const rect = (w, d) => [[0, 0], [w, 0], [w, d], [0, d]]

test('ceiling lights: an even grid, at least one, never more than nine', () => {
  assert.deepEqual(ceilingSpots(room(rect(4.4, 4.4))), [[1.1, 1.1], [1.1, 3.3000000000000003], [3.3000000000000003, 1.1], [3.3000000000000003, 3.3000000000000003]])
  assert.equal(ceilingSpots(room(rect(1.2, 1.5))).length, 1)
  assert.ok(ceilingSpots(room(rect(20, 15))).length <= 9)
})

test('an L-shaped room gets lights only inside it', () => {
  const l = room([[0, 0], [6, 0], [6, 2], [2, 2], [2, 6], [0, 6]])
  const spots = ceilingSpots(l)
  assert.ok(spots.length >= 2)
  for (const [x, z] of spots) assert.ok(pointInPoly(x, z, l.pg))
})

test('no ceiling light over an open terrace; bedside lamps stand beside the bed', () => {
  assert.equal(planLamps([room(rect(4, 4), 'outdoor', 'Terrace')]).length, 0)
  const bed = { kind: 'bed', x: 12, z: 13, yaw: Math.PI / 2, w: 2.6, d: 2, variant: { bedWidth: 1.6, stands: 2 } }
  const shades = planLamps([], [bed], 10, 10)
  assert.equal(shades.length, 2)
  // yaw 90 degrees: the headboard is towards -x, the tables lie along z
  assert.ok(shades.every((s) => Math.abs(s.x - (2 - 0.78)) < 1e-9))
  assert.ok(Math.abs(Math.abs(shades[0].z - shades[1].z) - 2.1) < 1e-9)
})

test('lamps light their own room, not the one behind the wall, and windows give nothing at night', () => {
  const wall = (x1, z1, x2, z2) => ({ x1, z1, x2, z2, thickness: 0.2 })
  const input = {
    walls: [wall(0, 0, 8, 0), wall(8, 0, 8, 4), wall(8, 4, 0, 4), wall(0, 4, 0, 0), wall(4, 0, 4, 4)], doors: [], height: 3,
    windows: [{ x: 8, z: 2, ux: 0, uz: 1, width: 2, sill: 0.9, head: 2.1, thickness: 0.2, sides: [1, -1] }],
    spaceAt: (x, z) => (x > 0 && x < 8 && z > 0 && z < 4 ? 'in' : 'out'),
  }
  const v = buildLightVolume({ ...input, lamps: [{ kind: 'ceiling', x: 2, z: 2, y: null, power: 8 }] })
  const soft = (x, z) => {
    const i = Math.floor(((x - v.min[0]) / v.size[0]) * v.nx), k = Math.floor(((z - v.min[1]) / v.size[1]) * v.nz)
    return v.data[(k * v.nx + i) * 4 + 3]
  }
  assert.ok(soft(2, 2) > 2 * soft(6, 2), `${soft(2, 2)} ${soft(6, 2)}`)
  assert.ok(v.data.every(Number.isFinite))
  const day = buildLightVolume(input)
  assert.deepEqual(day.data, buildLightVolume({ ...input, lamps: null }).data)
})

test('high quality keeps plain colours: lightFor undoes the neutral tone curve', async () => {
  const { lightFor } = await import('../src/components/photoLook.js')
  const neutral = (c, exposure) => {                              // three's NeutralToneMapping
    c = c.map((v) => v * exposure)
    const x = Math.min(...c), off = x < 0.08 ? x - 6.25 * x * x : 0.04
    c = c.map((v) => v - off)
    const peak = Math.max(...c)
    if (peak < 0.76) return c
    const d = 0.24, top = 1 - (d * d) / (peak + d - 0.76), g = 1 - 1 / (0.15 * (peak - top) + 1)
    return c.map((v) => ((v * top) / peak) * (1 - g) + top * g)
  }
  for (const c of [[0.905, 0.88, 0.84], [0.011, 0.014, 0.022], [0.3, 0.5, 0.7], [0.85, 0.7, 0.3], [0, 0, 0]]) {
    neutral(lightFor(c, 0.9), 0.9).forEach((v, i) => assert.ok(Math.abs(v - c[i]) < 1e-6, `${c} -> ${v}`))
  }
})
