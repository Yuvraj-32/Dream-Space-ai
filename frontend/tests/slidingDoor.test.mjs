import test from 'node:test'
import assert from 'node:assert/strict'
import { isSliding, slidingPanels, switchStyle } from '../src/components/slidingDoor.js'

const covered = ps => {
  let total = 0, end = 0
  for (const p of [...ps].sort((a, b) => a.from - b.from)) {
    total += Math.max(0, p.to - Math.max(end, p.from))
    end = Math.max(end, p.to)
  }
  return total
}

test('closed panels cover the whole opening and stay inside it', () => {
  for (const n of [2, 3, 4]) {
    const ps = slidingPanels(n)
    assert.equal(ps.length, n)
    assert.ok(Math.abs(covered(ps) - 1) < 1e-9)
    assert.ok(Math.min(...ps.map(p => p.from)) >= -1e-9 && Math.max(...ps.map(p => p.to)) <= 1 + 1e-9)
  }
})

test('open panels leave a way through, and panels in front of each other use different tracks', () => {
  for (const n of [2, 3, 4]) {
    const ps = slidingPanels(n, 1)
    assert.ok(covered(ps) < 0.75, `${n} panels`)
    for (const a of ps) for (const b of ps) {
      if (a !== b && Math.min(a.to, b.to) - Math.max(a.from, b.from) > 0.1) assert.notEqual(a.track, b.track)
    }
  }
})

test('odd panel counts from a drawing still give a sensible door', () => {
  assert.equal(slidingPanels(undefined).length, 2)
  assert.equal(slidingPanels(11).length, 4)
})

test('switching style and back', () => {
  const door = { type: 'door', leaves: 1 }
  const slide = switchStyle(door, 1.8)
  assert.ok(isSliding(slide) && slide.leaves === 2 && switchStyle(door, 3.2).leaves === 4)
  const back = switchStyle(slide, 0.9)
  assert.ok(!isSliding(back) && back.leaves === 1)
  assert.equal(isSliding({ type: 'window', door_style: 'sliding' }), false)
})
