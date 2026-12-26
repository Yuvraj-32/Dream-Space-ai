/* "Save image" in the 3D view: draws what the camera sees once more, larger and without the
 * editing marks (grid, outlines), and hands it to the browser as a PNG download. */

import { Vector2 } from 'three'
import { makeLook } from './photoLook.js'

const LONG_SIDE = 2560       // px; sharp on an A4 page and in a client presentation

/** The current view as a PNG blob. `three` is React Three Fiber's state ({ gl, scene, camera }). */
export async function pictureOf({ gl, scene, camera }) {
  const { width, height } = gl.getSize(new Vector2())
  const ratio = gl.getPixelRatio()
  const k = LONG_SIDE / Math.max(width, height)
  const marks = []
  scene.traverse((o) => {
    if (o.visible && (o.userData.editMark || o.material?.wireframe)) { marks.push(o); o.visible = false }
  })
  let blob
  try {
    gl.setPixelRatio(1)
    gl.setSize(Math.round(width * k), Math.round(height * k), false)
    const w = Math.round(width * k), h = Math.round(height * k)
    try {
      const look = makeLook(gl, scene, camera, w, h)                        // saved pictures always get the full look
      try { look.render() } finally { look.dispose() }
    } catch (err) {
      console.warn('High quality picture failed, saving a plain one:', err)
      gl.setRenderTarget(null)
      gl.render(scene, camera)
    }
    blob = new Promise((done) => gl.domElement.toBlob(done, 'image/png'))   // copied now, encoded later
  } finally {
    for (const o of marks) o.visible = true
    gl.setPixelRatio(ratio)
    gl.setSize(width, height, false)
    gl.render(scene, camera)                                                // no flash on screen
  }
  blob = await blob
  if (!blob) throw new Error('The browser could not create the picture')
  return blob
}

/** "3br cad.jpg", "Master Bedroom" -> "3br cad - Master Bedroom.png" */
export function imageName(planFile, view) {
  const plan = (planFile || '').replace(/\.[a-z0-9]+$/i, '')
  const clean = (s) => s.replace(/[\\/:*?"<>|\s]+/g, ' ').trim()
  return `${[clean(plan) || 'DreamSpace', clean(view || '')].filter(Boolean).join(' - ')}.png`
}

export function download(blob, name) {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = name
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 10000)
}
