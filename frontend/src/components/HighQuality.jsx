import { useEffect, useMemo } from 'react'
import { useFrame, useThree } from '@react-three/fiber'
import { makeLook } from './photoLook'

const MOST = 3840 * 2160

/** Draws the live view with the photo look instead of plainly. Mounted only while it is switched on. */
export default function HighQuality() {
  const { gl, scene, camera, size, viewport } = useThree()
  // Equally sharp on every screen: always 2 pixels per point, scaled down where the screen shows fewer.
  // Only very large windows get less (MOST pixels in all), but never fewer than the screen itself has.
  const detail = Math.max(viewport.dpr, Math.min(2, Math.sqrt(MOST / (size.width * size.height))))
  const width = Math.floor(size.width * detail), height = Math.floor(size.height * detail)
  const look = useMemo(() => makeLook(gl, scene, camera, width, height, true), [gl, scene, camera, width, height])
  useEffect(() => () => look.dispose(), [look])
  useFrame(() => look.render(), 1)                 // a priority above 0 takes over the drawing
  return null
}
