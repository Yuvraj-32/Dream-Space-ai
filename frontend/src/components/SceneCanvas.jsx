import { useRef, useState, useEffect, useMemo } from 'react'
import { Canvas, useFrame, useThree } from '@react-three/fiber'
import { OrbitControls, Grid, Text, PointerLockControls, ContactShadows } from '@react-three/drei'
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

const SCENE_BG = '#e7e5e1'      // warm light grey: neutral for judging colours, reads as paper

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
          color="#1c2235"
          roughness={0.4}
          metalness={0.3}
          emissive="#6378ff"
          emissiveIntensity={0.08}
        />
      </mesh>

      {/* Wireframe overlay */}
      <mesh position={[0, 1, 0]}>
        <boxGeometry args={[2.01, 2.01, 2.01]} />
        <meshBasicMaterial
          color="#6378ff"
          wireframe
          transparent
          opacity={0.4}
        />
      </mesh>

      {/* Roof slab */}
      <mesh castShadow position={[0, 2.1, 0]}>
        <boxGeometry args={[2.2, 0.12, 2.2]} />
        <meshStandardMaterial
          color="#6378ff"
          roughness={0.3}
          metalness={0.5}
          emissive="#6378ff"
          emissiveIntensity={0.15}
        />
      </mesh>

      {/* Door cutout illusion */}
      <mesh position={[0, 0.5, 1.02]}>
        <planeGeometry args={[0.5, 1]} />
        <meshBasicMaterial color="#0a0c14" />
      </mesh>

      {/* Window left */}
      <mesh position={[-0.6, 1.2, 1.02]}>
        <planeGeometry args={[0.45, 0.35]} />
        <meshStandardMaterial
          color="#3dd9c6"
          emissive="#3dd9c6"
          emissiveIntensity={0.6}
          transparent
          opacity={0.6}
        />
      </mesh>

      {/* Window right */}
      <mesh position={[0.6, 1.2, 1.02]}>
        <planeGeometry args={[0.45, 0.35]} />
        <meshStandardMaterial
          color="#3dd9c6"
          emissive="#3dd9c6"
          emissiveIntensity={0.6}
          transparent
          opacity={0.6}
        />
      </mesh>
    </group>
  )
}

/* ─── Floating label above box ────────────────────────────── */
function SceneLabel({ text }) {
  return (
    <Text
      position={[0, 3.2, 0]}
      fontSize={0.22}
      color="#8892b0"
      anchorX="center"
      anchorY="middle"
    >
      {text}
    </Text>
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
      <meshBasicMaterial color="#6378ff" transparent opacity={0.08} />
    </mesh>
  )
}

/* ─── Extruded Walls rendering with door/window gaps ──────── */
function Walls3D({ walls, openings, cx, cy, scale, wallHeight, onSelectWall, selectedSurface, surfaceCustomizations, showDoors, doorOpenPct }) {
  // Re-render as texture maps finish loading, so walls upgrade from their
  // flat fallback to the full PBR material without a manual refresh.
  useMaterialVersion()

  const wall_height = wallHeight ?? 3.0            // live-adjustable ceiling height (m)
  // Each wall at its detected thickness (image px -> m); 15 cm for walls drawn by hand
  // or when the plan gives none. Clamped to what real walls are (7 cm partition .. 60 cm).
  const DEFAULT_WALL_T = 0.15
  const thicknessOf = (wall) => {
    const t = wall.thickness > 0 ? wall.thickness * scale : DEFAULT_WALL_T
    return Math.min(0.6, Math.max(0.07, t))
  }
  // Openings scale proportionally with the wall so they always look right as
  // the height changes (ratios chosen to be realistic at the 3 m default:
  // ~2.1 m door, 0.9 m sill, ~2.2 m window head).
  const door_height = wall_height * 0.70
  const window_sill = wall_height * 0.30
  const window_head = wall_height * 0.73

  const meshes = []

  walls.forEach((wall) => {
    const wall_thickness = thicknessOf(wall)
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
    const ext = wall_thickness / 2
    const p1x = rawP1x - ux * ext
    const p1z = rawP1z - uz * ext
    const length = rawLen + 2 * ext

    const isSelected = selectedSurface?.type === 'wall' && selectedSurface?.id === wall.id
    // Each wall stores an independent customization per visible side — 'front'
    // (local +Z) and 'back' (local -Z) — so texturing one face never touches
    // the other. wallFaceMaterials already returns a 6-entry BoxGeometry
    // material array per side; we splice the two arrays together, taking the
    // ±Z (room-facing) slot from each side and the thin edge/cap faces from
    // whichever side is set (front wins) so they aren't left untextured.
    const wallCustom = surfaceCustomizations[wall.id] || {}
    const frontCustom = wallCustom.front || {}
    const backCustom = wallCustom.back || {}
    const faceMats = (segLen, segHeight) => {
      const frontArr = wallFaceMaterials(
        frontCustom.materialId || DEFAULT_MATERIAL_ID, frontCustom.color, segLen, segHeight, wall_thickness
      )
      const backArr = wallFaceMaterials(
        backCustom.materialId || DEFAULT_MATERIAL_ID, backCustom.color, segLen, segHeight, wall_thickness
      )
      return [frontArr[0], frontArr[1], frontArr[2], frontArr[3], frontArr[4], backArr[5]]
    }
    // BoxGeometry's built-in material groups make face.materialIndex tell us
    // exactly which of the 6 faces was clicked: 4 = local +Z ('front' side),
    // 5 = local -Z ('back' side); the thin edge/cap faces (0-3) default to
    // 'front' so a click anywhere still selects a real, textureable side.
    const sideFromClick = (e) => (e.face?.materialIndex === 5 ? 'back' : 'front')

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
            onClick={(e) => { e.stopPropagation(); onSelectWall?.(wall.id, sideFromClick(e)); }}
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
              <meshBasicMaterial color="#3dd9c6" wireframe opacity={0.35} transparent />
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
              position={[sx, lintel_y, sz]}
              rotation={[0, -angle, 0]}
              material={faceMats(seg_len, lintel_h)}
              onClick={(e) => { e.stopPropagation(); onSelectWall?.(wall.id, sideFromClick(e)); }}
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
                <meshBasicMaterial color="#3dd9c6" wireframe opacity={0.35} transparent />
              </mesh>
            )
          }

          // Decorative door frame
          meshes.push(
            <group key={`${wall.id}-door-frame-${op.id}`} position={[sx, door_height / 2, sz]} rotation={[0, -angle, 0]}>
              {/* Left casing */}
              <mesh position={[-seg_len / 2 + 0.02, 0, 0]}>
                <boxGeometry args={[0.04, door_height, wall_thickness + 0.015]} />
                <meshStandardMaterial color="#3a2512" roughness={0.6} />
              </mesh>
              {/* Right casing */}
              <mesh position={[seg_len / 2 - 0.02, 0, 0]}>
                <boxGeometry args={[0.04, door_height, wall_thickness + 0.015]} />
                <meshStandardMaterial color="#3a2512" roughness={0.6} />
              </mesh>
              {/* Top header frame */}
              <mesh position={[0, door_height / 2 - 0.02, 0]}>
                <boxGeometry args={[seg_len, 0.04, wall_thickness + 0.015]} />
                <meshStandardMaterial color="#3a2512" roughness={0.6} />
              </mesh>
            </group>
          )

          // Door leaf (two for a double door), hung at the end the drawing shows the hinge and
          // swinging to the side it opens to (editor: hinge_end / swing_side; defaults: hinge
          // at the start edge, opening to the wall's +normal side). doorOpenPct 0 = closed,
          // 100 = ~80 deg open.
          if (showDoors) {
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
          // Sill below window
          meshes.push(
            <mesh
              key={`${wall.id}-win-sill-${op.id}`}
              castShadow
              receiveShadow
              position={[sx, window_sill / 2, sz]}
              rotation={[0, -angle, 0]}
              material={faceMats(seg_len, window_sill)}
              onClick={(e) => { e.stopPropagation(); onSelectWall?.(wall.id, sideFromClick(e)); }}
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
                <meshBasicMaterial color="#3dd9c6" wireframe opacity={0.35} transparent />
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
              position={[sx, lintel_y, sz]}
              rotation={[0, -angle, 0]}
              material={faceMats(seg_len, lintel_h)}
              onClick={(e) => { e.stopPropagation(); onSelectWall?.(wall.id, sideFromClick(e)); }}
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
                <meshBasicMaterial color="#3dd9c6" wireframe opacity={0.35} transparent />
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
            >
              <boxGeometry args={[seg_len, glass_h, 0.03]} />
              <meshStandardMaterial
                color="#aae6ff"
                transparent
                opacity={0.4}
                roughness={0.1}
                metalness={0.9}
              />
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
          onClick={(e) => { e.stopPropagation(); onSelectWall?.(wall.id, sideFromClick(e)); }}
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
            <meshBasicMaterial color="#3dd9c6" wireframe opacity={0.35} transparent />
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
function Floor3D({ width, depth, customization, onSelect, interactive }) {
  useMaterialVersion()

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
      <planeGeometry args={[width, depth]} />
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
                <meshBasicMaterial color="#3dd9c6" wireframe opacity={0.35} transparent />
              </mesh>
            )}
          </group>
        )
      })}
    </>
  )
}

function PlayerController({ walls, openings, cx, cy, scale, rooms, active }) {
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

  // Position spawn point safely in the center of the first room
  useEffect(() => {
    if (active) {
      let spawnX = 0
      let spawnZ = 2
      if (rooms && rooms.length > 0) {
        const firstRoom = rooms[0]
        const rx = firstRoom.bbox.x + firstRoom.bbox.w / 2
        const ry = firstRoom.bbox.y + firstRoom.bbox.h / 2
        spawnX = (rx - cx) * scale
        spawnZ = (ry - cy) * scale
      }
      camera.position.set(spawnX, 1.6, spawnZ)
      camera.lookAt(spawnX, 1.6, spawnZ - 1)
      camera.fov = 80          // wide FOV — opens up the space, feels less like a tunnel
      camera.updateProjectionMatrix()
    }
    return () => { camera.fov = 55; camera.updateProjectionMatrix() }
  }, [active, camera, rooms, cx, cy, scale])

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

      if (!collisionX) camera.position.x = nextX
      if (!collisionZ) camera.position.z = nextZ
    }

    // Lock player height to eye-level
    camera.position.y = 1.6
  })

  if (!active) return null
  return <PointerLockControls />
}

/* ─── Cinematic Tour: keyframe path builder ─────────────────────
 * Produces an ordered list of camera keyframes:
 *   - a "drone-in" entry through an exterior door,
 *   - for each room: travel to its center then a slow 360° reveal,
 *   - doorway threading between rooms (segments pass THROUGH door
 *     positions, so the camera never crosses a wall),
 *   - an exit back out through a door.
 * Falls back to eased room-center visits if no doors were detected.
 */
function buildCinematicTour(detection, confirmedLayout, cx, cy, scale) {
  // rooms that follow the designer's edits when the layout was confirmed, else detection's
  const rooms = confirmedLayout?.rooms || detection?.rooms || []
  if (rooms.length === 0) return []

  const EYE = 1.6
  const toWorld = (ix, iy) => new THREE.Vector3((ix - cx) * scale, EYE, (iy - cy) * scale)

  // Rooms in world space with a display label.
  const R = rooms.map(r => {
    const center = r.centroid
      ? toWorld(r.centroid.x, r.centroid.y)
      : toWorld(r.bbox.x + r.bbox.w / 2, r.bbox.y + r.bbox.h / 2)
    const dims = r.label_dim
      || (r.computed_dim_ft ? `${r.computed_dim_ft[0]} × ${r.computed_dim_ft[1]} ft` : '')
    const name = (r.type && r.type !== 'undefined')
      ? r.type.replace(/_/g, ' ').toUpperCase() : 'ROOM'
    return { center, name, dims }
  })

  // Doors in world space (prefer the user-edited layout).
  const doors = (confirmedLayout?.openings || detection?.openings || [])
    .filter(o => o.type === 'door')
    .map(o => toWorld(o.x, o.y))

  // Building center = mean room center (for "outward" direction at doors).
  const bc = new THREE.Vector3()
  R.forEach(r => bc.add(r.center))
  bc.multiplyScalar(1 / R.length)

  const nearestDoor = (p) => {
    let best = null, bd = Infinity
    for (const d of doors) { const dd = d.distanceTo(p); if (dd < bd) { bd = dd; best = d } }
    return best
  }
  const outward = (p) => new THREE.Vector3().subVectors(p, bc).setY(0).normalize()

  // Order rooms: start from the room furthest from centre (likely near an
  // entrance), then nearest-neighbour chain for a spatially smooth path.
  const order = []
  const used = new Array(R.length).fill(false)
  let startIdx = 0, far = -1
  R.forEach((r, i) => { const d = r.center.distanceTo(bc); if (d > far) { far = d; startIdx = i } })
  order.push(startIdx); used[startIdx] = true
  while (order.length < R.length) {
    const last = R[order[order.length - 1]].center
    let ni = -1, nd = Infinity
    R.forEach((r, i) => { if (!used[i]) { const d = r.center.distanceTo(last); if (d < nd) { nd = d; ni = i } } })
    if (ni < 0) break
    order.push(ni); used[ni] = true
  }

  // ── Calm, constant-speed choreography ─────────────────────────
  // For each room in order: come to its door → glide to the centre → slow
  // 360° reveal → return to the door → move on to the next room's door.
  // Durations scale with distance so the whole tour moves at one gentle pace.
  const SPEED = 1.25          // metres / second — a slow, calm glide
  const REVEAL_DUR = 6.5      // seconds for a full 360° room reveal
  const frames = []
  let cursor = null
  const travel = (target, lookAt, p0 = null) => {
    const from = p0 || cursor
    const dur = from ? Math.max(1.6, from.distanceTo(target) / SPEED) : 2.8
    frames.push({ kind: 'travel', p0, p1: target.clone(), dur, lookAt: (lookAt || target).clone() })
    cursor = target.clone()
  }

  const STEP = 2.0            // metres — a few steps into the hall after a room

  const first = R[order[0]]
  const entry0 = nearestDoor(first.center) || first.center.clone()
  const droneOut = entry0.clone().add(outward(entry0).multiplyScalar(2.6))
  droneOut.y = 3.6
  // Drone-in: descend from just outside the entry door, looking into the room.
  travel(entry0, first.center, droneOut)

  for (let k = 0; k < order.length; k++) {
    const room = R[order[k]]
    const door = nearestDoor(room.center) || room.center.clone()
    if (k > 0) travel(door, room.center)      // hallway → this room's door
    travel(room.center, room.center)          // door → room centre
    frames.push({ kind: 'reveal', pos: room.center.clone(), dur: REVEAL_DUR, name: room.name, dims: room.dims })
    cursor = room.center.clone()
    // Leave: glide OUT through the door (the centre→ahead line passes through
    // it) and take a few steps into the hall, so we don't jump straight to the
    // next room — it reads like a person stepping out and walking on.
    const outDir = new THREE.Vector3().subVectors(door, room.center).setY(0)
    if (outDir.lengthSq() < 1e-4) outDir.copy(outward(door))
    outDir.normalize()
    const ahead = door.clone().add(outDir.multiplyScalar(STEP))
    ahead.y = EYE
    travel(ahead, ahead)                      // centre → through door → into the hall
  }

  // Exit: from where we ended up, drift back outside.
  const exitOut = cursor.clone().add(outward(cursor).multiplyScalar(2.8))
  exitOut.y = 3.6
  travel(exitOut, bc)
  return frames
}

/* ─── Cinematic Tour Controller ────────────────────────────── */
function CinematicController({ tour, active, onComplete, onCaption }) {
  const { camera } = useThree()
  const idx = useRef(0)
  const t = useRef(0)
  const started = useRef(false)
  const p0 = useRef(new THREE.Vector3())
  const lookDir = useRef(new THREE.Vector3(0, 0, -1))
  const revealYaw = useRef(0)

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

  useFrame((_, delta) => {
    if (!active || !tour || tour.length === 0) return
    const f = tour[idx.current]
    if (!f) { onComplete?.(); return }

    // Segment init.
    if (t.current === 0 && !started.current) {
      p0.current.copy(f.p0 || camera.position)
      if (f.p0) camera.position.copy(f.p0)
      if (f.kind === 'reveal') {
        camera.getWorldDirection(lookDir.current)
        revealYaw.current = Math.atan2(lookDir.current.x, lookDir.current.z)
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
    } else if (f.kind === 'reveal') {
      camera.position.copy(f.pos)
      const yaw = revealYaw.current + e * Math.PI * 2
      const dir = new THREE.Vector3(Math.sin(yaw), -0.12, Math.cos(yaw)) // gentle look-down surveys the room
      camera.lookAt(new THREE.Vector3().addVectors(f.pos, dir))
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

/* ─── Main Canvas Wrapper ────────────────────────────────────── */
export default function SceneCanvas({ uploadData, detection, confirmedLayout, showcaseMode, setShowcaseMode }) {
  const [isWalkthrough, setIsWalkthrough] = useState(false)
  const [isCinematic, setIsCinematic] = useState(false)
  const [selectedSurface, setSelectedSurface] = useState(null)
  const [surfaceCustomizations, setSurfaceCustomizations] = useState({})
  const [cineCaption, setCineCaption] = useState(null)   // {name, dims} during reveals
  const [wallHeight, setWallHeight] = useState(3.0)      // live-adjustable ceiling height (m)
  const [showDoors, setShowDoors] = useState(true)       // toggle door leaf visibility
  const [doorOpenPct, setDoorOpenPct] = useState(0)       // 0 = closed, 100 = fully open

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

  // Reset FPP and materials state if layout changes or is reset
  useEffect(() => {
    setIsWalkthrough(false)
    setIsCinematic(false)
    setSelectedSurface(null)
    setSurfaceCustomizations({})
  }, [confirmedLayout])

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
  const cinematicTour = useMemo(
    () => buildCinematicTour(detection, confirmedLayout, cx, cy, scale),
    [detection, confirmedLayout, cx, cy, scale]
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
    <div style={{ position: 'relative', width: '100%', height: '100%', overflow: 'hidden' }}>
      
      {/* Regular HUD overlay */}
      {confirmedLayout && !showcaseMode && (
        <div style={{
          position: 'absolute',
          top: 16,
          left: 16,
          zIndex: 10,
          background: 'rgba(10, 12, 20, 0.95)',
          border: '1px solid rgba(255, 255, 255, 0.08)',
          borderRadius: 8,
          padding: '12px 16px',
          color: '#ffffff',
          display: 'flex',
          flexDirection: 'column',
          gap: 10,
          boxShadow: '0 4px 20px rgba(0,0,0,0.5)',
          fontFamily: 'Inter, sans-serif'
        }}>
          <div style={{ fontWeight: 600, fontSize: 13, color: '#f3f4f6', display: 'flex', alignItems: 'center', gap: 6 }}>
            <span>🧊</span> 3D Reconstructed Space
          </div>
          <div style={{ display: 'flex', gap: 8 }}>
            <button
              onClick={() => setIsWalkthrough(false)}
              style={{
                background: !isWalkthrough ? '#6378ff' : '#1c2235',
                color: '#ffffff',
                border: 'none',
                padding: '6px 12px',
                borderRadius: 4,
                cursor: 'pointer',
                fontWeight: 600,
                fontSize: 11,
                transition: 'background 0.2s'
              }}
            >
              🛸 Orbit View
            </button>
            <button
              onClick={() => setIsWalkthrough(true)}
              style={{
                background: isWalkthrough ? '#3dd9c6' : '#1c2235',
                color: isWalkthrough ? '#0a0c14' : '#ffffff',
                border: 'none',
                padding: '6px 12px',
                borderRadius: 4,
                cursor: 'pointer',
                fontWeight: 600,
                fontSize: 11,
                transition: 'background 0.2s'
              }}
            >
              🚶 First-Person walk
            </button>
          </div>

          {/* Live wall-height slider */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 10 }}>
              <span style={{ color: '#c7cce0', display: 'flex', alignItems: 'center', gap: 4 }}>📏 Wall height</span>
              <span style={{ fontWeight: 700, color: '#3dd9c6' }}>
                {wallHeight.toFixed(2)} m · {(wallHeight * 3.28084).toFixed(1)} ft
              </span>
            </div>
            <input
              type="range" min="2.4" max="4.5" step="0.05"
              value={wallHeight}
              onChange={e => setWallHeight(parseFloat(e.target.value))}
              style={{ width: '100%', accentColor: '#3dd9c6', cursor: 'pointer' }}
              aria-label="Wall height"
            />
          </div>

          <div style={{ fontSize: 10, color: 'var(--text-muted)', lineHeight: '1.4' }}>
            {!isWalkthrough
              ? 'Click a wall side/floor to customize PBR surface (each side of a wall is independent) · Orbit drag · Drag the slider for live height'
              : 'Click viewport to capture mouse · WASD to walk · Move mouse to look · Esc to exit'
            }
          </div>
        </div>
      )}

      {/* Doors control panel */}
      {confirmedLayout && !showcaseMode && !isWalkthrough && !isCinematic && (
        <div style={{
          position: 'absolute',
          bottom: 64,
          right: 16,
          zIndex: 10,
          background: 'rgba(10, 12, 20, 0.95)',
          border: '1px solid rgba(255, 255, 255, 0.08)',
          borderRadius: 8,
          padding: '12px 16px',
          color: '#ffffff',
          display: 'flex',
          flexDirection: 'column',
          gap: 10,
          width: 220,
          boxShadow: '0 4px 20px rgba(0,0,0,0.5)',
          fontFamily: 'Inter, sans-serif'
        }}>
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12, fontWeight: 600, color: '#f3f4f6', cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={showDoors}
              onChange={e => setShowDoors(e.target.checked)}
              style={{ accentColor: '#3dd9c6', cursor: 'pointer' }}
            />
            🚪 Show doors
          </label>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 5, opacity: showDoors ? 1 : 0.4 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 10 }}>
              <span style={{ color: '#c7cce0' }}>Door opening</span>
              <span style={{ fontWeight: 700, color: '#3dd9c6' }}>{doorOpenPct}%</span>
            </div>
            <input
              type="range" min="0" max="100" step="5"
              value={doorOpenPct}
              disabled={!showDoors}
              onChange={e => setDoorOpenPct(parseInt(e.target.value, 10))}
              style={{ width: '100%', accentColor: '#3dd9c6', cursor: showDoors ? 'pointer' : 'not-allowed' }}
              aria-label="Door opening amount"
            />
          </div>
        </div>
      )}

      {/* Showcase HUD Overlay */}
      {confirmedLayout && showcaseMode && (
        <div className="showcase-hud">
          <span className="showcase-title-badge">DREAMSPACE PRESENTATION</span>
          <button
            className={`hud-btn ${isWalkthrough ? 'active' : ''}`}
            onClick={() => {
              setIsWalkthrough(!isWalkthrough)
              setIsCinematic(false)
            }}
          >
            🚶 Walkthrough
          </button>
          {cinematicTour.length > 0 && (
            <button
              className={`hud-btn ${isCinematic ? 'active' : ''}`}
              onClick={() => {
                setIsCinematic(!isCinematic)
                setIsWalkthrough(false)
              }}
            >
              🎬 Cinematic Tour
            </button>
          )}
          <button
            className="hud-btn exit-btn"
            onClick={() => {
              setIsCinematic(false)
              setIsWalkthrough(false)
              setShowcaseMode(false)
            }}
          >
            Exit Showcase
          </button>
        </div>
      )}

      {/* Cinematic lower-third caption (room name + real dimensions) */}
      {isCinematic && cineCaption && (
        <div className="cine-caption">
          <div className="cine-room-name">{cineCaption.name}</div>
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
        {detection?.stats?.engine === 'cad_vector' && <CameraFit longM={buildingLongM} />}

        {/* Lighting — honest daylight, no coloured lights, so a designer sees the true
            colours of the finishes they pick:
              sky:  cool sky light from above, warm light bounced off the ground below
              sun:  one near-white (~5800 K) sun whose shadow box covers the whole building
            The placeholder scene (before a layout is confirmed) keeps the dark look. */}
        <hemisphereLight
          args={['#eef2f8', '#dcd9d4', isWalkthrough ? 1.1 : 0.85]}
        />
        <directionalLight
          castShadow
          position={[span * 0.55, span * 1.1 + 6, span * 0.4]}
          intensity={isWalkthrough ? 1.4 : 1.7}
          color="#fff9f2"
          shadow-mapSize={[2048, 2048]}
          shadow-bias={-0.0004}
          shadow-normalBias={0.02}
          shadow-camera-left={-span * 0.8}
          shadow-camera-right={span * 0.8}
          shadow-camera-top={span * 0.8}
          shadow-camera-bottom={-span * 0.8}
          shadow-camera-near={0.5}
          shadow-camera-far={span * 4 + 30}
        />

        {/* Neutral background for presentation; fog fades to the same colour so far
            edges don't go dark. */}
        {confirmedLayout && <color attach="background" args={[isWalkthrough ? '#e6ecf2' : SCENE_BG]} />}
        <fog attach="fog" args={[confirmedLayout ? SCENE_BG : '#0a0c14', span * 1.2 + 6, span * 4 + 20]} />

        {/* Soft contact shadows where walls and doors meet the floor */}
        {confirmedLayout && (
          <ContactShadows
            position={[0, 0.004, 0]}
            scale={span * 1.3 + 4}
            resolution={1024}
            far={wallHeight}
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
              doorOpenPct={doorOpenPct}
            />

            <Floor3D
              width={floor_w}
              depth={floor_h}
              customization={surfaceCustomizations['floor']}
              interactive={!isWalkthrough && !isCinematic && !showcaseMode}
              onSelect={() => setSelectedSurface({ type: 'floor' })}
            />

            {/* Glowing selection highlight for Floor */}
            {selectedSurface?.type === 'floor' && !showcaseMode && (
              <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.002, 0]}>
                <planeGeometry args={[floor_w + 0.01, floor_h + 0.01]} />
                <meshBasicMaterial color="#3dd9c6" wireframe opacity={0.25} transparent />
              </mesh>
            )}

            {/* Per-room floor patches — each room tiles independently, sitting
                just above the base floor plane. */}
            <RoomFloors
              rooms={confirmedLayout?.rooms || detection?.rooms}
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

          </group>
        ) : (
          <group>
            <PlaceholderBuilding />
            <GroundGlow />
            <SceneLabel
              text={
                uploadData
                  ? 'Confirm layout in 2D Editor to view 3D model'
                  : 'Upload a floor plan to begin'
              }
            />
          </group>
        )}

        {/* Scene floor grid (hidden in walkthrough mode for immersion) */}
        {!isWalkthrough && !isCinematic && (
          <Grid
            position={[0, confirmedLayout ? -0.02 : 0, 0]}
            args={[span * 2, span * 2]}
            cellSize={1}
            cellThickness={0.4}
            cellColor={confirmedLayout ? '#cfccc6' : '#1c2235'}
            sectionSize={4}
            sectionThickness={0.8}
            sectionColor={confirmedLayout ? '#bab6ae' : '#252a45'}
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
            rooms={confirmedLayout?.rooms || detection?.rooms}
            active={isWalkthrough}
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
