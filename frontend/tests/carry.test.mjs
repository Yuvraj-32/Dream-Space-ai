import test from 'node:test'
import assert from 'node:assert/strict'
import { carryFinishes, firstLayout } from '../src/lib/carry.js'
import { withUnsettled } from '../src/components/openingDoubts.js'

test('a saved plan keeps its curved walls, doubts and suggestions', () => {
  const layout = firstLayout({
    walls: [{ id: 'w', x1: 0, y1: 0, x2: 9, y2: 0, wall_type: 'h', curve: 2 }],
    openings: [{ id: 'sure', wall_id: 'w', type: 'door' }, { id: 'unsure', wall_id: 'w', type: 'door', confidence: 0.4, confidence_level: 'low' }],
    possible_openings: [{ id: 'maybe', wall_id: 'w', type: 'window', confidence: 0.2, confidence_level: 'low' }],
  })
  assert.equal(layout.walls[0].curve, 2)
  assert.deepEqual(layout.openings.map((o) => o.id), ['sure', 'unsure'])              // a suggestion is not in the plan
  const back = withUnsettled(layout)
  assert.deepEqual(back.map((o) => [o.id, !!o.doubt, !!o.possible, o.wallId]), [['sure', false, false, 'w'], ['unsure', true, false, 'w'], ['maybe', true, true, 'w']])
  assert.equal('unsettled' in firstLayout({ walls: [], openings: [] }), false)
})

const oak = { materialId: 'oak' }, clay = { materialId: 'clay' }
const w = (id, x1, y1, x2, y2) => ({ id, x1, y1, x2, y2 }), room = (id, x, y, s) => ({ id, polygon: [[x, y], [x + s, y], [x + s, y + s], [x, y + s]] })

test('finishes follow the wall, not its id', () => {
  const from = { walls: [w('wall_0', 0, 0, 400, 0), w('wall_1', 0, 300, 400, 300)] }, to = { walls: [w('wall_0', 0, 302, 400, 302), w('wall_1', 2, 1, 398, 1)] }
  assert.deepEqual(carryFinishes({ wall_0: { front: oak } }, from, to), { wall_1: { front: oak } })
})
test('a wall read the other way round keeps its look on the same side', () => {
  assert.deepEqual(carryFinishes({ a: { front: oak, back: clay } }, { walls: [w('a', 0, 0, 400, 0)] }, { walls: [w('b', 400, 0, 0, 0)] }), { b: { front: clay, back: oak } })
})
test('a wall split in two keeps its look on both parts', () => {
  assert.deepEqual(Object.keys(carryFinishes({ a: { front: oak } }, { walls: [w('a', 0, 0, 400, 0)] }, { walls: [w('b', 0, 0, 180, 0), w('c', 190, 0, 400, 0), w('d', 200, 0, 200, 300)] })), ['b', 'c'])
})
test('a wall that is no longer there loses its look, others are not affected', () => {
  assert.deepEqual(carryFinishes({ a: { front: oak } }, { walls: [w('a', 0, 0, 400, 0)] }, { walls: [w('a', 0, 200, 400, 200)] }), {})
})
test('room floors follow the room, the base floor always stays', () => {
  const s = { floor: clay, 'room:1': oak, 'room:2': clay }
  assert.deepEqual(carryFinishes(s, { rooms: [room(1, 0, 0, 100), room(2, 500, 500, 50)] }, { rooms: [room(1, 300, 0, 100), room(7, 5, 5, 95)] }), { floor: clay, 'room:7': oak })
})
