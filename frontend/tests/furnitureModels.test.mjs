// The furniture's shapes and the CC0 model files. Run: npm test
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'
import * as THREE from 'three'
import { block, soft, pillow, turned, rod } from '../src/components/furnitureShapes.js'

const size = (g) => { g.computeBoundingBox(); return g.boundingBox.getSize(new THREE.Vector3()).toArray() }
const near = (a, b, tol) => a.every((v, i) => Math.abs(v - b[i]) <= tol)
// Volume from the triangles: positive only when they all face outwards.
const volume = (g) => {
  const q = g.index ? g.toNonIndexed() : g, p = q.attributes.position, [a, b, c] = [0, 0, 0].map(() => new THREE.Vector3())
  let v = 0
  for (let i = 0; i < p.count; i += 3) v += a.fromBufferAttribute(p, i).dot(b.fromBufferAttribute(p, i + 1).cross(c.fromBufferAttribute(p, i + 2))) / 6
  return v
}
const sound = (g) => {
  for (const name of ['position', 'normal', 'uv']) assert.ok(g.attributes[name].array.every(Number.isFinite), `${name} has no gaps`)
}

test('a block has exactly the size asked for and faces outwards', () => {
  for (const s of [[1.6, 0.035, 0.9], [0.014, 0.5, 0.02], [0.5, 2.1, 0.022]]) {
    const g = block(...s, 0.01)
    sound(g)
    assert.ok(near(size(g), s, 1e-6), `${size(g)}`)
    const v = volume(g), full = s[0] * s[1] * s[2]
    assert.ok(v > full * 0.6 && v <= full * 1.0001)
  }
})

test('texture coordinates are metres, with the grain along the longest side or where asked', () => {
  const span = (g, k) => { const a = g.attributes.uv.array.filter((_, i) => i % 2 === k); return Math.max(...a) - Math.min(...a) }
  const top = block(1.6, 0.03, 0.9)
  assert.ok(Math.abs(span(top, 0) - 1.6) < 0.05)
  const door = block(0.6, 0.7, 0.02, 0.003, 0)
  assert.ok(span(door, 0) < span(door, 1), 'a kitchen door keeps its grain level')
})

test('cushions and pillows swell by no more than their stuffing', () => {
  const s = soft(0.9, 0.18, 0.66, { r: 0.06, puff: 0.03 })
  sound(s)
  assert.ok(near(size(s), [0.9, 0.18, 0.66], 0.0601))
  assert.ok(volume(s) > 0.9 * 0.18 * 0.66 * 0.8)
  const p = pillow(0.46, 0.46, 0.18)
  sound(p)
  assert.ok(near(size(p), [0.46, 0.46, 0.18], 0.001) && volume(p) > 0)
})

test('turned pieces face outwards whichever way the profile is written', () => {
  const up = [[0, 0], [0.3, 0], [0.3, 0.02], [0, 0.02]]
  for (const g of [turned(up), turned([...up].reverse()), rod(0.02, 0.7)]) { sound(g); assert.ok(volume(g) > 0) }
})

test('the same shape is made once', () => {
  assert.equal(block(0.4, 0.03, 0.38, 0.008), block(0.4, 0.03, 0.38, 0.008))
  assert.notEqual(block(0.4, 0.03, 0.38, 0.008), block(0.4, 0.03, 0.39, 0.008))
})

const DIR = new URL('../public/furniture/', import.meta.url)
const glb = (name) => {
  const b = readFileSync(new URL(name, DIR))
  assert.equal(b.toString('latin1', 0, 4), 'glTF')
  assert.equal(b.readUInt32LE(8), b.length)
  return JSON.parse(b.toString('utf8', 20, 20 + b.readUInt32LE(12)))
}

test('every model the app loads is there, light, on the floor and centred, and named in the licence note', () => {
  const src = readFileSync(new URL('../src/components/furnitureModels.js', import.meta.url), 'utf8')
  const names = src.match(/const FILES = \[(.*?)\]/)[1].match(/\w+/g)
  assert.deepEqual(readdirSync(DIR).filter((f) => f.endsWith('.glb')).sort(), names.map((n) => `${n}.glb`).sort())
  const note = readFileSync(new URL('LICENSE.md', DIR), 'utf8')
  for (const n of names) {
    const g = glb(`${n}.glb`), prims = g.meshes.flatMap((m) => m.primitives)
    const tris = prims.reduce((s, p) => s + g.accessors[p.indices].count / 3, 0)
    assert.ok(tris <= 12000, `${n}: ${tris} triangles`)
    const pos = prims.map((p) => g.accessors[p.attributes.POSITION])
    const lo = [0, 1, 2].map((k) => Math.min(...pos.map((a) => a.min[k]))), hi = [0, 1, 2].map((k) => Math.max(...pos.map((a) => a.max[k])))
    assert.ok(Math.abs(lo[1]) < 1e-3, `${n} stands on the floor`)
    assert.ok(Math.abs(lo[0] + hi[0]) < 1e-3 && Math.abs(lo[2] + hi[2]) < 1e-3, `${n} is centred`)
    assert.ok(note.includes(`\`${n}.glb\``), `${n} is in LICENSE.md`)
  }
})
