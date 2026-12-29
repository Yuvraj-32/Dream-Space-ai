import { useMemo } from 'react'
import * as THREE from 'three'
import { block, soft, pillow, turned, rod, tube } from './furnitureShapes'

/* ─── Static furniture ─────────────────────────────────────────────────────
 * Warm modern: light oak and walnut, beige and off-white fabric, black details.
 * Pieces that must fit a room (bed, sofa, wardrobe, dining, kitchen, bath) are built here to
 * the planner's footprint; loose ones (armchair, coffee table, TV unit, bedside table,
 * bookshelf, plants, vase) are CC0 models, with a simple stand-in until those have loaded.
 * Local frame: width along X, depth along Z, the front faces +Z, the back sits at
 * z = -d/2, the floor is y = 0.
 */

const loader = new THREE.TextureLoader()
// A plain colour until its picture has loaded, and for good if the file is missing.
function mat(color, roughness = 0.75, { map, normal, metres = 1, tint = '#ffffff', ...extra } = {}) {
  const m = new THREE.MeshStandardMaterial({ color, roughness, metalness: 0, ...extra })
  const pic = (name, use) => loader.load(`/furniture/${name}.webp`, (t) => {
    t.wrapS = t.wrapT = THREE.RepeatWrapping
    t.repeat.setScalar(1 / metres)
    t.anisotropy = 4
    use(t)
    m.needsUpdate = true
  }, undefined, () => {})
  if (map) pic(map, (t) => { t.colorSpace = THREE.SRGBColorSpace; m.map = t; m.color.set(tint) })
  if (normal) pic(normal, (t) => { m.normalMap = t; m.normalScale.setScalar(0.5) })
  return m
}
const cloth = (color, roughness = 0.95) => mat(color, roughness, { map: 'linen', normal: 'linen_normal', metres: 0.5, tint: color })
const M = {
  oak: mat('#cbab86', 0.55, { map: 'oak', metres: 1.1 }),
  walnut: mat('#6c4c34', 0.5, { map: 'walnut', metres: 1 }),
  white: mat('#f1ede6', 0.55),
  linen: cloth('#f4efe6'),               // bedding
  shade: cloth('#f4efe6'),               // lamp shades: they glow in the evening (Evening3D.jsx)
  beige: cloth('#d9cbb7'),               // upholstery
  taupe: cloth('#a08c78'),               // throws, cushions
  rug: cloth('#e6dccb', 1),
  black: mat('#24211f', 0.45),
  gap: mat('#15130f', 0.9),
  screen: mat('#0e0f11', 0.18),
  stone: mat('#e4e0d9', 0.3),
  steel: mat('#c4c5c4', 0.32, { metalness: 0.6 }),
  ring: mat('#6f7174', 0.4),
  porcelain: mat('#fbfbf8', 0.16),
  glass: mat('#dce9ea', 0.05, { transparent: true, opacity: 0.22 }),
  leaf: mat('#5f7f4f', 0.9),
  pot: mat('#b9876a', 0.8),
}

export const shadeMat = M.shade

function Part({ g, m, at = [0, 0, 0], rot, scale, flat }) {
  return <mesh geometry={g} material={m} position={at} rotation={rot} scale={scale} castShadow={!flat} receiveShadow />
}
const Box = ({ size, at, m, r, rot, flat, grain }) => <Part g={block(...size, r, grain)} m={m} at={at} rot={rot} flat={flat} />
const Soft = ({ size, at, m, rot, ...shape }) => <Part g={soft(...size, shape)} m={m} at={at} rot={rot} />

/** A loaded model at `scale` (a number or [x, y, z]). */
function Model({ model, scale = 1, at = [0, 0, 0], rot = 0 }) {
  return (
    <group position={at} rotation={[0, rot, 0]} scale={scale}>
      {model.parts.map((p, i) => <Part key={i} g={p.geometry} m={p.material} />)}
    </group>
  )
}

// Four slim tapered legs under a top of size w x d at height h.
function Legs({ w, d, h, inset = 0.05, r = 0.022, m = M.oak }) {
  const x = w / 2 - inset, z = d / 2 - inset
  return [[-x, -z], [x, -z], [-x, z], [x, z]].map(([lx, lz], i) => (
    <Part key={i} g={rod(r, h, r * 0.65)} at={[lx, h / 2, lz]} m={m} />
  ))
}

function Vase({ models, at, scale = 1 }) {
  return models?.vase ? <Model model={models.vase} at={at} scale={scale} /> : null
}

function Bedside({ models }) {
  const t = models?.side_table
  const k = t ? 0.44 / t.size.x : 1, top = t ? t.size.y * k : 0.45
  return (
    <group>
      {t ? <Model model={t} scale={k} /> : <Box size={[0.44, 0.45, 0.36]} at={[0, 0.225, 0]} m={M.oak} />}
      <Part g={turned([[0, 0], [0.055, 0], [0.075, 0.04], [0.078, 0.09], [0.055, 0.15], [0.016, 0.185], [0.012, 0.24]])} at={[0, top, 0]} m={M.porcelain} />
      <Part g={turned([[0.085, 0.36], [0.125, 0.2], [0.122, 0.2], [0.082, 0.358]])} at={[0, top, 0]} m={M.shade} />
      <Part g={turned([[0.084, 0.355], [0, 0.355]])} at={[0, top, 0]} m={M.shade} />
    </group>
  )
}

function Bed({ w, d, variant, models }) {
  const bw = variant?.bedWidth || w
  const stands = variant?.stands ?? 0
  // Bedside tables sit either side of the bed; the bed is centred when there are two.
  const bx = stands === 1 ? -(w - bw) / 2 : 0
  const standX = stands === 2 ? [-(bw / 2 + 0.25), bw / 2 + 0.25] : stands === 1 ? [w / 2 - 0.25] : []
  const channels = Math.round(bw / 0.2), cw = bw / channels, back = -d / 2
  const two = bw > 1.2, sleep = two ? [-bw / 4, bw / 4] : [0]
  return (
    <group>
      <group position={[bx, 0, 0]}>
        <Box size={[bw - 0.24, 0.12, d - 0.34]} at={[0, 0.06, 0]} m={M.gap} />
        <Box size={[bw, 0.17, d - 0.08]} at={[0, 0.2, 0.04]} m={M.oak} r={0.012} />
        {Array.from({ length: channels }, (_, i) => (
          <Soft key={i} size={[cw - 0.002, 0.86, 0.09]} at={[-bw / 2 + cw * (i + 0.5), 0.62, back + 0.046]} m={M.beige} r={0.035} puff={0.008} n={5} />
        ))}
        <Soft size={[bw - 0.06, 0.2, d - 0.14]} at={[0, 0.38, 0.03]} m={M.linen} r={0.06} puff={0.01} />
        <Soft size={[bw + 0.03, 0.2, d * 0.66]} at={[0, 0.42, d * 0.165]} m={M.linen} r={0.07} puff={0.035} n={10} />
        <Soft size={[bw + 0.05, 0.21, 0.5]} at={[0, 0.432, d / 2 - 0.42]} m={M.taupe} r={0.07} puff={0.03} n={10} />
        {sleep.map((x, i) => (
          <Part key={i} g={pillow(Math.min(0.68, bw / sleep.length - 0.06), 0.46, 0.2)} at={[x, 0.63, back + 0.25]} rot={[-0.5, 0, 0]} m={M.linen} />
        ))}
        {sleep.map((x, i) => (
          <Part key={`c${i}`} g={pillow(0.44, 0.44, 0.17)} at={[x * 0.86, 0.64, back + 0.42]} rot={[-0.62, 0, i ? -0.04 : 0.05]} m={M.taupe} />
        ))}
      </group>
      {standX.map((sx, i) => (
        <group key={i} position={[sx, 0, back + 0.22]}><Bedside models={models} /></group>
      ))}
    </group>
  )
}

function Wardrobe({ w, d, h }) {
  const doors = Math.max(2, Math.round(w / 0.5)), side = 0.022, dw = (w - 2 * side) / doors
  return (
    <group>
      <Box size={[w - 0.03, 0.07, d - 0.06]} at={[0, 0.035, -0.02]} m={M.gap} />
      <Box size={[w - 0.01, h - 0.09, d - 0.03]} at={[0, 0.07 + (h - 0.09) / 2, -0.015]} m={M.gap} />
      {[-1, 1].map((s) => <Box key={s} size={[side, h - 0.06, d]} at={[s * (w - side) / 2, 0.06 + (h - 0.06) / 2, 0]} m={M.oak} />)}
      <Box size={[w - 2 * side, side, d]} at={[0, h - side / 2, 0]} m={M.oak} />
      <Box size={[w - 2 * side, side, d]} at={[0, 0.07, 0]} m={M.oak} />
      {Array.from({ length: doors }, (_, i) => {
        // Handles meet at the seam of each pair of doors.
        const x = -w / 2 + side + dw * (i + 0.5)
        return (
          <group key={i}>
            <Box size={[dw - 0.004, h - 0.11, 0.02]} at={[x, 0.084 + (h - 0.11) / 2, d / 2 - 0.012]} m={M.white} r={0.003} />
            <Box size={[0.014, 0.5, 0.02]} at={[x + (i % 2 ? -1 : 1) * (dw / 2 - 0.045), h * 0.5, d / 2 + 0.008]} m={M.black} />
          </group>
        )
      })}
    </group>
  )
}

function Sofa({ w, d }) {
  const arm = 0.2, inner = w - 2 * arm, seats = inner > 1.2 ? 2 : 1, sw = inner / seats, back = -d / 2
  const xs = Array.from({ length: seats }, (_, i) => -inner / 2 + sw * (i + 0.5))
  return (
    <group>
      <Legs w={w - 0.08} d={d - 0.08} h={0.12} r={0.016} m={M.black} />
      <Soft size={[w - 0.04, 0.17, d - 0.04]} at={[0, 0.2, 0]} m={M.beige} r={0.04} puff={0.004} />
      <Soft size={[inner + 0.06, 0.52, 0.2]} at={[0, 0.5, back + 0.11]} m={M.beige} r={0.07} puff={0.01} />
      {[-1, 1].map((s) => <Soft key={s} size={[arm, 0.46, d - 0.02]} at={[s * (w - arm) / 2, 0.35, 0]} m={M.beige} r={0.08} puff={0.012} />)}
      {xs.map((x, i) => <Soft key={i} size={[sw - 0.006, 0.18, d - 0.24]} at={[x, 0.365, 0.105]} m={M.beige} r={0.06} puff={0.03} />)}
      {xs.map((x, i) => <Soft key={`b${i}`} size={[sw - 0.02, 0.42, 0.18]} at={[x, 0.645, back + 0.27]} rot={[-0.16, 0, 0]} m={M.beige} r={0.075} puff={0.035} />)}
      <Part g={pillow(0.46, 0.46, 0.18)} at={[-inner / 2 + 0.24, 0.65, back + 0.43]} rot={[-0.28, 0.22, 0.05]} m={M.taupe} />
      <Part g={pillow(0.42, 0.42, 0.16)} at={[inner / 2 - 0.23, 0.63, back + 0.43]} rot={[-0.28, -0.25, -0.06]} m={M.linen} />
    </group>
  )
}

function Armchair({ w, d, models }) {
  const m = models?.armchair
  if (m) return <Model model={m} scale={Math.min(w / m.size.x, d / m.size.z)} />
  return (
    <group>
      <Legs w={w} d={d} h={0.2} r={0.018} />
      <Soft size={[w, 0.22, d]} at={[0, 0.3, 0]} m={M.beige} />
      <Soft size={[w, 0.5, 0.18]} at={[0, 0.6, -d / 2 + 0.09]} m={M.beige} />
    </group>
  )
}

function CoffeeTable({ w, d, models }) {
  const m = models?.coffee_table
  if (m) return <Model model={m} scale={[w / m.size.x, 0.95, d / m.size.z]} />
  return (
    <group>
      <Box size={[w, 0.035, d]} at={[0, 0.36, 0]} m={M.oak} r={0.01} />
      <Legs w={w} d={d} h={0.345} r={0.018} />
    </group>
  )
}

function TvUnit({ w, d, models }) {
  const m = models?.tv_unit, k = m ? w / m.size.x : 1, top = m ? m.size.y * k : 0.44
  return (
    <group>
      {m ? <Model model={m} scale={k} at={[0, 0, -d / 2 + (m.size.z * k) / 2]} /> : (
        <>
          <Box size={[w, 0.34, d - 0.06]} at={[0, 0.27, 0]} m={M.walnut} r={0.006} />
          <Legs w={w} d={d} h={0.1} r={0.012} m={M.black} />
        </>
      )}
      <Box size={[1.14, 0.65, 0.03]} at={[0, top + 0.4, -d / 2 + 0.14]} m={M.screen} r={0.006} />
      <Box size={[0.4, 0.012, 0.18]} at={[0, top + 0.006, -d / 2 + 0.16]} m={M.black} />
      <Box size={[0.06, 0.1, 0.02]} at={[0, top + 0.05, -d / 2 + 0.13]} m={M.black} />
      <Vase models={models} at={[w / 2 - 0.13, top, -d / 2 + 0.17]} scale={0.8} />
    </group>
  )
}

function Chair({ at, rot, wood = M.oak, cover = M.beige }) {
  return (
    <group position={at} rotation={[0, rot, 0]}>
      {[[-1, 1], [1, 1], [-1, -1], [1, -1]].map(([sx, sz], i) => (
        <Part key={i} g={rod(0.016, 0.44, 0.011)} at={[sx * 0.19, 0.22, sz * 0.18]} rot={[-sz * 0.06, 0, sx * 0.06]} m={wood} />
      ))}
      <Box size={[0.4, 0.03, 0.38]} at={[0, 0.425, 0]} m={wood} r={0.008} />
      <Soft size={[0.46, 0.07, 0.44]} at={[0, 0.465, 0.01]} m={cover} r={0.03} puff={0.012} n={6} />
      {[-1, 1].map((s) => <Part key={s} g={rod(0.012, 0.36)} at={[s * 0.15, 0.6, -0.215]} rot={[-0.12, 0, 0]} m={wood} />)}
      <Soft size={[0.48, 0.28, 0.045]} at={[0, 0.72, -0.235]} rot={[-0.12, 0, 0]} m={cover} r={0.022} puff={0.006} bend={0.9} n={7} />
    </group>
  )
}

function Dining({ variant, models }) {
  const tw = variant?.tableW || 1.2, td = variant?.tableD || 0.8, seats = variant?.seats || 4
  const chairs = []
  const perSide = 2
  for (let i = 0; i < perSide; i++) {
    const x = -tw / 2 + (tw * (i + 0.5)) / perSide
    chairs.push([x, td / 2 + 0.24, Math.PI], [x, -td / 2 - 0.24, 0])
  }
  if (seats === 6) chairs.push([tw / 2 + 0.24, 0, -Math.PI / 2], [-tw / 2 - 0.24, 0, Math.PI / 2])
  return (
    <group>
      <Box size={[tw, 0.035, td]} at={[0, 0.735, 0]} m={M.oak} r={0.012} />
      <Box size={[tw - 0.24, 0.06, td - 0.2]} at={[0, 0.69, 0]} m={M.oak} />
      <Legs w={tw} d={td} h={0.72} r={0.03} inset={0.08} />
      {chairs.map(([x, z, ry], i) => <Chair key={i} at={[x, 0, z]} rot={ry} />)}
      <Vase models={models} at={[tw * 0.06, 0.752, 0]} scale={0.75} />
    </group>
  )
}

const ring = (r) => [[r, 0], [r + 0.004, 0.001], [r + 0.008, 0]]

function Counter({ w, d, variant }) {
  const n = Math.max(1, Math.round(w / 0.6)), fw = w / n, front = d / 2 - 0.03
  const sink = variant?.sink ? { x: -w / 4, w: 0.5, d: 0.36, z: 0.02 } : null
  const hobX = w / 4, top = 0.88, slab = 0.03
  // The worktop leaves a real hole for the sink.
  const slabs = sink ? [
    [-w / 2, sink.x - sink.w / 2, -d / 2, d / 2], [sink.x + sink.w / 2, w / 2, -d / 2, d / 2],
    [sink.x - sink.w / 2, sink.x + sink.w / 2, -d / 2, sink.z - sink.d / 2], [sink.x - sink.w / 2, sink.x + sink.w / 2, sink.z + sink.d / 2, d / 2],
  ] : [[-w / 2, w / 2, -d / 2, d / 2]]
  return (
    <group>
      <Box size={[w - 0.01, 0.1, d - 0.1]} at={[0, 0.05, -0.05]} m={M.gap} />
      <Box size={[w - 0.04, 0.6, d - 0.05]} at={[0, 0.4, -0.025]} m={M.white} />
      <Box size={[w - 0.02, 0.15, 0.01]} at={[0, 0.775, d / 2 - 0.07]} m={M.gap} />
      {[-1, 1].map((s) => <Box key={s} size={[0.018, 0.76, d - 0.03]} at={[s * (w / 2 - 0.009), 0.48, -0.015]} m={M.oak} />)}
      {Array.from({ length: n }, (_, i) => {
        const x = -w / 2 + fw * (i + 0.5)
        // Drawers and doors take turns; a shadow gap under the worktop is the handle.
        const rows = i % 2 ? [[0.11, 0.7]] : [[0.11, 0.34], [0.454, 0.356]]
        return rows.map(([y, h], k) => <Box key={`${i}${k}`} size={[fw - 0.004, h - 0.004, 0.02]} at={[x, y + h / 2, front + 0.012]} m={M.oak} r={0.003} grain={0} />)
      })}
      {slabs.map(([x1, x2, z1, z2], i) => <Box key={`s${i}`} size={[x2 - x1, slab, z2 - z1]} at={[(x1 + x2) / 2, top - slab / 2 + 0.01, (z1 + z2) / 2]} m={M.stone} r={sink ? 0.0005 : 0.004} />)}
      {sink && (
        <group position={[sink.x, top, sink.z]}>
          <Box size={[sink.w, 0.01, sink.d]} at={[0, -0.13, 0]} m={M.steel} />
          {[-1, 1].map((s) => <Box key={s} size={[0.006, 0.13, sink.d]} at={[s * sink.w / 2, -0.065, 0]} m={M.steel} />)}
          {[-1, 1].map((s) => <Box key={`z${s}`} size={[sink.w, 0.13, 0.006]} at={[0, -0.065, s * sink.d / 2]} m={M.steel} />)}
          <Part g={tube([[0, 0, 0], [0, 0.22, 0], [0, 0.31, 0.04], [0, 0.31, 0.13], [0, 0.24, 0.16]], 0.011)} at={[0, 0.01, -sink.d / 2 - 0.05]} m={M.black} />
        </group>
      )}
      {variant?.hob && (
        <group position={[hobX, top + 0.01, 0]}>
          <Box size={[0.56, 0.008, 0.48]} at={[0, 0.004, 0]} m={M.screen} r={0.002} />
          {[[-0.14, -0.11, 0.07], [0.14, -0.11, 0.085], [-0.14, 0.11, 0.085], [0.14, 0.11, 0.06]].map(([x, z, r], i) => (
            <Part key={i} g={turned(ring(r))} at={[x, 0.008, z]} m={M.ring} flat />
          ))}
          <Box size={[0.56, 0.5, 0.024]} at={[0, -0.49, front + 0.014]} m={M.screen} r={0.004} />
          <Box size={[0.44, 0.014, 0.02]} at={[0, -0.29, front + 0.05]} m={M.steel} />
        </group>
      )}
    </group>
  )
}

function Fridge({ w, d, h }) {
  const split = h * 0.36, dz = d / 2 - 0.03
  return (
    <group>
      <Box size={[w, h - 0.03, d - 0.07]} at={[0, 0.03 + (h - 0.03) / 2, -0.035]} m={M.black} />
      <Box size={[w, split - 0.05, 0.06]} at={[0, 0.045 + (split - 0.05) / 2, dz]} m={M.steel} r={0.012} />
      <Box size={[w, h - split - 0.005, 0.06]} at={[0, split + (h - split) / 2, dz]} m={M.steel} r={0.012} />
      <Box size={[0.02, 0.5, 0.025]} at={[w / 2 - 0.07, split + 0.36, d / 2 + 0.015]} m={M.black} />
      <Box size={[0.02, 0.32, 0.025]} at={[w / 2 - 0.07, split - 0.24, d / 2 + 0.015]} m={M.black} />
    </group>
  )
}

function Wc({ d }) {
  const back = -d / 2
  return (
    <group>
      <Part g={turned([[0.12, 0], [0.125, 0.02], [0.13, 0.18], [0.17, 0.34], [0.182, 0.39], [0.176, 0.4], [0, 0.4]], 1.36, 28)} at={[0, 0, 0.09]} m={M.porcelain} />
      <Soft size={[0.24, 0.39, 0.34]} at={[0, 0.195, back + 0.18]} m={M.porcelain} r={0.04} puff={0} n={6} />
      <Part g={turned([[0, 0.032], [0.17, 0.03], [0.185, 0.02], [0.186, 0.004], [0.18, 0]], 1.36, 28)} at={[0, 0.405, 0.09]} m={M.white} />
      <Soft size={[0.37, 0.42, 0.17]} at={[0, 0.6, back + 0.087]} m={M.porcelain} r={0.03} puff={0} n={6} />
      <Part g={turned([[0, 0.006], [0.03, 0.006], [0.032, 0]])} at={[0, 0.81, back + 0.087]} m={M.steel} />
    </group>
  )
}

function Basin({ w, d }) {
  const back = -d / 2
  return (
    <group>
      <Box size={[w, 0.42, d - 0.02]} at={[0, 0.52, -0.01]} m={M.oak} />
      <Box size={[w - 0.02, 0.006, 0.004]} at={[0, 0.53, d / 2 - 0.02]} m={M.gap} />
      <Box size={[w + 0.01, 0.025, d]} at={[0, 0.745, 0]} m={M.stone} />
      <Part g={turned([[0, 0.02], [0.12, 0.03], [0.165, 0.11], [0.172, 0.115], [0.178, 0.108], [0.14, 0.01], [0.12, 0], [0, 0]], 0.9, 28)} at={[0, 0.758, 0.03]} m={M.porcelain} />
      <Part g={tube([[0, 0, 0], [0, 0.2, 0], [0, 0.26, 0.03], [0, 0.25, 0.1]], 0.01)} at={[0, 0.757, back + 0.05]} m={M.black} />
    </group>
  )
}

function Shower({ w, d }) {
  const back = -d / 2, side = w / 2 - 0.01
  return (
    <group>
      <Box size={[w, 0.04, d]} at={[0, 0.02, 0]} m={M.porcelain} r={0.01} />
      <Box size={[0.4, 0.004, 0.05]} at={[0, 0.042, back + 0.12]} m={M.steel} flat />
      <Part g={block(0.008, 1.95, d - 0.02, 0.001)} at={[side, 1.015, 0]} m={M.glass} flat />
      {[0.045, 1.99].map((y) => <Box key={y} size={[0.02, 0.02, d]} at={[side, y, 0]} m={M.black} />)}
      {[-1, 1].map((s) => <Box key={s} size={[0.02, 1.95, 0.02]} at={[side, 1.015, s * (d / 2 - 0.01)]} m={M.black} />)}
      <Part g={tube([[0, 1.0, 0], [0, 1.6, 0], [0, 2.08, 0.01], [0, 2.14, 0.08], [0, 2.14, 0.3]], 0.01)} at={[0, 0, back + 0.04]} m={M.black} />
      <Part g={turned([[0, 0.012], [0.1, 0.01], [0.105, 0], [0, 0]])} at={[0, 2.11, back + 0.34]} m={M.black} />
      <Box size={[0.24, 0.05, 0.05]} at={[0, 1.05, back + 0.04]} m={M.black} />
    </group>
  )
}

function Desk({ w, d }) {
  return (
    <group>
      <Box size={[w, 0.03, d]} at={[0, 0.735, 0]} m={M.oak} r={0.008} />
      {[-1, 1].map((s) => (
        <group key={s} position={[s * (w / 2 - 0.06), 0, 0]}>
          {[-1, 1].map((k) => <Box key={k} size={[0.025, 0.72, 0.025]} at={[0, 0.36, k * (d / 2 - 0.05)]} m={M.black} />)}
          <Box size={[0.025, 0.025, d - 0.1]} at={[0, 0.0125, 0]} m={M.black} />
        </group>
      ))}
      <group position={[0, 0.75, -0.02]}>
        <Box size={[0.32, 0.014, 0.22]} at={[0, 0.008, 0]} m={M.steel} />
        <Box size={[0.32, 0.21, 0.008]} at={[0, 0.115, -0.135]} rot={[-0.22, 0, 0]} m={M.screen} />
      </group>
      <group position={[w / 2 - 0.15, 0.75, -d / 2 + 0.13]}>
        <Part g={turned([[0, 0.014], [0.065, 0.012], [0.07, 0]])} m={M.black} />
        <Part g={tube([[0, 0, 0], [0, 0.24, 0], [0, 0.34, 0.03], [0, 0.35, 0.12]], 0.007)} m={M.black} />
        <Part g={turned([[0.03, 0.05], [0.065, 0], [0.062, 0], [0.027, 0.048]])} at={[0, 0.305, 0.13]} m={M.black} />
      </group>
      <Chair at={[0, 0, d / 2 + 0.16]} rot={Math.PI} wood={M.black} />
    </group>
  )
}

function Bookshelf({ w, d, h, models }) {
  const m = models?.bookshelf
  if (m) return <Model model={m} scale={[w / m.size.x, 1.08, d / m.size.z]} />
  const shelves = 5
  return (
    <group>
      {[-1, 1].map((s) => <Box key={s} size={[0.025, h, d]} at={[s * (w / 2 - 0.0125), h / 2, 0]} m={M.oak} />)}
      {Array.from({ length: shelves + 1 }, (_, i) => (
        <Box key={i} size={[w - 0.05, 0.025, d]} at={[0, ((h - 0.025) * i) / shelves + 0.0125, 0]} m={M.oak} />
      ))}
    </group>
  )
}

function Plant({ w, h, models }) {
  const m = h > 1.05 ? models?.plant_tall : models?.plant_low
  // Leaves may reach a little past the footprint, never into the wall behind it.
  if (m) return <Model model={m} scale={Math.min(h / m.size.y, (w + 0.08) / Math.max(m.size.x, m.size.z))} />
  const top = h - 0.4
  return (
    <group>
      <Part g={rod(w * 0.38, 0.4, w * 0.28)} at={[0, 0.2, 0]} m={M.pot} />
      {[[0, 0.55, 0, 0.42], [-0.35, 0.4, 0.15, 0.3], [0.32, 0.45, -0.12, 0.32], [0.05, 0.85, 0.05, 0.3]].map(([x, y, z, r], i) => (
        <mesh key={i} position={[x * w * 0.8, 0.4 + top * y, z * w * 0.8]} material={M.leaf} castShadow>
          <icosahedronGeometry args={[Math.max(0.1, r * Math.min(w * 1.1, top * 0.9)), 1]} />
        </mesh>
      ))}
    </group>
  )
}

function Rug({ w, d }) {
  return (
    <group>
      <Box size={[w, 0.01, d]} at={[0, 0.005, 0]} m={M.taupe} flat />
      <Box size={[w - 0.08, 0.012, d - 0.08]} at={[0, 0.0065, 0]} m={M.rug} flat />
    </group>
  )
}

function Bistro({ w }) {
  return (
    <group>
      <Part g={turned([[0, 0.02], [0.29, 0.02], [0.3, 0.012], [0.29, 0], [0, 0]], 1, 32)} at={[0, 0.71, 0]} m={M.oak} />
      <Part g={rod(0.018, 0.7)} at={[0, 0.36, 0]} m={M.black} />
      <Part g={turned([[0, 0.03], [0.03, 0.028], [0.19, 0.012], [0.2, 0]], 1, 32)} m={M.black} />
      {[-1, 1].map((s) => <Chair key={s} at={[s * (w / 2 - 0.2), 0, 0]} rot={-s * Math.PI / 2} wood={M.black} cover={M.linen} />)}
    </group>
  )
}

const PIECES = {
  bed: Bed, wardrobe: Wardrobe, sofa: Sofa, armchair: Armchair, coffee_table: CoffeeTable,
  tv: TvUnit, dining: Dining, counter: Counter, fridge: Fridge, wc: Wc, basin: Basin,
  shower: Shower, desk: Desk, bookshelf: Bookshelf, plant: Plant, rug: Rug, bistro: Bistro,
}

/** Renders planned furniture; (ox, oz) is the world offset of plan metres,
 *  `models` the loaded CC0 pieces (null until they are there). */
export default function Furniture3D({ items, ox, oz, models }) {
  const pieces = useMemo(() => items.map((it) => ({ it, Piece: PIECES[it.kind] })).filter((p) => p.Piece), [items])
  return (
    <group position={[-ox, 0, -oz]}>
      {pieces.map(({ it, Piece }) => (
        <group key={it.id} position={[it.x, 0, it.z]} rotation={[0, it.yaw, 0]}>
          <Piece w={it.w} d={it.d} h={it.h} variant={it.variant} models={models} />
        </group>
      ))}
    </group>
  )
}
