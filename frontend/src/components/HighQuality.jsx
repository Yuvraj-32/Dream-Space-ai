import { useEffect, useMemo } from 'react'
import { useFrame, useThree } from '@react-three/fiber'
import { makeLook } from './photoLook'

/** Draws the live view with the photo look instead of plainly. Mounted only while it is switched on. */
export default function HighQuality() {
  const { gl, scene, camera, size } = useThree()
  const look = useMemo(() => makeLook(gl, scene, camera, size.width, size.height, true), [gl, scene, camera, size.width, size.height])
  useEffect(() => () => look.dispose(), [look])
  useFrame(() => look.render(), 1)                 // a priority above 0 takes over the drawing
  return null
}
