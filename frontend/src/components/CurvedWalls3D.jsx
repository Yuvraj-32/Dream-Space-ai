import { useEffect, useMemo } from 'react'
import * as THREE from 'three'
import { DEFAULT_MATERIAL_ID } from '../materials/registry'
import { wallFaceMaterials, useMaterialVersion } from '../materials/wallSurface'
import { curveWindows, partOf, wallMesh, outlineOf, frameMesh, skirtingMesh, sweep, newMesh } from './curvedWalls'

/* Draws the curved walls worked out in curvedWalls.js: each as one smooth mesh that is picked and
 * painted as a whole, with its glass, window frames and skirting. */

const FACES = ['front', 'back', 'caps', 'ends']            // the mesh's groups, in this order

function geometryOf(mesh) {
  const g = new THREE.BufferGeometry(), quads = FACES.flatMap((f) => mesh[f])
  const position = [], normal = [], uv = [], index = []
  quads.forEach((quad, i) => {
    for (const [x, y, z, nx, ny, nz, u, v] of quad) { position.push(x, y, z); normal.push(nx, ny, nz); uv.push(u, v) }
    index.push(4 * i, 4 * i + 1, 4 * i + 2, 4 * i, 4 * i + 2, 4 * i + 3)
  })
  g.setAttribute('position', new THREE.Float32BufferAttribute(position, 3))
  g.setAttribute('normal', new THREE.Float32BufferAttribute(normal, 3))
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2))
  g.setIndex(index)
  let start = 0
  FACES.forEach((f, i) => { g.addGroup(start, mesh[f].length * 6, i); start += mesh[f].length * 6 })
  g.userData.back = [mesh.front.length * 2, (mesh.front.length + mesh.back.length) * 2]      // triangles of the back side
  return g
}

/** Geometry that is thrown away with the thing it was made for. */
function useGeometry(make, deps) {
  const g = useMemo(make, deps)                            // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => g.dispose(), [g])
  return g
}

function CurvedWall({ curve, wallHeight, sides, custom, selected, onSelectWall }) {
  useMaterialVersion()                                     // textures arrive later
  const geometry = useGeometry(() => geometryOf(wallMesh(curve, wallHeight, curveWindows(curve, wallHeight, sides))), [curve, wallHeight, sides])
  const outline = useGeometry(() => {
    const lines = selected ? outlineOf(curve, wallHeight, curveWindows(curve, wallHeight, sides)) : []
    return new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(lines, 3))
  }, [curve, wallHeight, sides, selected])

  // The pattern is laid out over the whole curve at once, so it runs on past windows without a seam.
  const mats = (c) => wallFaceMaterials(c?.materialId || DEFAULT_MATERIAL_ID, c?.color, curve.length, wallHeight, curve.thickness)
  let material
  if (!custom?.front && !custom?.back) material = wallFaceMaterials(DEFAULT_MATERIAL_ID, undefined, 1, 1, 1)[4]
  else {
    const front = mats(custom.front), back = mats(custom.back)
    material = [front[4], back[5], front[2], front[0]]
  }
  [].concat(material).forEach((m) => { m.shadowSide = THREE.DoubleSide })

  return (
    <>
      <mesh
        castShadow
        receiveShadow
        geometry={geometry}
        material={material}
        onClick={(e) => {
          e.stopPropagation()
          const [from, to] = geometry.userData.back
          onSelectWall?.(curve.id, e.faceIndex >= from && e.faceIndex < to ? 'back' : 'front')
        }}
      />
      {selected && (
        <lineSegments geometry={outline} raycast={() => null}>
          <lineBasicMaterial color="#b8553a" transparent opacity={0.7} />
        </lineSegments>
      )}
    </>
  )
}

export default function CurvedWalls({ curves, rooms, sides, wallHeight, surfaceCustomizations, selectedSurface, onSelectWall, glass, joinery }) {
  const panes = useGeometry(() => {
    const mesh = newMesh()
    for (const c of curves) {
      for (const w of curveWindows(c, wallHeight, sides)) {
        sweep(mesh, partOf(c, w).line, { s0: w.s0, s1: w.s1, y0: w.sill, y1: w.head, depth: 0.02 })
      }
    }
    return geometryOf(mesh)
  }, [curves, wallHeight, sides])
  const trim = useGeometry(() => {
    const mesh = newMesh()
    for (const c of curves) { frameMesh(mesh, c, curveWindows(c, wallHeight, sides)); skirtingMesh(mesh, c, rooms) }
    return geometryOf(mesh)
  }, [curves, wallHeight, sides, rooms])
  return (
    <>
      {curves.map((c) => (
        <CurvedWall
          key={c.id} curve={c} wallHeight={wallHeight} sides={sides} custom={surfaceCustomizations[c.id]}
          selected={selectedSurface?.type === 'wall' && selectedSurface.id === c.id} onSelectWall={onSelectWall}
        />
      ))}
      <mesh geometry={panes} material={glass} raycast={() => null} />
      <mesh geometry={trim} material={joinery} castShadow receiveShadow raycast={() => null} />
    </>
  )
}
