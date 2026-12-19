import test from 'node:test'
import assert from 'node:assert/strict'
import { doubtOf, doubtful, doubtText, inPlan, SETTLED } from '../src/components/openingDoubts.js'

const op = (id, confidence, extra = {}) => ({
  id, type: 'window', doubt: doubtOf({ confidence, confidence_level: 'medium', ...extra }), possible: !!extra.possible,
})

test('sure openings and JPG plans without scores raise no doubt', () => {
  assert.equal(doubtOf({ type: 'door', confidence: 0.97, confidence_level: 'high' }), null)
  assert.equal(doubtOf({ type: 'door' }), null)
})

test('doubtful ones least certain first, settled ones left out', () => {
  const list = [op('a', 0.7), op('b', 0.4), { id: 'c', type: 'door', doubt: null }]
  assert.deepEqual(doubtful(list).toCheck.map(o => o.id), ['b', 'a'])
})

test('suggestions are kept apart, likely doors first', () => {
  const list = [op('a', 0.1, { possible: true }), op('b', 0.05, { possible: true, maybe: 'door' }), op('c', 0.5)]
  const { toCheck, possible } = doubtful(list)
  assert.deepEqual([toCheck.map(o => o.id), possible.map(o => o.id)], [['c'], ['b', 'a']])
})

test('adding a suggestion puts it in the plan and stops asking', () => {
  const o = { ...op('a', 0.1, { possible: true }), ...SETTLED }
  assert.equal(inPlan(o), true)
  assert.equal(doubtful([o]).toCheck.length + doubtful([o]).possible.length, 0)
})

test('the text names the other type only when it really differs', () => {
  assert.equal(doubtText(op('a', 0.4, { maybe: 'door' })), 'This window may be a door')
  assert.equal(doubtText(op('a', 0.4)), 'Check this window')
  assert.equal(doubtText(op('a', 0.1, { possible: true, maybe: 'door' })), 'Possible door')
  assert.equal(doubtText({ ...op('a', 0.4, { maybe: 'door' }), type: 'door' }), 'Check this door')
})
