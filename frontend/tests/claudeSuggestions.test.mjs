import test from 'node:test'
import assert from 'node:assert/strict'
import { checkPayload, priceText, suggestionsFrom } from '../src/components/claudeSuggestions.js'

const op = (id, type, x = 100) => ({ id, type, x, y: 50, width_px: 40, wallId: 'w' })
const said = (id, kind, certainty = 'high', x = 100) => ({ id, kind, certainty, x, y: 50, reason: 'r' })

test('agreement makes no suggestion', () => {
  const r = suggestionsFrom([said('a', 'door')], [op('a', 'door')])
  assert.deepEqual([r.suggestions.length, r.agreed], [0, 1])
})

test('a confident different type can be applied, and disappears once applied', () => {
  const v = [said('a', 'window', 'medium')]
  const [s] = suggestionsFrom(v, [op('a', 'door')]).suggestions
  assert.deepEqual([s.action, s.to], ['retype', 'window'])
  assert.equal(suggestionsFrom(v, [op('a', 'window')]).suggestions.length, 0)
})

test('low certainty, unsure and open passages never offer a one-click change', () => {
  const v = [said('a', 'window', 'low'), said('b', 'nothing', 'low'), said('c', 'unsure'), said('d', 'open_passage')]
  const r = suggestionsFrom(v, ['a', 'b', 'c', 'd'].map(i => op(i, 'door')))
  assert.deepEqual(r.suggestions.map(s => s.action), [null, null, null, null])
})

test('removing is offered only for a confident "nothing here"', () => {
  assert.equal(suggestionsFrom([said('a', 'nothing')], [op('a', 'window')]).suggestions[0].action, 'remove')
})

test('verdicts for moved, deleted or ignored openings are dropped', () => {
  const v = [said('moved', 'window'), said('gone', 'window'), said('ignored', 'window')]
  const r = suggestionsFrom(v, [op('moved', 'door', 160), op('ignored', 'door')], new Set(['ignored']))
  assert.deepEqual([r.suggestions.length, r.stale], [0, 1])
})

test('payload carries the wall direction and skips openings without a wall', () => {
  const walls = [{ id: 'w', x1: 0, y1: 0, x2: 0, y2: 10 }]
  const p = checkPayload([op('a', 'door'), { ...op('b', 'window'), wallId: 'lost' }], walls)
  assert.equal(p.length, 1)
  assert.equal(p[0].angle, Math.PI / 2)
})

test('price text', () => {
  const e = { usd_base: 0.01, usd_per_opening: 0.005 }
  assert.equal(priceText(e, 12), 'about $0.07')
  assert.equal(priceText({ usd_base: 0.0003, usd_per_opening: 0.0001 }, 10), 'less than $0.01')
  assert.equal(priceText(null, 10), null)
})
