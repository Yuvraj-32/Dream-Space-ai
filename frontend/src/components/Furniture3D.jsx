import { useMemo } from 'react'
import * as THREE from 'three'

/* ─── Static furniture models ──────────────────────────────────────────────
 * Simple, light pieces built from primitives (no model files to download),
 * sized from the planner's footprint. Local frame: width along X, depth
 * along Z, the front faces +Z, the back sits at z = -d/2, the floor is y = 0.
 */

const mat = (color, roughness = 0.75, extra = {}) => new THREE.MeshStandardMaterial({ color, roughness, metalness: 0, ...extra })
const M = {
  oak: mat('#b48a5f', 0.6),
  walnut: mat('#7a5638', 0.55),
  white: mat('#f3efe8', 0.7),
  linen: mat('#e9e2d6', 0.9),
  fabric: mat('#8f9a8c', 0.95),          // sage sofa
  terracotta: mat('#b8553a', 0.9),
  charcoal: mat('#33302c', 0.6),
  screen: mat('#141414', 0.25),
  stone: mat('#5c5853', 0.4),
  steel: mat('#c9c9c6', 0.35, { metalness: 0.4 }),
  porcelain: mat('#fbfbf8', 0.2),
  rug: mat('#d9c6a5', 1),
  leaf: mat('#5f7f4f', 0.9),
  pot: mat('#c47a55', 0.8),
  glass: mat('#cfe3e6', 0.1, { transparent: true, opacity: 0.35 }),
  tile: mat('#e7ece9', 0.5),
}

function Box({ size, at, m }) {
  return (
    <mesh position={at} material={m} castShadow receiveShadow>
      <boxGeometry args={size} />
    </mesh>
  )
}

function Cyl({ r, h, at, m, r2 }) {
  return (
    <mesh position={at} material={m} castShadow receiveShadow>
      <cylinderGeometry args={[r, r2 ?? r, h, 20]} />
    </mesh>
  )
}

// Four slim legs under a top of size w x d at height h.
function Legs({ w, d, h, inset = 0.05, r = 0.022, m = M.walnut }) {
  const x = w / 2 - inset, z = d / 2 - inset
  return [[-x, -z], [x, -z], [-x, z], [x, z]].map(([lx, lz], i) => (
    <Cyl key={i} r={r} h={h} at={[lx, h / 2, lz]} m={m} />
  ))
}

function Bed({ w, d, variant }) {
  const bw = variant?.bedWidth || w
  const stands = variant?.stands ?? 0
  // Nightstands sit either side of the bed; the bed is centred when there are two.
  const bx = stands === 1 ? -(w - bw) / 2 : 0
  const standX = stands === 2 ? [-(bw / 2 + 0.25), bw / 2 + 0.25] : stands === 1 ? [w / 2 - 0.25] : []
  return (
    <group>
      <group position={[bx, 0, 0]}>
        <Box size={[bw, 0.28, d]} at={[0, 0.14, 0]} m={M.oak} />
        <Box size={[bw - 0.06, 0.2, d - 0.1]} at={[0, 0.38, 0.03]} m={M.white} />
        <Box size={[bw + 0.04, 1.0, 0.07]} at={[0, 0.5, -d / 2 + 0.035]} m={M.walnut} />
        <Box size={[bw - 0.04, 0.06, d * 0.58]} at={[0, 0.51, d * 0.19]} m={M.terracotta} />
        {(bw > 1.2 ? [-bw / 4, bw / 4] : [0]).map((px, i) => (
          <Box key={i} size={[Math.min(0.55, bw / 2 - 0.1), 0.12, 0.34]} at={[px, 0.54, -d / 2 + 0.3]} m={M.linen} />
        ))}
      </group>
      {standX.map((sx, i) => (
        <group key={i} position={[sx, 0, -d / 2 + 0.22]}>
          <Box size={[0.44, 0.5, 0.4]} at={[0, 0.25, 0]} m={M.oak} />
          <Cyl r={0.07} r2={0.1} h={0.25} at={[0, 0.63, 0]} m={M.linen} />
        </group>
      ))}
    </group>
  )
}

function Wardrobe({ w, d, h }) {
  const doors = Math.max(2, Math.round(w / 0.5))
  return (
    <group>
      <Box size={[w, h, d]} at={[0, h / 2, 0]} m={M.white} />
      {Array.from({ length: doors - 1 }, (_, i) => (
        <Box key={i} size={[0.008, h - 0.1, 0.01]} at={[-w / 2 + (w * (i + 1)) / doors, h / 2, d / 2 + 0.002]} m={M.charcoal} />
      ))}
      {Array.from({ length: doors }, (_, i) => {
        // Handles meet at the seam of each pair of doors.
        const dw = w / doors
        const cxDoor = -w / 2 + dw * (i + 0.5)
        return <Box key={`h${i}`} size={[0.015, 0.22, 0.025]} at={[cxDoor + (i % 2 ? -1 : 1) * (dw / 2 - 0.06), h * 0.52, d / 2 + 0.012]} m={M.walnut} />
      })}
    </group>
  )
}

function Sofa({ w, d }) {
  const arm = 0.16
  return (
    <group>
      <Box size={[w, 0.2, d]} at={[0, 0.16, 0]} m={M.fabric} />
      <Box size={[w - 2 * arm, 0.14, d - 0.24]} at={[0, 0.33, 0.1]} m={M.fabric} />
      <Box size={[w, 0.5, 0.22]} at={[0, 0.5, -d / 2 + 0.11]} m={M.fabric} />
      <Box size={[arm, 0.36, d]} at={[-w / 2 + arm / 2, 0.42, 0]} m={M.fabric} />
      <Box size={[arm, 0.36, d]} at={[w / 2 - arm / 2, 0.42, 0]} m={M.fabric} />
      <Box size={[0.38, 0.32, 0.1]} at={[-w / 2 + 0.42, 0.55, -d / 2 + 0.3]} m={M.terracotta} />
      <Box size={[0.38, 0.32, 0.1]} at={[w / 2 - 0.42, 0.55, -d / 2 + 0.3]} m={M.linen} />
      <Legs w={w} d={d} h={0.06} r={0.025} />
    </group>
  )
}

function Armchair({ w, d }) {
  return (
    <group>
      <Box size={[w, 0.22, d]} at={[0, 0.2, 0]} m={M.terracotta} />
      <Box size={[w, 0.45, 0.16]} at={[0, 0.52, -d / 2 + 0.08]} m={M.terracotta} />
      <Box size={[0.12, 0.25, d]} at={[-w / 2 + 0.06, 0.42, 0]} m={M.terracotta} />
      <Box size={[0.12, 0.25, d]} at={[w / 2 - 0.06, 0.42, 0]} m={M.terracotta} />
      <Legs w={w} d={d} h={0.09} r={0.02} />
    </group>
  )
}

function CoffeeTable({ w, d }) {
  return (
    <group>
      <Box size={[w, 0.04, d]} at={[0, 0.4, 0]} m={M.oak} />
      <Box size={[w - 0.1, 0.02, d - 0.1]} at={[0, 0.14, 0]} m={M.walnut} />
      <Legs w={w} d={d} h={0.38} r={0.018} />
    </group>
  )
}

function TvUnit({ w, d }) {
  return (
    <group>
      <Box size={[w, 0.42, d]} at={[0, 0.25, 0]} m={M.walnut} />
      <Legs w={w} d={d} h={0.05} r={0.015} m={M.charcoal} />
      <Box size={[1.2, 0.7, 0.04]} at={[0, 0.46 + 0.4, -d / 2 + 0.12]} m={M.screen} />
      <Box size={[0.3, 0.02, 0.18]} at={[0, 0.47, -d / 2 + 0.12]} m={M.charcoal} />
    </group>
  )
}

function Dining({ w, d, variant }) {
  const tw = variant?.tableW || 1.2, td = variant?.tableD || 0.8, seats = variant?.seats || 4
  const chairs = []
  const perSide = 2
  for (let i = 0; i < perSide; i++) {
    const x = -tw / 2 + (tw * (i + 0.5)) / perSide
    chairs.push([x, td / 2 + 0.3, Math.PI], [x, -td / 2 - 0.3, 0])
  }
  if (seats === 6) chairs.push([tw / 2 + 0.3, 0, -Math.PI / 2], [-tw / 2 - 0.3, 0, Math.PI / 2])
  return (
    <group>
      <Box size={[tw, 0.04, td]} at={[0, 0.75, 0]} m={M.oak} />
      <Legs w={tw} d={td} h={0.73} r={0.025} />
      {chairs.map(([x, z, ry], i) => (
        <group key={i} position={[x, 0, z]} rotation={[0, ry, 0]}>
          <Box size={[0.42, 0.04, 0.42]} at={[0, 0.45, 0]} m={M.walnut} />
          <Box size={[0.42, 0.42, 0.03]} at={[0, 0.68, -0.2]} m={M.walnut} />
          <Legs w={0.42} d={0.42} h={0.44} inset={0.03} r={0.013} />
        </group>
      ))}
    </group>
  )
}

function Counter({ w, d, variant }) {
  return (
    <group>
      <Box size={[w, 0.84, d - 0.02]} at={[0, 0.44, -0.01]} m={M.white} />
      <Box size={[w, 0.08, d - 0.06]} at={[0, 0.04, -0.03]} m={M.charcoal} />
      <Box size={[w + 0.02, 0.04, d]} at={[0, 0.88, 0]} m={M.stone} />
      {Array.from({ length: Math.max(1, Math.round(w / 0.6)) - 1 }, (_, i) => (
        <Box key={i} size={[0.006, 0.7, 0.01]} at={[-w / 2 + (w * (i + 1)) / Math.max(1, Math.round(w / 0.6)), 0.48, d / 2 - 0.01]} m={M.charcoal} />
      ))}
      {variant?.sink && <Box size={[0.5, 0.012, 0.36]} at={[-w / 4, 0.905, 0]} m={M.steel} />}
      {variant?.hob && <Box size={[0.58, 0.012, 0.5]} at={[w / 4, 0.905, 0]} m={M.screen} />}
    </group>
  )
}

function Fridge({ w, d, h }) {
  return (
    <group>
      <Box size={[w, h, d]} at={[0, h / 2, 0]} m={M.steel} />
      <Box size={[w - 0.02, 0.006, 0.01]} at={[0, h * 0.62, d / 2 + 0.003]} m={M.charcoal} />
      <Box size={[0.02, 0.3, 0.03]} at={[w / 2 - 0.08, h * 0.78, d / 2 + 0.015]} m={M.charcoal} />
      <Box size={[0.02, 0.3, 0.03]} at={[w / 2 - 0.08, h * 0.45, d / 2 + 0.015]} m={M.charcoal} />
    </group>
  )
}

function Wc({ d }) {
  return (
    <group>
      <Box size={[0.38, 0.4, 0.16]} at={[0, 0.6, -d / 2 + 0.08]} m={M.porcelain} />
      <Cyl r={0.17} r2={0.13} h={0.4} at={[0, 0.2, 0.08]} m={M.porcelain} />
      <Cyl r={0.19} h={0.03} at={[0, 0.415, 0.08]} m={M.white} />
    </group>
  )
}

function Basin({ w, d }) {
  return (
    <group>
      <Box size={[w, 0.5, d]} at={[0, 0.55, 0]} m={M.oak} />
      <Box size={[w, 0.05, d]} at={[0, 0.82, 0]} m={M.porcelain} />
      <Box size={[0.03, 0.18, 0.03]} at={[0, 0.93, -d / 2 + 0.06]} m={M.steel} />
    </group>
  )
}

function Shower({ w, d }) {
  return (
    <group>
      <Box size={[w, 0.05, d]} at={[0, 0.025, 0]} m={M.tile} />
      <Box size={[0.01, 2.0, d]} at={[w / 2, 1.0, 0]} m={M.glass} />
    </group>
  )
}

function Desk({ w, d }) {
  return (
    <group>
      <Box size={[w, 0.035, d]} at={[0, 0.74, 0]} m={M.oak} />
      <Legs w={w} d={d} h={0.72} r={0.018} m={M.charcoal} />
      <group position={[0, 0, d / 2 + 0.2]} rotation={[0, Math.PI, 0]}>
        <Box size={[0.44, 0.05, 0.42]} at={[0, 0.46, 0]} m={M.charcoal} />
        <Box size={[0.42, 0.42, 0.04]} at={[0, 0.72, -0.2]} m={M.charcoal} />
        <Cyl r={0.025} h={0.42} at={[0, 0.22, 0]} m={M.steel} />
      </group>
      <Cyl r={0.06} r2={0.08} h={0.04} at={[w / 2 - 0.18, 0.78, -d / 2 + 0.15]} m={M.charcoal} />
    </group>
  )
}

function Bookshelf({ w, d, h }) {
  const shelves = 5
  return (
    <group>
      <Box size={[0.03, h, d]} at={[-w / 2 + 0.015, h / 2, 0]} m={M.oak} />
      <Box size={[0.03, h, d]} at={[w / 2 - 0.015, h / 2, 0]} m={M.oak} />
      <Box size={[w, h, 0.02]} at={[0, h / 2, -d / 2 + 0.01]} m={M.oak} />
      {Array.from({ length: shelves + 1 }, (_, i) => (
        <Box key={i} size={[w, 0.025, d]} at={[0, (h * i) / shelves + 0.012, 0]} m={M.oak} />
      ))}
      {Array.from({ length: shelves }, (_, i) => (
        <Box key={`b${i}`} size={[w * 0.6, h / shelves - 0.12, d * 0.7]} at={[(i % 2 ? 0.1 : -0.1) * w, (h * i) / shelves + (h / shelves) / 2 - 0.02, 0]} m={i % 2 ? M.terracotta : M.linen} />
      ))}
    </group>
  )
}

function Plant({ w, h }) {
  const r = w / 2
  const top = h - 0.4
  // A few overlapping leaf clusters read as foliage rather than one ball.
  const clusters = [[0, 0.55, 0, 0.42], [-0.35, 0.4, 0.15, 0.3], [0.32, 0.45, -0.12, 0.32], [0.05, 0.85, 0.05, 0.3], [0.1, 0.3, -0.3, 0.26]]
  return (
    <group>
      <Cyl r={r * 0.75} r2={r * 0.55} h={0.4} at={[0, 0.2, 0]} m={M.pot} />
      <Cyl r={0.015} h={top * 0.6} at={[0, 0.4 + top * 0.3, 0]} m={M.walnut} />
      {clusters.map(([cx, cy, cz, cr], i) => (
        <mesh key={i} position={[cx * r * 1.6, 0.4 + top * cy, cz * r * 1.6]} material={M.leaf} castShadow>
          <icosahedronGeometry args={[Math.max(0.1, cr * Math.min(r * 2.2, top * 0.9)), 1]} />
        </mesh>
      ))}
    </group>
  )
}

function Rug({ w, d }) {
  return <Box size={[w, 0.012, d]} at={[0, 0.006, 0]} m={M.rug} />
}

function Bistro({ w }) {
  return (
    <group>
      <Cyl r={0.3} h={0.03} at={[0, 0.72, 0]} m={M.white} />
      <Cyl r={0.025} h={0.7} at={[0, 0.36, 0]} m={M.charcoal} />
      {[-1, 1].map((s) => (
        <group key={s} position={[s * (w / 2 - 0.22), 0, 0]} rotation={[0, -s * Math.PI / 2, 0]}>
          <Box size={[0.4, 0.04, 0.4]} at={[0, 0.45, 0]} m={M.charcoal} />
          <Box size={[0.4, 0.38, 0.03]} at={[0, 0.66, -0.19]} m={M.charcoal} />
          <Legs w={0.4} d={0.4} h={0.44} inset={0.03} r={0.012} m={M.charcoal} />
        </group>
      ))}
    </group>
  )
}

const PIECES = {
  bed: Bed, wardrobe: Wardrobe, sofa: Sofa, armchair: Armchair, coffee_table: CoffeeTable,
  tv: TvUnit, dining: Dining, counter: Counter, fridge: Fridge, wc: Wc, basin: Basin,
  shower: Shower, desk: Desk, bookshelf: Bookshelf, plant: Plant, rug: Rug, bistro: Bistro,
}

/** Renders planned furniture; (ox, oz) is the world offset of plan metres. */
export default function Furniture3D({ items, ox, oz }) {
  const pieces = useMemo(() => items.map((it) => ({ it, Piece: PIECES[it.kind] })).filter((p) => p.Piece), [items])
  return (
    <group position={[-ox, 0, -oz]}>
      {pieces.map(({ it, Piece }) => (
        <group key={it.id} position={[it.x, 0, it.z]} rotation={[0, it.yaw, 0]}>
          <Piece w={it.w} d={it.d} h={it.h} variant={it.variant} />
        </group>
      ))}
    </group>
  )
}
