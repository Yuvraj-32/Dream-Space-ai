import { memo, useRef, useState, useEffect, useMemo } from 'react'
import { Canvas, useFrame, useThree } from '@react-three/fiber'
import { OrbitControls, Grid, PointerLockControls, ContactShadows } from '@react-three/drei'
import * as THREE from 'three'
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js'

// Suppress internal react-three-fiber / Three.js deprecation warnings
if (typeof window !== 'undefined') {
  const _cw = console.warn
  console.warn = (...args) => {
    if (typeof args[0] === 'string') {
      if (args[0].includes('THREE.Clock')) return
      if (args[0].includes('PCFSoftShadowMap')) return
    }
    _cw(...args)
  }
}

import Icon from './Icon'
import { buildCinematicTour, listEntrances } from './cinematicTour'
import { planFurniture, tourObstaclesPx, furnitureFocusPx } from './furniture'
import { isSliding, slidingPanels } from './slidingDoor'
import { planInterior, openingHeights, frameBoxes, wallThickness, roomAt } from './interior'
import { buildingFootprint } from './footprint'
import { planViews, firstRoom } from './roomViews'
import { roomLabels } from './roomNames'
import { pictureOf, imageName, download } from './saveImage'
import { buildLightVolume } from './lightVolume'
import { planLamps } from './evening'
import { Lamps } from './Evening3D'
import HighQuality from './HighQuality'
import CurvedWalls from './CurvedWalls3D'
import { findCurves, bendRooms } from './curvedWalls'
import { RoomLight, Boxes, Ceilings, Outside, StillShadows, Merged } from './Interior3D'
import Furniture3D from './Furniture3D'
import { useFurnitureModels } from './furnitureModels'
import MaterialSelector from './MaterialSelector'
import { DEFAULT_MATERIAL_ID, DEFAULT_FLOOR_MATERIAL_ID } from '../materials/registry'
import {
  wallFaceMaterials,
  surfaceMaterial,
  useMaterialVersion,
  preloadMaterials,
} from '../materials/wallSurface'
import { setAnisotropy } from '../materials/textureManager'

/* ─── Math Helpers ───────────────────────────────────────────── */
function distToSegment(px, pz, ax, az, bx, bz) {
  const dx = bx - ax
  const dz = bz - az
  const lenSq = dx * dx + dz * dz
  if (lenSq === 0) return Math.hypot(px - ax, pz - az)
  let t = ((px - ax) * dx + (pz - az) * dz) / lenSq
  t = Math.max(0, Math.min(1, t))
  return Math.hypot(px - (ax + t * dx), pz - (az + t * dz))
}

const SCENE_BG = '#f4f1ec'      // the studio background (matches the app's warm UI)
const NIGHT_BG = '#1b2029'      // the same in the evening

/* ─── Slowly spinning placeholder box ───────────────────────── */
function PlaceholderBuilding() {
  const groupRef = useRef(null)

  useFrame((_, delta) => {
    if (groupRef.current) {
      groupRef.current.rotation.y += delta * 0.25
    }
  })

  return (
    <group ref={groupRef}>
      {/* Main body */}
      <mesh castShadow receiveShadow position={[0, 1, 0]}>
        <boxGeometry args={[2, 2, 2]} />
        <meshStandardMaterial
          color="#e9e3da"
          roughness={0.8}
          metalness={0}
        />
      </mesh>

      {/* Wireframe overlay */}
      <mesh position={[0, 1, 0]}>
        <boxGeometry args={[2.01, 2.01, 2.01]} />
        <meshBasicMaterial
          color="#b8553a"
          wireframe
          transparent
          opacity={0.25}
        />
      </mesh>

      {/* Roof slab */}
      <mesh castShadow position={[0, 2.1, 0]}>
        <boxGeometry args={[2.2, 0.12, 2.2]} />
        <meshStandardMaterial
          color="#b8553a"
          roughness={0.6}
          metalness={0}
        />
      </mesh>

      {/* Door cutout illusion */}
      <mesh position={[0, 0.5, 1.02]}>
        <planeGeometry args={[0.5, 1]} />
        <meshBasicMaterial color="#5c564d" />
      </mesh>

      {/* Window left */}
      <mesh position={[-0.6, 1.2, 1.02]}>
        <planeGeometry args={[0.45, 0.35]} />
        <meshStandardMaterial
          color="#bcd3e0"
          emissive="#bcd3e0"
          emissiveIntensity={0.2}
          transparent
          opacity={0.6}
        />
      </mesh>

      {/* Window right */}
      <mesh position={[0.6, 1.2, 1.02]}>
        <planeGeometry args={[0.45, 0.35]} />
        <meshStandardMaterial
          color="#bcd3e0"
          emissive="#bcd3e0"
          emissiveIntensity={0.2}
          transparent
          opacity={0.6}
        />
      </mesh>
    </group>
  )
}

/* ─── Animated ground grid ring ───────────────────────────── */
function GroundGlow() {
  const ref = useRef(null)
  useFrame(({ clock }) => {
    if (ref.current) {
      ref.current.material.opacity = 0.08 + Math.sin(clock.elapsedTime * 1.5) * 0.04
    }
  })
  return (
    <mesh ref={ref} rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.001, 0]}>
      <circleGeometry args={[4, 64]} />
      <meshBasicMaterial color="#b8553a" transparent opacity={0.08} />
    </mesh>
  )
}

const joineryMat = new THREE.MeshStandardMaterial({ color: '#f7f6f3', roughness: 0.55 })     // skirting, window frames
const casingMat = new THREE.MeshStandardMaterial({ color: '#3a2512', roughness: 0.6 })
const glassMat = new THREE.MeshStandardMaterial({ name: 'window glass', color: '#d3e6ea', roughness: 0.05, metalness: 0, transparent: true, opacity: 0.16, depthWrite: false })

/* ─── Extruded Walls rendering with door/window gaps ──────── */
function Walls3D({ walls, openings, cx, cy, scale, wallHeight, onSelectWall, selectedSurface, surfaceCustomizations, showDoors, doorOpenPct, openingSides, curves }) {
  // Re-render as texture maps finish loading, so walls upgrade from their
  // flat fallback to the full PBR material without a manual refresh.
  useMaterialVersion()

  const wall_height = wallHeight ?? 3.0            // live-adjustable ceiling height (m)
  // Doors and windows keep their real height when the ceiling is raised (see interior.js).
  const door_height = openingHeights('door', wall_height).head

  const meshes = []

  walls.forEach((wall) => {
    if (curves?.smooth.has(wall.id)) return           // drawn by CurvedWalls
    const wall_thickness = wallThickness(wall, scale)
    const rawP1x = (wall.x1 - cx) * scale
    const rawP1z = (wall.y1 - cy) * scale
    const p2x = (wall.x2 - cx) * scale
    const p2z = (wall.y2 - cy) * scale

    const dx = p2x - rawP1x
    const dz = p2z - rawP1z
    const rawLen = Math.hypot(dx, dz)
    if (rawLen < 0.05) return

    const ux = dx / rawLen
    const uz = dz / rawLen
    const angle = Math.atan2(dz, dx)

    // Extend both ends by half the wall thickness so perpendicular walls
    // overlap at junctions and fill the corner square (otherwise thin
    // center-line boxes meet at a point and leave a visible gap). Openings
    // are measured from p1x below, so shifting the start keeps them aligned.
    // Where the wall flows on into a curved one there is no corner to fill (curvedWalls.js).
    const [ext1, ext2] = (curves?.ends.get(wall.id) || [null, null]).map((e) => e ?? wall_thickness / 2)
    const p1x = rawP1x - ux * ext1
    const p1z = rawP1z - uz * ext1
    const length = rawLen + ext1 + ext2

    // A flat piece of a curved wall (it has a door) is picked and painted with the whole curve.
    const paint = curves?.paint.get(wall.id) || { id: wall.id, flip: false }
    const isSelected = selectedSurface?.type === 'wall' && selectedSurface?.id === paint.id
    // Each wall stores an independent customization per visible side — 'front'
    // (local +Z) and 'back' (local -Z) — so texturing one face never touches
    // the other. wallFaceMaterials already returns a 6-entry BoxGeometry
    // material array per side; we splice the two arrays together, taking the
    // ±Z (room-facing) slot from each side and the thin edge/cap faces from
    // whichever side is set (front wins) so they aren't left untextured.
    const wallCustom = surfaceCustomizations[paint.id] || {}
    const frontCustom = (paint.flip ? wallCustom.back : wallCustom.front) || {}
    const backCustom = (paint.flip ? wallCustom.front : wallCustom.back) || {}
    // An unpainted wall is one plain colour: one material draws it in one go instead of six.
    const plain = !wallCustom.front && !wallCustom.back
    // Both faces cast shadows: with the inner one alone, sun leaks in along the wall's edges.
    const solid = (mats) => { [].concat(mats).forEach((m) => { m.shadowSide = THREE.DoubleSide }); return mats }
    const faceMats = (segLen, segHeight) => {
      if (plain) return solid(wallFaceMaterials(DEFAULT_MATERIAL_ID, undefined, 1, 1, 1)[4])
      const frontArr = wallFaceMaterials(
        frontCustom.materialId || DEFAULT_MATERIAL_ID, frontCustom.color, segLen, segHeight, wall_thickness
      )
      const backArr = wallFaceMaterials(
        backCustom.materialId || DEFAULT_MATERIAL_ID, backCustom.color, segLen, segHeight, wall_thickness
      )
      const edge = paint.flip ? backArr : frontArr
      return solid([edge[0], edge[1], edge[2], edge[3], frontArr[4], backArr[5]])
    }
    // The clicked face's own normal says which side it is: local -Z = 'back'; the thin
    // edge/cap faces count as 'front' so a click anywhere selects a real, textureable side.
    const sideFromClick = (e) => ((e.face?.normal.z < -0.5) !== paint.flip ? 'back' : 'front')

    // Filter and project openings belonging to this wall
    const wallOpenings = (openings || [])
      .filter((op) => op.wallId === wall.id)
      .map((op) => {
        const op_x = (op.x - cx) * scale
        const op_z = (op.y - cy) * scale
        const dist_from_p1 = (op_x - p1x) * ux + (op_z - p1z) * uz
        const op_width = (op.width_px || 90) * scale
        return {
          t1: Math.max(0, dist_from_p1 - op_width / 2),
          t2: Math.min(length, dist_from_p1 + op_width / 2),
          type: op.type,
          id: op.id,
          hinge_end: op.hinge_end,
          swing_side: op.swing_side,
          leaves: op.leaves,
          door_style: op.door_style,
        }
      })
      .filter((op) => op.t1 < length && op.t2 > 0)
      .sort((a, b) => a.t1 - b.t1)

    let current_t = 0

    wallOpenings.forEach((op, idx) => {
      // 1. Solid wall segment before opening
      if (op.t1 > current_t) {
        const seg_len = op.t1 - current_t
        const mid_t = current_t + seg_len / 2
        const sx = p1x + mid_t * ux
        const sz = p1z + mid_t * uz
        meshes.push(
          <mesh
            key={`${wall.id}-seg-${idx}`}
            castShadow
            receiveShadow
            position={[sx, wall_height / 2, sz]}
            rotation={[0, -angle, 0]}
            material={faceMats(seg_len, wall_height)}
            onClick={(e) => { e.stopPropagation(); onSelectWall?.(paint.id, sideFromClick(e)); }}
          >
            <boxGeometry args={[seg_len, wall_height, wall_thickness]} />
          </mesh>
        )

        if (isSelected) {
          meshes.push(
            <mesh
              key={`${wall.id}-seg-${idx}-glow`}
              position={[sx, wall_height / 2, sz]}
              rotation={[0, -angle, 0]}
            >
              <boxGeometry args={[seg_len + 0.005, wall_height + 0.005, wall_thickness + 0.005]} />
              <meshBasicMaterial color="#b8553a" wireframe opacity={0.35} transparent />
            </mesh>
          )
        }
      }

      // 2. The opening itself
      const seg_len = op.t2 - op.t1
      if (seg_len > 0.02) {
        const mid_t = op.t1 + seg_len / 2
        const sx = p1x + mid_t * ux
        const sz = p1z + mid_t * uz

        if (op.type === 'door') {
          // Lintel above door
          const lintel_h = wall_height - door_height
          const lintel_y = door_height + lintel_h / 2
          meshes.push(
            <mesh
              key={`${wall.id}-door-lintel-${op.id}`}
              castShadow
              receiveShadow
              position={[sx, lintel_y, sz]}
              rotation={[0, -angle, 0]}
              material={faceMats(seg_len, lintel_h)}
              onClick={(e) => { e.stopPropagation(); onSelectWall?.(paint.id, sideFromClick(e)); }}
            >
              <boxGeometry args={[seg_len, lintel_h, wall_thickness]} />
            </mesh>
          )

          if (isSelected) {
            meshes.push(
              <mesh
                key={`${wall.id}-door-lintel-${op.id}-glow`}
                position={[sx, lintel_y, sz]}
                rotation={[0, -angle, 0]}
              >
                <boxGeometry args={[seg_len + 0.005, lintel_h + 0.005, wall_thickness + 0.005]} />
                <meshBasicMaterial color="#b8553a" wireframe opacity={0.35} transparent />
              </mesh>
            )
          }

          // Door leaf (two for a double door), hung at the end the drawing shows the hinge and
          // swinging to the side it opens to (editor: hinge_end / swing_side; defaults: hinge
          // at the start edge, opening to the wall's +normal side). doorOpenPct 0 = closed,
          // 100 = ~80 deg open.
          if (showDoors && isSliding(op)) {
            // Glass panels in slim frames on two tracks; doorOpenPct slides them past each other.
            const span = seg_len - 0.08, panel_h = door_height - 0.05, f = 0.045
            const off = Math.min(wall_thickness * 0.2, 0.035)
            slidingPanels(op.leaves, (doorOpenPct || 0) / 100).forEach(({ from, to, track }, pi) => {
              const w = (to - from) * span
              const t = op.t1 + 0.04 + ((from + to) / 2) * span
              meshes.push(
                <group
                  key={`${wall.id}-door-panel-${op.id}-${pi}`}
                  position={[p1x + t * ux - uz * off * track, panel_h / 2 + 0.01, p1z + t * uz + ux * off * track]}
                  rotation={[0, -angle, 0]}
                >
                  <mesh material={glassMat}>
                    <boxGeometry args={[w - f, panel_h - f, 0.012]} />
                  </mesh>
                  {[[-(w - f) / 2, 0, f, panel_h], [(w - f) / 2, 0, f, panel_h],
                    [0, (panel_h - f) / 2, w, f], [0, -(panel_h - f) / 2, w, f]].map(([x, y, bw, bh], bi) => (
                    <mesh key={bi} castShadow receiveShadow position={[x, y, 0]}>
                      <boxGeometry args={[bw, bh, 0.035]} />
                      <meshStandardMaterial color="#3d4145" roughness={0.45} metalness={0.5} />
                    </mesh>
                  ))}
                </group>
              )
            })
          } else if (showDoors) {
            const leaves = (op.leaves || 1) > 1 ? 2 : 1
            const leaf_w = Math.max(0.1, (seg_len - 0.09) / leaves)
            const leaf_h = door_height - 0.03
            const leaf_th = Math.min(wall_thickness * 0.4, 0.05)
            const swingRad = ((doorOpenPct || 0) / 100) * (80 * Math.PI / 180)
            const side = op.swing_side === -1 ? -1 : 1
            const hinges = leaves === 2
              ? [[op.t1, false], [op.t2, true]]
              : [[op.hinge_end === 'end' ? op.t2 : op.t1, op.hinge_end === 'end']]
            hinges.forEach(([t, atEnd], li) => {
              const hingeX = p1x + t * ux
              const hingeZ = p1z + t * uz
              // closed leaf points along the wall, away from its hinge
              const phi0 = atEnd ? angle + Math.PI : angle
              // opening turns it toward the swing side (wall normal (-uz, ux) times side)
              const turn = Math.sign((-Math.sin(phi0)) * (-uz) * side + Math.cos(phi0) * ux * side) || 1
              meshes.push(
                <group
                  key={`${wall.id}-door-leaf-${op.id}-${li}`}
                  position={[hingeX, door_height / 2, hingeZ]}
                  rotation={[0, -(phi0 + turn * swingRad), 0]}
                >
                  <mesh castShadow receiveShadow position={[leaf_w / 2 + 0.02, 0, 0]}>
                    <boxGeometry args={[leaf_w, leaf_h, leaf_th]} />
                    <meshStandardMaterial color="#6b4226" roughness={0.55} metalness={0.05} />
                  </mesh>
                  {/* Handle, on the side the door opens to */}
                  <mesh position={[leaf_w - 0.08, 0, turn * (leaf_th / 2 + 0.015)]}>
                    <boxGeometry args={[0.03, 0.03, 0.03]} />
                    <meshStandardMaterial color="#d4b16a" roughness={0.3} metalness={0.7} />
                  </mesh>
                </group>
              )
            })
          }
        } else {
          // Window
          const { sill: window_sill, head: window_head } = openingHeights('window', wall_height, openingSides?.get(op.id))
          // Wall below the window
          meshes.push(
            <mesh
              key={`${wall.id}-win-sill-${op.id}`}
              castShadow
              receiveShadow
              position={[sx, window_sill / 2, sz]}
              rotation={[0, -angle, 0]}
              material={faceMats(seg_len, window_sill)}
              onClick={(e) => { e.stopPropagation(); onSelectWall?.(paint.id, sideFromClick(e)); }}
            >
              <boxGeometry args={[seg_len, window_sill, wall_thickness]} />
            </mesh>
          )

          if (isSelected) {
            meshes.push(
              <mesh
                key={`${wall.id}-win-sill-${op.id}-glow`}
                position={[sx, window_sill / 2, sz]}
                rotation={[0, -angle, 0]}
              >
                <boxGeometry args={[seg_len + 0.005, window_sill + 0.005, wall_thickness + 0.005]} />
                <meshBasicMaterial color="#b8553a" wireframe opacity={0.35} transparent />
              </mesh>
            )
          }

          // Lintel above window
          const lintel_h = wall_height - window_head
          const lintel_y = window_head + lintel_h / 2
          meshes.push(
            <mesh
              key={`${wall.id}-win-lintel-${op.id}`}
              castShadow
              receiveShadow
              position={[sx, lintel_y, sz]}
              rotation={[0, -angle, 0]}
              material={faceMats(seg_len, lintel_h)}
              onClick={(e) => { e.stopPropagation(); onSelectWall?.(paint.id, sideFromClick(e)); }}
            >
              <boxGeometry args={[seg_len, lintel_h, wall_thickness]} />
            </mesh>
          )

          if (isSelected) {
            meshes.push(
              <mesh
                key={`${wall.id}-win-lintel-${op.id}-glow`}
                position={[sx, lintel_y, sz]}
                rotation={[0, -angle, 0]}
              >
                <boxGeometry args={[seg_len + 0.005, lintel_h + 0.005, wall_thickness + 0.005]} />
                <meshBasicMaterial color="#b8553a" wireframe opacity={0.35} transparent />
              </mesh>
            )
          }

          // Glass pane
          const glass_h = window_head - window_sill
          const glass_y = window_sill + glass_h / 2
          meshes.push(
            <mesh
              key={`${wall.id}-win-glass-${op.id}`}
              position={[sx, glass_y, sz]}
              rotation={[0, -angle, 0]}
              material={glassMat}
            >
              <boxGeometry args={[seg_len, glass_h, 0.02]} />
            </mesh>
          )
        }
      }
      current_t = op.t2
    })

    // 3. Final wall segment after all openings
    if (current_t < length) {
      const seg_len = length - current_t
      const mid_t = current_t + seg_len / 2
      const sx = p1x + mid_t * ux
      const sz = p1z + mid_t * uz
      meshes.push(
        <mesh
          key={`${wall.id}-seg-end`}
          castShadow
          receiveShadow
          position={[sx, wall_height / 2, sz]}
          rotation={[0, -angle, 0]}
          material={faceMats(seg_len, wall_height)}
          onClick={(e) => { e.stopPropagation(); onSelectWall?.(paint.id, sideFromClick(e)); }}
        >
          <boxGeometry args={[seg_len, wall_height, wall_thickness]} />
        </mesh>
      )

      if (isSelected) {
        meshes.push(
          <mesh
            key={`${wall.id}-seg-end-glow`}
            position={[sx, wall_height / 2, sz]}
            rotation={[0, -angle, 0]}
          >
            <boxGeometry args={[seg_len + 0.005, wall_height + 0.005, wall_thickness + 0.005]} />
            <meshBasicMaterial color="#b8553a" wireframe opacity={0.35} transparent />
          </mesh>
        )
      }
    }
  })

  return <>{meshes}</>
}

/* ─── Floor ────────────────────────────────────────────────────
 * Its own component for the same reason Walls3D is one: it subscribes to the
 * material store itself, so when a texture finishes loading the floor
 * re-renders and swaps its flat placeholder material for the textured one.
 * Same registry, texture manager, cache and repeat rule as the walls — a flat
 * plane just needs one material instead of six.
 */
function Floor3D({ width, depth, parts, customization, onSelect, interactive }) {
  useMaterialVersion()

  // Only the ground the building covers (footprint.js), with the texture laid out as on the whole rectangle.
  const shaped = useMemo(() => {
    if (!parts) return null
    const at = [], uv = [], up = []
    parts.forEach(([x0, z0, x1, z1]) => {
      for (const [x, z] of [[x0, z0], [x0, z1], [x1, z1], [x0, z0], [x1, z1], [x1, z0]]) {
        at.push(x, -z, 0)
        uv.push(x / width + 0.5, 0.5 - z / depth)
        up.push(0, 0, 1)
      }
    })
    const g = new THREE.BufferGeometry()
    g.setAttribute('position', new THREE.Float32BufferAttribute(at, 3))
    g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2))
    g.setAttribute('normal', new THREE.Float32BufferAttribute(up, 3))
    return g
  }, [parts, width, depth])
  useEffect(() => () => shaped?.dispose(), [shaped])

  const custom = customization || {}
  const material = surfaceMaterial(
    custom.materialId || DEFAULT_FLOOR_MATERIAL_ID,
    custom.color,
    width,
    depth
  )

  return (
    <mesh
      rotation={[-Math.PI / 2, 0, 0]}
      position={[0, -0.005, 0]}
      receiveShadow
      material={material}
      onClick={(e) => {
        if (!interactive) return
        e.stopPropagation()
        onSelect?.()
      }}
    >
      {shaped ? <primitive object={shaped} attach="geometry" /> : <planeGeometry args={[width, depth]} />}
    </mesh>
  )
}

/* ─── Per-Room Floors ──────────────────────────────────────────
 * Each detected room gets its own floor patch, shaped to the room's real
 * polygon and textured independently — so a kitchen can have tile while the
 * bedroom next to it has hardwood. Sits just above the single base floor
 * plane (which stays as a fallback under hallways / any area outside a
 * detected room), so nothing shows through if a room polygon has a gap.
 */
function RoomFloors({ rooms, cx, cy, scale, onSelectRoom, selectedSurface, surfaceCustomizations }) {
  // Re-render as texture maps finish loading or the custom library changes.
  useMaterialVersion()

  if (!rooms || rooms.length === 0) return null

  return (
    <>
      {rooms.map((room) => {
        const poly = room.polygon
        if (!poly || poly.length < 3) return null

        // Build the room's true footprint as a flat Shape. ShapeGeometry lies
        // in the shape's local XY plane; rotating that mesh -90° about X to
        // lay it flat sends local (x, y) -> world (x, 0, -y) (standard
        // rotation-about-X). Negating the Z here cancels that flip, so the
        // shape lands under the SAME wall coordinates used elsewhere (Walls3D,
        // the cinematic tour): worldX = (px - cx) * scale, worldZ = (py - cy) * scale.
        const shape = new THREE.Shape()
        poly.forEach(([px, py], i) => {
          const x = (px - cx) * scale
          const negZ = -((py - cy) * scale)
          if (i === 0) shape.moveTo(x, negZ)
          else shape.lineTo(x, negZ)
        })
        shape.closePath()

        const key = `room:${room.id}`
        const custom = surfaceCustomizations[key] || {}
        const materialId = custom.materialId || DEFAULT_FLOOR_MATERIAL_ID
        // ShapeGeometry auto-generates UVs spanning 0..1 across the shape's
        // own bounding box, in the same metre units the shape was built with —
        // so the room's bbox (converted to metres) is the correct size to hand
        // the tiling calculation for a real-world-accurate repeat.
        const wMetres = Math.max((room.bbox?.w || 1) * scale, 0.05)
        const dMetres = Math.max((room.bbox?.h || 1) * scale, 0.05)
        const material = surfaceMaterial(materialId, custom.color, wMetres, dMetres)

        const isSelected = selectedSurface?.type === 'room' && selectedSurface?.id === room.id

        return (
          <group key={key}>
            <mesh
              rotation={[-Math.PI / 2, 0, 0]}
              position={[0, -0.003, 0]}
              receiveShadow
              material={material}
              onClick={(e) => { e.stopPropagation(); onSelectRoom?.(room.id) }}
            >
              <shapeGeometry args={[shape]} />
            </mesh>

            {isSelected && (
              <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.0025, 0]}>
                <shapeGeometry args={[shape]} />
                <meshBasicMaterial color="#b8553a" wireframe opacity={0.35} transparent />
              </mesh>
            )}
          </group>
        )
      })}
    </>
  )
}

function PlayerController({ walls, openings, cx, cy, scale, start, active, furniture }) {
  const { camera } = useThree()
  const keys = useRef({ w: false, a: false, s: false, d: false })
  const dir = useRef(new THREE.Vector3())
  const side = useRef(new THREE.Vector3())
  const move = useRef(new THREE.Vector3())

  // Doorways in world space — collision is disabled within a doorway so the
  // player can actually walk through doors (the wall segments are otherwise
  // solid across the opening).
  const doorways = useMemo(() => (openings || [])
    .filter(o => (o.type === 'door'))
    .map(o => ({
      x: (o.x - cx) * scale,
      z: (o.y - cy) * scale,
      r: ((o.width_px || 90) * scale) / 2 + 0.25,   // half-width + margin
    })), [openings, cx, cy, scale])
  const inDoorway = (px, pz) => doorways.some(d => Math.hypot(px - d.x, pz - d.z) < d.r)

  // Furniture footprints in world space (rugs are walked over).
  const pieces = useMemo(() => (furniture || []).filter(it => it.kind !== 'rug').map(it => ({
    x: it.x - cx * scale, z: it.z - cy * scale,
    ux: Math.cos(it.yaw), uz: -Math.sin(it.yaw), nx: Math.sin(it.yaw), nz: Math.cos(it.yaw),
    hw: it.w / 2 + 0.18, hd: it.d / 2 + 0.18,   // + body radius
  })), [furniture, cx, cy, scale])
  const inPiece = (px, pz) => pieces.some(p => {
    const dx = px - p.x, dz = pz - p.z
    return Math.abs(dx * p.ux + dz * p.uz) < p.hw && Math.abs(dx * p.nx + dz * p.nz) < p.hd
  })

  // Start (or jump) to the chosen room's best view: start = {x, z, yaw, down} in world metres.
  useEffect(() => {
    if (active) {
      const { x, z, yaw, down } = start || { x: 0, z: 2, yaw: Math.PI, down: 0.1 }
      camera.position.set(x, 1.6, z)
      camera.lookAt(x + Math.sin(yaw), 1.6 - down, z + Math.cos(yaw))
      camera.fov = 80          // wide FOV — opens up the space, feels less like a tunnel
      camera.updateProjectionMatrix()
    }
    return () => { camera.fov = 55; camera.updateProjectionMatrix() }
  }, [active, camera, start])

  useEffect(() => {
    const handleKeyDown = (e) => {
      const k = e.key.toLowerCase()
      if (k in keys.current) keys.current[k] = true
    }
    const handleKeyUp = (e) => {
      const k = e.key.toLowerCase()
      if (k in keys.current) keys.current[k] = false
    }
    window.addEventListener('keydown', handleKeyDown)
    window.addEventListener('keyup', handleKeyUp)
    return () => {
      window.removeEventListener('keydown', handleKeyDown)
      window.removeEventListener('keyup', handleKeyUp)
    }
  }, [])

  useFrame((_, delta) => {
    if (!active) return

    const speed = 2.4 * delta // Movement speed (m/s)
    camera.getWorldDirection(dir.current)
    dir.current.y = 0
    dir.current.normalize()

    side.current.copy(dir.current).cross(camera.up).normalize()

    move.current.set(0, 0, 0)
    if (keys.current.w) move.current.add(dir.current)
    if (keys.current.s) move.current.sub(dir.current)
    if (keys.current.a) move.current.sub(side.current)
    if (keys.current.d) move.current.add(side.current)

    if (move.current.lengthSq() > 0) {
      move.current.normalize().multiplyScalar(speed)

      const nextX = camera.position.x + move.current.x
      const nextZ = camera.position.z + move.current.z

      let collisionX = false
      let collisionZ = false
      const playerRadius = 0.24 // Collision envelope (small enough for doorways)

      // A candidate inside a doorway is always allowed (skip wall collision).
      const freeX = inDoorway(nextX, camera.position.z)
      const freeZ = inDoorway(camera.position.x, nextZ)

      if (!freeX || !freeZ) {
        for (const w of walls) {
          const ax = (w.x1 - cx) * scale
          const az = (w.y1 - cy) * scale
          const bx = (w.x2 - cx) * scale
          const bz = (w.y2 - cy) * scale

          if (!freeX && distToSegment(nextX, camera.position.z, ax, az, bx, bz) < playerRadius) {
            collisionX = true
          }
          if (!freeZ && distToSegment(camera.position.x, nextZ, ax, az, bx, bz) < playerRadius) {
            collisionZ = true
          }
        }
      }

      // Furniture blocks the way in, but never traps someone already inside a footprint.
      if (!inPiece(camera.position.x, camera.position.z)) {
        if (inPiece(nextX, camera.position.z)) collisionX = true
        if (inPiece(camera.position.x, nextZ)) collisionZ = true
      }

      if (!collisionX) camera.position.x = nextX
      if (!collisionZ) camera.position.z = nextZ
    }

    // Lock player height to eye-level
    camera.position.y = 1.6
  })

  if (!active) return null
  return <PointerLockControls selector=".scene-3d canvas" />   // the panels stay clickable
}

const ARRIVE_M = 2      // the tour turns to a room's best view over the last metres of the walk

/* ─── Cinematic Tour Controller ────────────────────────────── */
function CinematicController({ tour, active, onComplete, onCaption }) {
  const { camera } = useThree()
  const idx = useRef(0)
  const t = useRef(0)
  const started = useRef(false)
  const p0 = useRef(new THREE.Vector3())
  const lookDir = useRef(new THREE.Vector3(0, 0, -1))
  const from = useRef({ yaw: 0, y: 0 })     // heading at the start of a reveal

  useEffect(() => {
    if (active && tour && tour.length > 0) {
      idx.current = 0
      t.current = 0
      started.current = false
      onCaption?.(null)
      camera.fov = 72          // wide interior FOV — space reads as spacious
      camera.updateProjectionMatrix()
    }
    return () => { camera.fov = 55; camera.updateProjectionMatrix() }
  }, [active, tour, onCaption, camera])

  const smooth = (x) => x * x * (3 - 2 * x)   // smoothstep ease-in-out
  const turnTo = (a, b) => Math.atan2(Math.sin(b - a), Math.cos(b - a))   // shortest way round
  const headingOf = (v) => Math.atan2(v.x, v.z)

  useFrame((_, delta) => {
    if (!active || !tour || tour.length === 0) return
    const f = tour[idx.current]
    if (!f) { onComplete?.(); return }

    // Segment init.
    if (t.current === 0 && !started.current) {
      p0.current.copy(f.p0 || camera.position)
      if (f.p0) camera.position.copy(f.p0)
      if (f.kind === 'path') {
        // Cumulative lengths so the walk moves at one even pace along the route.
        const lens = [0]
        for (let k = 1; k < f.points.length; k++) lens.push(lens[k - 1] + f.points[k].distanceTo(f.points[k - 1]))
        f.lens = lens
        camera.position.copy(f.points[0])
        camera.getWorldDirection(lookDir.current)   // carry on from the current heading
        onCaption?.(null)                           // the name belongs to the room being left
      }
      if (f.kind === 'reveal') {
        camera.getWorldDirection(lookDir.current)
        from.current = { yaw: headingOf(lookDir.current), y: lookDir.current.y }
        onCaption?.({ name: f.name, dims: f.dims })
      }
      started.current = true
    }

    t.current += delta / f.dur
    const e = smooth(Math.min(t.current, 1))

    if (f.kind === 'travel') {
      camera.position.lerpVectors(p0.current, f.p1, e)
      const desired = new THREE.Vector3().subVectors(f.lookAt, camera.position)
      if (desired.lengthSq() > 1e-4) {
        desired.normalize()
        lookDir.current.lerp(desired, 0.05).normalize()   // gentle, calm turns
      }
      camera.lookAt(new THREE.Vector3().addVectors(camera.position, lookDir.current))
    } else if (f.kind === 'path') {
      const total = f.lens[f.lens.length - 1]
      const at = (d) => {
        d = Math.max(0, Math.min(total, d))
        let k = 1
        while (k < f.lens.length - 1 && f.lens[k] < d) k++
        const seg = f.lens[k] - f.lens[k - 1] || 1
        return new THREE.Vector3().lerpVectors(f.points[k - 1], f.points[k], (d - f.lens[k - 1]) / seg)
      }
      // Ease only at the start and end of the whole walk, not at every corner.
      const d = total * smooth(Math.min(t.current, 1))
      camera.position.copy(at(d))
      // Look a little way ahead along the route, the way a person walks, and turn to the
      // room's best view over the last steps instead of walking up to a wall.
      const ahead = new THREE.Vector3().subVectors(at(d + 1.2), camera.position)
      const yaw = headingOf(lookDir.current)
      let want = ahead.lengthSq() > 1e-4 ? headingOf(ahead) : yaw
      if (typeof f.endYaw === 'number') {
        const arriving = smooth(1 - Math.min(1, (total - d) / Math.min(ARRIVE_M, total)))
        want += turnTo(want, f.endYaw) * arriving
      }
      const step = 1 - Math.exp(-3.7 * delta)
      const next = yaw + turnTo(yaw, want) * step
      lookDir.current.set(Math.sin(next), lookDir.current.y * (1 - step), Math.cos(next))
      camera.lookAt(new THREE.Vector3().addVectors(camera.position, lookDir.current))
    } else if (f.kind === 'reveal') {
      camera.position.copy(f.pos)
      // Turn to just short of the best view, then drift onto it and rest there.
      const turn = turnTo(from.current.yaw, f.yaw)
      const drift = Math.sign(turn || 1) * Math.min(Math.abs(turn), 0.2)
      const a = smooth(Math.min(t.current / 0.4, 1)), b = smooth(Math.min(Math.max((t.current - 0.3) / 0.6, 0), 1))
      const yaw = from.current.yaw + (turn - drift) * a + drift * b
      const dir = new THREE.Vector3(Math.sin(yaw), from.current.y + (-(f.down ?? 0.12) - from.current.y) * a, Math.cos(yaw)) // looks slightly down into the room
      camera.lookAt(new THREE.Vector3().addVectors(f.pos, dir))
      lookDir.current.copy(dir).normalize()
    }

    if (t.current >= 1) {
      idx.current += 1
      t.current = 0
      started.current = false
      if (idx.current >= tour.length) { onCaption?.(null); onComplete?.() }
    }
  })

  return null
}

/* ─── Frame the orbit camera to the building ────────────────────
 * The <Canvas camera> prop only applies on mount, but the layout arrives
 * later (and its size varies per plan), so the initial position would frame
 * the wrong volume. This pulls the camera back to fit `span` whenever the
 * building size changes and we're in orbit mode.
 */
function SceneFramer({ span, active }) {
  const { camera, controls } = useThree()
  const framed = useRef(null)

  useEffect(() => {
    if (!active || !span || framed.current === span) return
    framed.current = span
    const d = span * 0.9 + 3
    camera.position.set(0, span * 0.75 + 2, d)
    camera.near = 0.05
    camera.far = Math.max(200, span * 12)
    camera.updateProjectionMatrix()
    if (controls) {
      controls.target.set(0, 0.8, 0)
      controls.update()
    } else {
      camera.lookAt(0, 0.8, 0)
    }
  }, [span, active, camera, controls])

  // Re-frame next time we return to orbit mode (walkthrough moves the camera).
  useEffect(() => { if (!active) framed.current = null }, [active])
  return null
}

/* ─── Renderer setup: texture filtering + a neutral indoor environment ───
 * Two things PBR materials need that the scene didn't previously provide:
 *
 *  - Anisotropic filtering. Walls are mostly seen at grazing angles in a
 *    walkthrough, where trilinear filtering blurs a brick course into mush.
 *  - Something to reflect. With only direct lights, a low roughness shows up
 *    as one specular dot rather than as gloss, so "Glossy Tile" would read
 *    the same as matte. RoomEnvironment is generated procedurally by Three.js
 *    itself — no HDRI file, no network request — and is kept at low intensity
 *    so the existing lighting look is preserved rather than replaced.
 */
// Frame the building: a real-size 25 m house needs the camera further back than
// the ~12 m the image flow normalises to. Re-frames only when the size changes.
function CameraFit({ longM }) {
  const { camera } = useThree()
  useEffect(() => {
    const d = Math.max(8, longM * 0.7)
    camera.position.set(0, d, d)
    camera.lookAt(0, 0.8, 0)
  }, [camera, longM])
  return null
}

// Gives the page outside the canvas the renderer, scene and camera ("Save image").
function ShareScene({ to }) {
  const get = useThree((s) => s.get)
  useEffect(() => { to.current = get; return () => { to.current = null } }, [get, to])
  return null
}

function RendererSetup() {
  const { gl, scene } = useThree()

  useEffect(() => {
    setAnisotropy(gl.capabilities.getMaxAnisotropy())

    const pmrem = new THREE.PMREMGenerator(gl)
    const envRT = pmrem.fromScene(new RoomEnvironment(), 0.04)
    scene.environment = envRT.texture
    // Neutral studio reflections (no colour cast) so glossy finishes read true
    scene.environmentIntensity = 0.5

    return () => {
      scene.environment = null
      envRT.texture.dispose()
      pmrem.dispose()
    }
  }, [gl, scene])

  return null
}

/** Hands out a small picture of the model, for the project's cover. */
function Snapshot({ to, ready }) {
  const { gl, scene, camera } = useThree()
  useEffect(() => {
    to.current = !ready ? null : () => new Promise((resolve) => {
      const { width, height } = gl.domElement
      if (!width || !height) return resolve(null)
      gl.render(scene, camera)                          // the drawing buffer is only readable right after a render
      const c = document.createElement('canvas'), k = Math.min(1, 1200 / width)
      c.width = width * k; c.height = height * k
      c.getContext('2d').drawImage(gl.domElement, 0, 0, c.width, c.height)
      c.toBlob(resolve, 'image/webp', 0.82)
    })
    return () => { to.current = null }
  }, [gl, scene, camera, ready, to])
  return null
}

// Stands still, so it is joined once per layout (and once the models are in), not when a slider moves.
const FurnitureMerged = memo(function FurnitureMerged(props) {
  const models = useFurnitureModels()
  const gl = useThree((s) => s.gl)
  useEffect(() => { gl.shadowMap.needsUpdate = true }, [gl, models])
  return <Merged><Furniture3D {...props} models={models} /></Merged>
})

/* ─── Main Canvas Wrapper ────────────────────────────────────── */
/** `saved` holds the finishes and settings of an earlier visit to this detection; `onScene` reports them as they change.
 *  `snapshot` (a ref) is given a function that returns a picture of the model. */
export default function SceneCanvas({ uploadData, detection, confirmedLayout, showcaseMode, setShowcaseMode, saved, onScene, snapshot }) {
  const [isWalkthrough, setIsWalkthrough] = useState(false)
  const [isCinematic, setIsCinematic] = useState(false)
  const [selectedSurface, setSelectedSurface] = useState(null)
  const [surfaceCustomizations, setSurfaceCustomizations] = useState(saved?.surfaces || {})
  const [cineCaption, setCineCaption] = useState(null)   // {name, dims} during reveals
  const [wallHeight, setWallHeight] = useState(saved?.wallHeight ?? 3.0)      // live-adjustable ceiling height (m)
  const [showDoors, setShowDoors] = useState(saved?.showDoors ?? true)       // toggle door leaf visibility
  const [doorOpenPct, setDoorOpenPct] = useState(saved?.doorOpenPct ?? 0)       // 0 = closed, 100 = fully open
  const [showFurniture, setShowFurniture] = useState(saved?.showFurniture ?? true) // auto-placed static furniture
  const [evening, setEvening] = useState(false)            // lamps on, dark outside
  // Photo look in the live view (slow on a basic laptop). Remembered on this computer, not in the project.
  const [highQuality, setHighQuality] = useState(() => { try { return localStorage.getItem('ds-quality') === 'high' } catch { return false } })
  const chooseQuality = (on) => { setHighQuality(on); try { localStorage.setItem('ds-quality', on ? 'high' : 'fast') } catch { /* private window */ } }

  // Extent of the BUILDING in image pixels — the walls, not the whole image.
  // A plan usually sits inside a margin of whitespace, title block and
  // dimension lines, so sizing the world to the image made the floor slab far
  // larger than the house and pushed the house off-centre whenever the plan
  // wasn't centred in its scan.
  const bounds = useMemo(() => {
    const walls = confirmedLayout?.walls || detection?.walls || []
    if (walls.length === 0) {
      const w = detection?.image_size?.width || 1000
      const h = detection?.image_size?.height || 1000
      return { minX: 0, minY: 0, maxX: w, maxY: h }
    }
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity
    for (const w of walls) {
      minX = Math.min(minX, w.x1, w.x2); maxX = Math.max(maxX, w.x1, w.x2)
      minY = Math.min(minY, w.y1, w.y2); maxY = Math.max(maxY, w.y1, w.y2)
    }
    return { minX, minY, maxX, maxY }
  }, [confirmedLayout, detection])

  const bldLongPx = Math.max(bounds.maxX - bounds.minX, bounds.maxY - bounds.minY) || 1000

  // World scale in metres-per-pixel, so the house is life-sized: a 12' room is
  // genuinely 12', ceilings feel like ceilings, and walking at ~1.3 m/s feels
  // like a person. The backend supplies this from the plan's printed dimension
  // labels when they OCR cleanly, otherwise from detected door widths
  // (stats.scale_source says which). When neither is available, normalize the
  // building's longer side to a typical home length (12 m) instead of a flat
  // 1px=1cm — that flat fallback is a function of image resolution, not of the
  // building, and made the same house 15 m wide from a large scan and 3 m wide
  // from a small one.
  const DEFAULT_HOME_LONG_M = 12
  const ftPerPx = detection?.stats?.scale_ft_per_px
              ?? detection?.measurements?.scale_ft_per_px ?? null
  let scale = null
  if (ftPerPx) {
    const s = ftPerPx * 0.3048               // ft → m
    if (bldLongPx * s >= 3 && bldLongPx * s <= 60) scale = s
  }
  if (!scale) scale = DEFAULT_HOME_LONG_M / bldLongPx

  const cx = (bounds.minX + bounds.maxX) / 2
  const cy = (bounds.minY + bounds.maxY) / 2
  // Longest side of the building in metres, used by the CAD camera fit below.
  const buildingLongM = Math.round(bldLongPx * scale)

  const FLOOR_MARGIN = 0.3   // metres of slab past the outer walls
  const floor_w = (bounds.maxX - bounds.minX) * scale + FLOOR_MARGIN * 2
  const floor_h = (bounds.maxY - bounds.minY) * scale + FLOOR_MARGIN * 2
  // Everything that must scale with the building: camera distance, grid size,
  // fog. Hardcoding these framed one particular building size and cropped or
  // fogged out every other.
  const span = Math.max(floor_w, floor_h) || 10

  // Leave walking and selection when the layout changes. Finishes stay: walls keep their ids through a correction.
  useEffect(() => {
    setIsWalkthrough(false)
    setIsCinematic(false)
    setSelectedSurface(null)
  }, [confirmedLayout])

  // A different plan starts with bare walls.
  const plan = useRef(detection)
  useEffect(() => {
    if (plan.current && detection !== plan.current) setSurfaceCustomizations({})
    plan.current = detection
  }, [detection])

  // Reset selection when showcase modes change
  useEffect(() => {
    setSelectedSurface(null)
    if (!isCinematic) setCineCaption(null)
  }, [showcaseMode, isWalkthrough, isCinematic])

  // Fetch the PBR maps for whichever materials are actually applied. Nothing
  // is downloaded until a material is chosen, so the default scene is as light
  // as before.
  useEffect(() => {
    // Walls store one customization per side ({front, back}); floor and each
    // room floor ('room:<id>') are single flat objects. Flatten all three
    // shapes to the material ids actually in play so preloading covers
    // every independently-textured surface.
    const ids = []
    Object.entries(surfaceCustomizations).forEach(([key, val]) => {
      if (!val) return
      if (key === 'floor' || key.startsWith('room:')) {
        if (val.materialId) ids.push(val.materialId)
      } else {
        if (val.front?.materialId) ids.push(val.front.materialId)
        if (val.back?.materialId) ids.push(val.back.materialId)
      }
    })
    preloadMaterials(ids)
  }, [surfaceCustomizations])

  // Build the cinematic tour keyframes (door-aware path + room reveals)
  // Doors the guided tour can start from (best guess first); the user can override.
  const [tourEntranceId, setTourEntranceId] = useState(saved?.tourEntranceId ?? null)
  const tourEntrances = useMemo(
    () => (confirmedLayout ? listEntrances(detection, confirmedLayout, scale) : []),
    [detection, confirmedLayout, scale]
  )
  useEffect(() => { setTourEntranceId((id) => (tourEntrances.some((e) => e.id === id) ? id : null)) }, [tourEntrances])
  useEffect(() => {
    onScene?.({ surfaces: surfaceCustomizations, wallHeight, showDoors, doorOpenPct, showFurniture, tourEntranceId })
  }, [surfaceCustomizations, wallHeight, showDoors, doorOpenPct, showFurniture, tourEntranceId])
  // Static furniture for recognised rooms (plan metres; see furniture.js).
  const furniture = useMemo(
    () => (confirmedLayout ? planFurniture(detection, confirmedLayout, scale) : []),
    [detection, confirmedLayout, scale]
  )
  const shownFurniture = useMemo(() => (showFurniture ? furniture : []), [showFurniture, furniture])
  // Ceilings, skirting, window frames and daylight (interior.js, lightVolume.js).
  const flatRooms = confirmedLayout?.rooms || detection?.rooms
  const curves = useMemo(
    () => findCurves(confirmedLayout?.walls, confirmedLayout?.openings, cx, cy, scale),
    [confirmedLayout, cx, cy, scale]
  )
  const layoutRooms = useMemo(
    () => bendRooms(flatRooms, confirmedLayout?.walls, curves, cx, cy, scale),
    [flatRooms, confirmedLayout, curves, cx, cy, scale]
  )
  const floorParts = useMemo(
    () => (confirmedLayout ? buildingFootprint({ walls: confirmedLayout.walls, rooms: layoutRooms, cx, cy, scale, width: floor_w, depth: floor_h }) : null),
    [confirmedLayout, layoutRooms, cx, cy, scale, floor_w, floor_h]
  )
  const interior = useMemo(
    () => (confirmedLayout ? planInterior({ walls: confirmedLayout.walls, openings: confirmedLayout.openings, rooms: layoutRooms, cx, cy, scale, curves }) : null),
    [confirmedLayout, layoutRooms, cx, cy, scale, curves]
  )
  const daylight = useMemo(() => (interior?.light.walls.length ? buildLightVolume(interior.light) : null), [interior])
  const lamps = useMemo(
    () => (interior ? planLamps(interior.rooms, shownFurniture, cx * scale, cy * scale) : []),
    [interior, shownFurniture, cx, cy, scale]
  )
  const lamplight = useMemo(() => (evening && interior?.light.walls.length ? buildLightVolume({ ...interior.light, lamps }) : null), [evening, interior, lamps])
  const frames = useMemo(() => (interior ? frameBoxes(interior.doorsAndWindows, wallHeight) : null), [interior, wallHeight])
  // Best place to stand in each room (roomViews.js): walk mode starts there, the tour stops there.
  const views = useMemo(
    () => (confirmedLayout ? planViews({
      rooms: layoutRooms, openings: confirmedLayout.openings, furniture: shownFurniture, scale,
      walls: confirmedLayout.walls.map((w) => ({ ...w, thickness: wallThickness(w, scale) / scale })),
    }) : new Map()),
    [confirmedLayout, layoutRooms, shownFurniture, scale]
  )
  const roomNames = useMemo(() => roomLabels(layoutRooms || []), [layoutRooms])
  const [walkTo, setWalkTo] = useState(null)              // {id} of the room picked in walk mode
  useEffect(() => { setWalkTo(null) }, [confirmedLayout])
  const walkStart = useMemo(() => {
    const v = views.get(walkTo?.id ?? firstRoom(layoutRooms, views)?.id)?.[0]
    return v ? { x: v.x - cx * scale, z: v.z - cy * scale, yaw: v.yaw, down: v.down } : null
  }, [views, walkTo, layoutRooms, cx, cy, scale])
  const night = evening && !!lamplight
  const joinery = useMemo(() => (interior ? [...interior.skirting, ...frames.windows] : []), [interior, frames])
  const inside = isWalkthrough || isCinematic      // eye level: ceilings on, sun through the windows
  const cinematicTour = useMemo(
    () => buildCinematicTour(detection, confirmedLayout, cx, cy, scale, {
      entranceId: tourEntranceId,
      obstacles: tourObstaclesPx(shownFurniture, scale),              // walk around the furniture
      focus: furnitureFocusPx(shownFurniture, scale),
      views,                                                           // where each room looks best
    }),
    [detection, confirmedLayout, cx, cy, scale, tourEntranceId, shownFurniture, views]
  )

  // Save the current view as a picture, named after the plan and the room the camera is in.
  const scene3d = useRef(null)
  const [saving, setSaving] = useState('')                // '' | 'busy' | 'done' | 'failed'
  async function saveImage() {
    if (!scene3d.current || saving === 'busy') return
    setSaving('busy')
    try {
      const three = scene3d.current()
      const at = inside && interior ? roomAt(interior.rooms, three.camera.position.x, three.camera.position.z) : null
      download(await pictureOf(three), imageName(uploadData?.original_name, at ? roomNames.find((r) => r.id === at.id)?.label : '3D view'))
      setSaving('done')
    } catch (err) {
      console.error('Save image failed:', err)
      setSaving('failed')
    }
    setTimeout(() => setSaving(''), 2500)
  }
  const saveLabel = { busy: 'Saving…', done: 'Image saved', failed: 'Could not save' }[saving] || 'Save image'
  const roomPicker = views.size > 1 && (
    <select
      className="field-select"
      value=""
      onChange={(e) => { setWalkTo({ id: e.target.value }); e.target.blur() }}   // W A S D must not type into the list
      aria-label="Go to a room"
    >
      <option value="" disabled>Go to a room…</option>
      {roomNames.filter((r) => views.has(r.id)).map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
    </select>
  )

  function handleCustomizationChange(customization) {
    if (!selectedSurface) return
    if (selectedSurface.type === 'floor') {
      setSurfaceCustomizations(prev => ({ ...prev, floor: customization }))
      return
    }
    if (selectedSurface.type === 'room') {
      // Each room's floor is independent, keyed off the base 'floor' entry
      // (which still covers anything outside a detected room polygon).
      const key = `room:${selectedSurface.id}`
      setSurfaceCustomizations(prev => ({ ...prev, [key]: customization }))
      return
    }
    // Wall: only the clicked side's entry is touched — the other side of the
    // same wall keeps whatever it already had.
    const { id, side } = selectedSurface
    setSurfaceCustomizations(prev => ({
      ...prev,
      [id]: { ...(prev[id] || {}), [side]: customization }
    }))
  }

  function handleCustomizationReset() {
    if (!selectedSurface) return
    if (selectedSurface.type === 'floor') {
      setSurfaceCustomizations(prev => {
        const next = { ...prev }
        delete next.floor
        return next
      })
      return
    }
    if (selectedSurface.type === 'room') {
      const key = `room:${selectedSurface.id}`
      setSurfaceCustomizations(prev => {
        const next = { ...prev }
        delete next[key]
        return next
      })
      return
    }
    const { id, side } = selectedSurface
    setSurfaceCustomizations(prev => {
      const wallSides = { ...(prev[id] || {}) }
      delete wallSides[side]
      const next = { ...prev }
      if (Object.keys(wallSides).length === 0) delete next[id]
      else next[id] = wallSides
      return next
    })
  }

  return (
    <div className="scene-3d" style={{ position: 'relative', width: '100%', height: '100%', overflow: 'hidden' }}>
      
      {/* View controls */}
      {confirmedLayout && !showcaseMode && (
        <div className="scene-panel" style={{ top: 16, left: 16, width: 280 }}>
          <div className="scene-panel-title">
            <Icon name="cube" size={16} /> 3D model
          </div>
          <div className="segmented" role="group" aria-label="Camera mode">
            <button className={!isWalkthrough ? 'active' : ''} onClick={() => setIsWalkthrough(false)}>
              <Icon name="orbit" size={14} /> Orbit
            </button>
            <button className={isWalkthrough ? 'active' : ''} onClick={() => setIsWalkthrough(true)}>
              <Icon name="walk" size={14} /> Walk
            </button>
          </div>

          {isWalkthrough && roomPicker}

          <div className="segmented" role="group" aria-label="Lighting">
            <button className={!evening ? 'active' : ''} aria-pressed={!evening} onClick={() => setEvening(false)}>Day</button>
            <button className={evening ? 'active' : ''} aria-pressed={evening} onClick={() => setEvening(true)}>Evening</button>
          </div>
          <label className="check-field" title="Soft shade in corners and a glow around lamps. Saved images always have it.">
            <input type="checkbox" checked={highQuality} onChange={(e) => chooseQuality(e.target.checked)} />
            High quality (slower)
          </label>

          {/* Live wall-height slider */}
          <div className="slider-field">
            <div className="slider-field-head">
              <span>Wall height</span>
              <b>{wallHeight.toFixed(2)} m · {(wallHeight * 3.28084).toFixed(1)} ft</b>
            </div>
            <input
              type="range" min="2.4" max="4.5" step="0.05"
              value={wallHeight}
              onChange={e => setWallHeight(parseFloat(e.target.value))}
              aria-label="Wall height"
            />
          </div>

          {tourEntrances.length > 1 && (
            <label className="slider-field">
              <span className="slider-field-head"><span>Guided tour starts at</span></span>
              <select
                className="field-select"
                value={tourEntranceId ?? tourEntrances[0].id}
                onChange={e => setTourEntranceId(e.target.value)}
                aria-label="Door the guided tour starts from"
              >
                {tourEntrances.map((en, i) => (
                  <option key={en.id} value={en.id}>{en.label}{i === 0 ? ' (suggested)' : ''}</option>
                ))}
              </select>
            </label>
          )}

          <button className="btn btn-sm" onClick={saveImage} disabled={saving === 'busy'}>
            <Icon name="camera" size={14} /> {saveLabel}
          </button>

          <div className="scene-hint">
            {!isWalkthrough
              ? 'Click a wall side or a floor to change its material. Drag to orbit, scroll to zoom.'
              : 'Click the view to start. Use W A S D to walk and the mouse to look around. Press Esc to get the mouse back.'}
          </div>
        </div>
      )}

      {/* Doors control panel */}
      {confirmedLayout && !showcaseMode && !isWalkthrough && !isCinematic && (
        <div className="scene-panel" style={{ bottom: 16, right: 16, width: 230 }}>
          {furniture.length > 0 && (
            <label className="check-field">
              <input
                type="checkbox"
                checked={showFurniture}
                onChange={e => setShowFurniture(e.target.checked)}
              />
              Show furniture
            </label>
          )}
          <label className="check-field">
            <input
              type="checkbox"
              checked={showDoors}
              onChange={e => setShowDoors(e.target.checked)}
            />
            Show doors
          </label>

          <div className="slider-field" style={{ opacity: showDoors ? 1 : 0.45 }}>
            <div className="slider-field-head">
              <span>Door opening</span>
              <b>{doorOpenPct}%</b>
            </div>
            <input
              type="range" min="0" max="100" step="5"
              value={doorOpenPct}
              disabled={!showDoors}
              onChange={e => setDoorOpenPct(parseInt(e.target.value, 10))}
              aria-label="Door opening amount"
            />
          </div>
        </div>
      )}

      {/* Showcase HUD Overlay */}
      {confirmedLayout && showcaseMode && (
        <div className="showcase-hud">
          <span className="showcase-title-badge"><Icon name="present" size={15} /> Presentation</span>
          <button
            className={`hud-btn ${isWalkthrough ? 'active' : ''}`}
            onClick={() => {
              setIsWalkthrough(!isWalkthrough)
              setIsCinematic(false)
            }}
          >
            <Icon name="walk" size={15} /> Walk through
          </button>
          {cinematicTour.length > 0 && (
            <button
              className={`hud-btn ${isCinematic ? 'active' : ''}`}
              onClick={() => {
                setIsCinematic(!isCinematic)
                setIsWalkthrough(false)
              }}
            >
              <Icon name="play" size={14} /> Guided tour
            </button>
          )}
          {isWalkthrough && roomPicker}
          <button className={`hud-btn ${evening ? 'active' : ''}`} aria-pressed={evening} onClick={() => setEvening(!evening)}>Evening</button>
          <button className="hud-btn" onClick={saveImage} disabled={saving === 'busy'}>
            <Icon name="camera" size={15} /> {saveLabel}
          </button>
          <button
            className="hud-btn exit-btn"
            onClick={() => {
              setIsCinematic(false)
              setIsWalkthrough(false)
              setShowcaseMode(false)
            }}
          >
            <Icon name="x" size={15} /> Exit
          </button>
        </div>
      )}

      {/* Cinematic lower-third caption (room name + real dimensions) */}
      {isCinematic && cineCaption && (
        <div className="cine-caption">
          {cineCaption.name && <div className="cine-room-name">{cineCaption.name}</div>}
          {cineCaption.dims && <div className="cine-room-dims">{cineCaption.dims}</div>}
        </div>
      )}

      {/* Material/Texture Selection Sidebar */}
      {selectedSurface && !isWalkthrough && !isCinematic && !showcaseMode && (
        <MaterialSelector
          selectedSurface={selectedSurface}
          currentCustomization={
            selectedSurface.type === 'floor'
              ? surfaceCustomizations['floor']
              : selectedSurface.type === 'room'
              ? surfaceCustomizations[`room:${selectedSurface.id}`]
              : surfaceCustomizations[selectedSurface.id]?.[selectedSurface.side]
          }
          onChange={handleCustomizationChange}
          onReset={handleCustomizationReset}
          onClose={() => setSelectedSurface(null)}
        />
      )}

      {/* Label over the placeholder building. A plain element, not drei's <Html>: that one
          throws a React removeChild error when the real building replaces the placeholder. */}
      {!confirmedLayout && (
        <div className="scene-label">
          {uploadData ? 'Confirm the layout in Edit to build the 3D model' : 'Upload a floor plan to begin'}
        </div>
      )}

      {/* 3D Scene */}
      <Canvas
        shadows={{ type: THREE.PCFSoftShadowMap }}
        camera={{ position: [0, 8, 8], fov: 55 }}
        // Neutral tone mapping (Khronos PBR Neutral) keeps material colours as chosen;
        // ACES Filmic shifted hues and crushed whites, so finishes didn't read true.
        gl={{ antialias: true, toneMapping: THREE.NeutralToneMapping, toneMappingExposure: 0.9 }}
        style={{ background: 'transparent' }}
      >
        <RendererSetup />
        {snapshot && <Snapshot to={snapshot} ready={!!confirmedLayout && !isWalkthrough && !isCinematic && !showcaseMode} />}
        {highQuality && confirmedLayout && <HighQuality />}
        <ShareScene to={scene3d} />
        {detection?.stats?.engine === 'cad_vector' && <CameraFit longM={buildingLongM} />}

        {/* Lighting — honest daylight, no coloured lights, so a designer sees the true
            colours of the finishes they pick:
              sky:  cool sky light from above, warm light bounced off the ground below
              sun:  one near-white (~5800 K) sun whose shadow box covers the whole building
            The placeholder scene (before a layout is confirmed) keeps the dark look. */}
        <hemisphereLight
          args={night ? ['#ffecd8', '#f5e0c8', 2.4] : inside ? ['#fdfbf8', '#efeae2', 2.6] : ['#eef2f8', '#dcd9d4', 1.3]}
        />
        <directionalLight
          castShadow
          position={inside && interior ? interior.sun.map((v) => v * (span * 1.5 + 8)) : [span * 0.55, span * 1.1 + 6, span * 0.4]}
          intensity={night ? 0.06 : inside ? 2.6 : 1.7}          // in the evening: a little moonlight
          color={night ? '#b9cbff' : '#fff9f2'}
          shadow-radius={inside ? 2.5 : 1}                        // the soft edge of light through a window
          shadow-mapSize={[2048, 2048]}
          shadow-bias={inside ? -0.0002 : -0.0004}
          shadow-normalBias={0.02}
          shadow-camera-left={-span * 0.8}
          shadow-camera-right={span * 0.8}
          shadow-camera-top={span * 0.8}
          shadow-camera-bottom={-span * 0.8}
          shadow-camera-near={inside ? span * 0.5 : 0.5}      // a tight range keeps shadows exact indoors
          shadow-camera-far={inside ? span * 2.5 + 16 : span * 4 + 30}
        />
        <pointLight position={[-6, 4, -6]} intensity={night ? 0 : 0.35} color="#fff1e6" />
        <pointLight position={[6, 3, 6]} intensity={night ? 0 : 0.25} color="#ffffff" />

        {/* Studio background; fog fades to the same colour so far edges don't go dark. */}
        {confirmedLayout && <color attach="background" args={[night ? NIGHT_BG : inside ? '#e6ecf2' : SCENE_BG]} />}
        <fog attach="fog" args={[night ? NIGHT_BG : SCENE_BG, span * 1.2 + 6, span * 4 + 20]} />

        {/* Soft contact shadows where walls and doors meet the floor */}
        <StillShadows />
        {confirmedLayout && (
          <ContactShadows
            frames={1}
            position={[0, 0.004, 0]}
            scale={span * 1.3 + 4}
            resolution={1024}
            far={wallHeight - 0.02}     // stops short of the ceilings
            blur={2.4}
            opacity={0.45}
            color="#3a342c"
          />
        )}

        {/* Render building or placeholder */}
        {confirmedLayout ? (
          <group>
            {/* Extruded Walls */}
            <Walls3D
              walls={confirmedLayout.walls}
              openings={confirmedLayout.openings}
              cx={cx}
              cy={cy}
              scale={scale}
              wallHeight={wallHeight}
              onSelectWall={setSelectedSurface ? (id, side) => setSelectedSurface({ type: 'wall', id, side }) : null}
              selectedSurface={isWalkthrough || isCinematic ? null : selectedSurface}   // no edit highlights while walking/touring
              surfaceCustomizations={surfaceCustomizations}
              showDoors={showDoors}
              doorOpenPct={isCinematic ? 100 : doorOpenPct}   // the tour walks through doorways, so open them
              openingSides={interior.sides}
              curves={curves}
            />
            {curves.curves.length > 0 && (
              <CurvedWalls
                curves={curves.curves}
                rooms={interior.rooms}
                sides={interior.sides}
                wallHeight={wallHeight}
                onSelectWall={(id, side) => setSelectedSurface({ type: 'wall', id, side })}
                selectedSurface={isWalkthrough || isCinematic ? null : selectedSurface}
                surfaceCustomizations={surfaceCustomizations}
                glass={glassMat}
                joinery={joineryMat}
              />
            )}
            <Boxes boxes={joinery} material={joineryMat} castShadow />
            <Boxes boxes={frames.doors} material={casingMat} />
            {daylight && <RoomLight volume={lamplight || daylight} height={wallHeight} on={inside || night ? 1 : 0.6} lamps={night} />}
            <Lamps lamps={lamps} height={wallHeight} evening={night} show={inside} />
            {inside && daylight && <Ceilings rooms={interior.rooms} roof={daylight.roof} height={wallHeight} />}
            {inside && <Outside span={span} evening={night} />}

            <Floor3D
              width={floor_w}
              depth={floor_h}
              parts={floorParts}
              customization={surfaceCustomizations['floor']}
              interactive={!isWalkthrough && !isCinematic && !showcaseMode}
              onSelect={() => setSelectedSurface({ type: 'floor' })}
            />

            {/* Glowing selection highlight for Floor */}
            {selectedSurface?.type === 'floor' && !showcaseMode && (
              <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.002, 0]}>
                <planeGeometry args={[floor_w + 0.01, floor_h + 0.01]} />
                <meshBasicMaterial color="#b8553a" wireframe opacity={0.25} transparent />
              </mesh>
            )}

            {/* Per-room floor patches — each room tiles independently, sitting
                just above the base floor plane. */}
            <RoomFloors
              rooms={layoutRooms}
              cx={cx}
              cy={cy}
              scale={scale}
              onSelectRoom={(id) => {
                if (isWalkthrough || isCinematic || showcaseMode) return
                const room = (confirmedLayout?.rooms || detection?.rooms)?.find(r => r.id === id)
                const roomType = room?.type && room.type !== 'undefined' ? room.type : null
                setSelectedSurface({ type: 'room', id, roomType })
              }}
              selectedSurface={isWalkthrough || isCinematic ? null : selectedSurface}   // no edit highlights while walking/touring
              surfaceCustomizations={surfaceCustomizations}
            />

            {/* Auto-placed static furniture */}
            {shownFurniture.length > 0 && (
              <FurnitureMerged items={shownFurniture} ox={cx * scale} oz={cy * scale} />
            )}

            {/* Soft border indicator */}
            {!isWalkthrough && !isCinematic && (
              <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.001, 0]}>
                <planeGeometry args={[floor_w + 0.1, floor_h + 0.1]} />
                <meshBasicMaterial color="#b8553a" wireframe opacity={0.15} transparent />
              </mesh>
            )}
          </group>
        ) : (
          <group>
            <PlaceholderBuilding />
            <GroundGlow />
          </group>
        )}

        {/* Scene floor grid (hidden in walkthrough mode for immersion) */}
        {!isWalkthrough && !isCinematic && (
          <Grid
            userData={{ editMark: true }}
            position={[0, confirmedLayout ? -0.02 : 0, 0]}
            args={[span * 2, span * 2]}
            cellSize={1}
            cellThickness={0.4}
            cellColor="#e2dcd2"
            sectionSize={4}
            sectionThickness={0.8}
            sectionColor="#cfc6b8"
            fadeDistance={span * 2.5 + 10}
            fadeStrength={1}
            infiniteGrid
          />
        )}

        {/* Camera controllers */}
        {confirmedLayout && isWalkthrough && (
          <PlayerController
            walls={confirmedLayout.walls}
            openings={confirmedLayout.openings}
            cx={cx}
            cy={cy}
            scale={scale}
            start={walkStart}
            active={isWalkthrough}
            furniture={shownFurniture}
          />
        )}

        {confirmedLayout && isCinematic && (
          <CinematicController
            tour={cinematicTour}
            active={isCinematic}
            onComplete={() => setIsCinematic(false)}
            onCaption={setCineCaption}
          />
        )}

        {!isWalkthrough && !isCinematic && (
          <>
            <OrbitControls
              makeDefault
              minDistance={1}
              maxDistance={span * 4 + 10}
              maxPolarAngle={Math.PI / 2.05}
              enablePan={true}
              target={[0, 0.8, 0]}
            />
            <SceneFramer span={confirmedLayout ? span : 0} active={!isWalkthrough && !isCinematic && detection?.stats?.engine !== 'cad_vector'} />
          </>
        )}
      </Canvas>
    </div>
  )
}
