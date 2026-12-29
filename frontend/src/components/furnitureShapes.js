import * as THREE from 'three'
import { mergeVertices } from 'three/examples/jsm/utils/BufferGeometryUtils.js'

/* ─── Shapes for furniture ──────────────────────────────────────────────────
 * Boxes with a bevel that catches the light, cushions, pillows and turned pieces, all in
 * metres and centred on the origin. Texture coordinates are metres too, with U along the
 * longest side, so wood grain and weave keep their real size on every piece.
 * Shapes are kept and shared: a chair is made once, however many stand in the flat. */

const cache = new Map()
const once = (key, make) => {
  if (!cache.has(key)) cache.set(key, make())
  return cache.get(key)
}

// A box whose grid lines crowd towards the edges, where the rounding needs them.
function gridBox(w, h, d, n, ease) {
  const g = new THREE.BoxGeometry(2, 2, 2, n, n, n)
  g.deleteAttribute('uv'); g.deleteAttribute('normal')
  const m = mergeVertices(g, 1e-5), p = m.attributes.position
  const f = (t) => Math.sign(t) * (1 - Math.pow(1 - Math.min(1, Math.abs(t)), ease))
  for (let i = 0; i < p.count; i++) p.setXYZ(i, (f(p.getX(i)) * w) / 2, (f(p.getY(i)) * h) / 2, (f(p.getZ(i)) * d) / 2)
  return m
}

function roundOff(g, w, h, d, r) {
  const p = g.attributes.position, half = [w / 2 - r, h / 2 - r, d / 2 - r], v = new THREE.Vector3(), c = new THREE.Vector3()
  for (let i = 0; i < p.count; i++) {
    v.fromBufferAttribute(p, i)
    c.set(THREE.MathUtils.clamp(v.x, -half[0], half[0]), THREE.MathUtils.clamp(v.y, -half[1], half[1]), THREE.MathUtils.clamp(v.z, -half[2], half[2]))
    v.sub(c)
    if (v.lengthSq() > 1e-12) v.setLength(r)
    p.setXYZ(i, c.x + v.x, c.y + v.y, c.z + v.z)
  }
}

// Smooth normals, then each triangle takes its texture from the side it faces.
// `grain` (0 = x, 1 = y, 2 = z) is the side U runs along; the longest one when not given.
function finish(g, grain) {
  g.computeVertexNormals()
  const out = g.toNonIndexed(), p = out.attributes.position, uv = new Float32Array(p.count * 2)
  g.computeBoundingBox()
  const s = g.boundingBox.getSize(new THREE.Vector3()).toArray()
  const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3()
  for (let i = 0; i < p.count; i += 3) {
    a.fromBufferAttribute(p, i); b.fromBufferAttribute(p, i + 1); c.fromBufferAttribute(p, i + 2)
    const n = b.clone().sub(a).cross(c.clone().sub(a)), abs = [Math.abs(n.x), Math.abs(n.y), Math.abs(n.z)]
    const face = abs.indexOf(Math.max(...abs))
    const [u, v] = [0, 1, 2].filter((k) => k !== face).sort((k, l) => (k === grain ? -1 : l === grain ? 1 : s[l] - s[k]))
    ;[a, b, c].forEach((q, k) => { uv[(i + k) * 2] = q.getComponent(u) + s[0] * 0.37; uv[(i + k) * 2 + 1] = q.getComponent(v) + s[1] * 0.61 })
  }
  out.setAttribute('uv', new THREE.BufferAttribute(uv, 2))
  return out
}

/** A panel or block with slightly rounded edges. */
export const block = (w, h, d, r = 0.004, grain) => once(`b${[w, h, d, r, grain]}`, () => {
  const e = Math.min(r, w * 0.45, h * 0.45, d * 0.45)
  // One flat bevel is enough: the eye only sees the highlight along the edge.
  const g = new THREE.BoxGeometry(w, h, d, 3, 3, 3)
  g.deleteAttribute('uv'); g.deleteAttribute('normal')
  const m = mergeVertices(g, 1e-6), p = m.attributes.position
  const snap = (v, size) => (Math.abs(v) > size / 2 - 1e-6 ? v : Math.sign(v) * (size / 2 - e))
  for (let i = 0; i < p.count; i++) p.setXYZ(i, snap(p.getX(i), w), snap(p.getY(i), h), snap(p.getZ(i), d))
  roundOff(m, w, h, d, e)
  return finish(m, grain)
})

/** An upholstered block: well rounded, its faces swell by `puff` metres; `bend` curls the sides forward. */
export const soft = (w, h, d, { r = 0.05, puff = 0.015, bend = 0, n = 8 } = {}) => once(`s${[w, h, d, r, puff, bend, n]}`, () => {
  const e = Math.min(r, w * 0.48, h * 0.48, d * 0.48)
  const g = gridBox(w, h, d, n, 1.7), p = g.attributes.position
  const at = Array.from({ length: p.count }, (_, i) => [(p.getX(i) / w) * 2, (p.getY(i) / h) * 2, (p.getZ(i) / d) * 2])
  roundOff(g, w, h, d, e)
  const swell = (a, b) => (1 - a * a) * (1 - b * b) * puff
  at.forEach(([x, y, z], i) => {
    const X = p.getX(i) + x ** 3 * swell(y, z), Y = p.getY(i) + y ** 3 * swell(x, z), Z = p.getZ(i) + z ** 3 * swell(x, y)
    p.setXYZ(i, X, Y, Z + bend * X * X)
  })
  return finish(g)
})

/** A stuffed pillow standing in the XY plane: full in the middle, thin at the seam, corners drawn out. */
export const pillow = (w, h, t) => once(`p${[w, h, t]}`, () => {
  const n = 10, g = new THREE.BoxGeometry(2, 2, 2, n, n, 1)
  g.deleteAttribute('uv'); g.deleteAttribute('normal')
  const m = mergeVertices(g, 1e-5), p = m.attributes.position
  const full = (q) => Math.sqrt(Math.max(0, 1 - Math.abs(q) ** 2.6))
  for (let i = 0; i < p.count; i++) {
    const x = Math.sin((p.getX(i) * Math.PI) / 2), y = Math.sin((p.getY(i) * Math.PI) / 2)
    p.setXYZ(i, (x * (1 - 0.07 * (1 - y * y)) * w) / 2, (y * (1 - 0.07 * (1 - x * x)) * h) / 2, (p.getZ(i) * Math.max(0.03, full(x) * full(y)) * t) / 2)
  }
  return finish(m)
})

/** Something turned on a lathe from [radius, height] points; `stretch` makes it oval front to back. */
export const turned = (points, stretch = 1, seg = 24) => once(`t${points.flat()}|${stretch}|${seg}`, () => {
  // Three wants the outside running upwards; profiles may be written either way round.
  const area = points.reduce((s, [r, y], i) => { const [r2, y2] = points[(i + 1) % points.length]; return s + r * y2 - r2 * y }, 0)
  const pts = (area < 0 ? [...points].reverse() : points).map(([r, y]) => new THREE.Vector2(Math.max(r, 1e-4), y))
  const g = new THREE.LatheGeometry(pts, seg).scale(1, 1, stretch), p = g.attributes.position
  for (let i = 0; i < p.count; i++) g.attributes.uv.setXY(i, p.getX(i), p.getZ(i) + p.getY(i))
  return g
})

/** A round rod from the floor point up, `r2` at the bottom. */
export const rod = (r, h, r2 = r) => once(`r${[r, h, r2]}`, () => {
  const g = new THREE.CylinderGeometry(r, r2, h, r > 0.05 ? 28 : 12), uv = g.attributes.uv
  for (let i = 0; i < uv.count; i++) uv.setXY(i, uv.getY(i) * h, uv.getX(i) * r * 6.28)
  return g
})

/** A tube along points (taps, lamp arms). */
export const tube = (points, r) => once(`u${points.flat()}|${r}`, () =>
  new THREE.TubeGeometry(new THREE.CatmullRomCurve3(points.map((q) => new THREE.Vector3(...q))), 14, r, 8))
