import { useLayoutEffect, useMemo, useRef } from 'react'
import * as THREE from 'three'
import { shadeMat } from './Furniture3D'

/* What is seen of the lights (evening.js); what they light is in the light volume. */
const ring = new THREE.CylinderGeometry(0.058, 0.058, 0.012, 24)
const disc = new THREE.CylinderGeometry(0.044, 0.044, 0.014, 24)
const ringMat = new THREE.MeshStandardMaterial({ color: '#f4f2ee', roughness: 0.6 })
const discMat = new THREE.MeshBasicMaterial({ color: '#dcdad4' })
const OFF = new THREE.Color('#dcdad4'), WARM = new THREE.Color('#ffd9a6')
const GLOW = 24             // brighter than white, so that only lamps bloom (HighQuality.jsx)

function Discs({ at, geometry, material, y }) {
  const ref = useRef(null)
  useLayoutEffect(() => {
    const m = new THREE.Matrix4()
    at.forEach((l, i) => ref.current.setMatrixAt(i, m.makeTranslation(l.x, y, l.z)))
    ref.current.instanceMatrix.needsUpdate = true
    ref.current.computeBoundingSphere()
  }, [at, y])
  return <instancedMesh ref={ref} args={[geometry, material, at.length]} raycast={() => null} />
}

/** `show`: draw the ceiling lights (from above there is no ceiling to hold them). */
export function Lamps({ lamps, height, evening, show }) {
  const ceiling = useMemo(() => lamps.filter((l) => l.kind === 'ceiling'), [lamps])
  useLayoutEffect(() => {
    discMat.color.copy(evening ? WARM : OFF)
    if (evening) discMat.color.multiplyScalar(GLOW)
    shadeMat.emissive.copy(WARM)
    shadeMat.emissiveIntensity = evening ? 0.9 : 0
    return () => { shadeMat.emissiveIntensity = 0 }
  }, [evening])
  if (!show || !ceiling.length) return null
  return (
    <group key={ceiling.length}>
      <Discs at={ceiling} geometry={ring} material={ringMat} y={height - 0.004} />
      <Discs at={ceiling} geometry={disc} material={discMat} y={height - 0.006} />
    </group>
  )
}
