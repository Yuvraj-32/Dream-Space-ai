import { useEffect, useState } from 'react'
import * as THREE from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'

/* Free CC0 models (public/furniture/LICENSE.md), already turned to face +Z, centred and
 * standing on the floor. They load once, in the background; until then, or if a file is
 * missing, Furniture3D draws its own simple version of that piece. */
const FILES = ['armchair', 'coffee_table', 'tv_unit', 'side_table', 'bookshelf', 'plant_tall', 'plant_low', 'vase']
let loading = null

const load = () => (loading ||= Promise.all(FILES.map(async (name) => {
  try {
    const { scene } = await new GLTFLoader().loadAsync(`/furniture/${name}.glb`)
    const parts = [], box = new THREE.Box3().setFromObject(scene)
    scene.traverse((m) => {
      if (!m.isMesh) return
      m.material.side = /leaves/.test(m.material.name) ? THREE.DoubleSide : THREE.FrontSide
      parts.push({ geometry: m.geometry, material: m.material })
    })
    return [name, { parts, size: box.getSize(new THREE.Vector3()) }]
  } catch {
    return [name, null]
  }
})).then((all) => Object.fromEntries(all.filter(([, m]) => m))))

/** Name → {parts, size} once loaded; null before that. */
export function useFurnitureModels() {
  const [models, setModels] = useState(null)
  useEffect(() => {
    let on = true
    load().then((m) => { if (on) setModels(m) })
    return () => { on = false }
  }, [])
  return models
}
