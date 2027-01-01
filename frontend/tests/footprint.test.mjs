import test from 'node:test'
import assert from 'node:assert/strict'
import { buildingFootprint } from '../src/components/footprint.js'

// 100 px = 1 m, on a 10 x 8 m rectangle
const outline = (pts) => pts.map(([x1, y1], i) => {
  const [x2, y2] = pts[(i + 1) % pts.length]
  return { id: `w${i}`, x1, y1, x2, y2 }
})
const plan = (walls, rooms = []) => buildingFootprint({ walls, rooms, cx: 500, cy: 400, scale: 0.01, width: 10, depth: 8 })
const area = (rects) => rects.reduce((t, [a, b, c, d]) => t + (c - a) * (d - b), 0)
const covers = (rects, x, z) => rects.some(([a, b, c, d]) => x >= a && x <= c && z >= b && z <= d)
const L = [[0, 0], [1000, 0], [1000, 400], [500, 400], [500, 800], [0, 800]]

test('a plain rectangular home keeps its one rectangle', () => {
  assert.equal(plan(outline([[0, 0], [1000, 0], [1000, 800], [0, 800]])), null)
})

test('an L-shaped home has no floor in its open corner', () => {
  const rects = plan(outline(L))
  assert.ok(Math.abs(area(rects) - 60) < 2.5, `${area(rects)}`)
  assert.ok(covers(rects, -2, 2) && covers(rects, 3, -2) && !covers(rects, 3, 2))
})

test('a gap as wide as a door does not let the floor leak out', () => {
  const walls = outline(L).filter((w) => w.id !== 'w0').concat({ id: 'a', x1: 0, y1: 0, x2: 400, y2: 0 }, { id: 'b', x1: 500, y1: 0, x2: 1000, y2: 0 })
  assert.ok(Math.abs(area(plan(walls)) - 60) < 2.5)
})

test('an open terrace that is a room keeps its floor', () => {
  const terrace = { polygon: [[500, 400], [800, 400], [800, 800], [500, 800]] }
  const rects = plan(outline(L), [terrace])
  assert.ok(covers(rects, 1, 2) && !covers(rects, 4.5, 3))
})

test('walls that enclose nothing fall back to the rectangle', () => {
  assert.equal(plan([{ id: 'w', x1: 0, y1: 0, x2: 1000, y2: 0 }]), null)
})
