import { useEffect, useLayoutEffect, useMemo, useRef } from 'react'
import { useThree } from '@react-three/fiber'
import * as THREE from 'three'
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js'
import { growOutline, hasCeiling } from './interior'

/* ─── Daylight on every surface ─────────────────────────────────────────────
 * Scales the ambient light of every MeshStandardMaterial (walls, floors, doors, furniture)
 * by the light volume. Set on the prototype so that materials made anywhere, now or when a
 * texture arrives, take part; with strength 0 the shader gives exactly three's own result.
 */
const emptyVolume = new THREE.Data3DTexture(new Uint8Array(4), 1, 1, 1)
emptyVolume.needsUpdate = true
const light = {
  uRoomLight: { value: emptyVolume },
  uRoomLightMin: { value: new THREE.Vector3() },
  uRoomLightSize: { value: new THREE.Vector3(1, 1, 1) },
  uRoomLightOn: { value: 0 },            // 0 = off, 1 = as seen indoors
  uRoomLamps: { value: 0 },              // 1 = the volume holds lamps, not daylight
  uWear: { value: 0.3 },                 // how much the gloss of tiled surfaces varies
}

THREE.MeshStandardMaterial.prototype.onBeforeCompile = function roomLight(shader) {
  Object.assign(shader.uniforms, light)
  shader.vertexShader = shader.vertexShader
    .replace('#include <common>', '#include <common>\nvarying vec3 vRoomPos;')
    .replace('#include <project_vertex>', `#include <project_vertex>
      vec4 roomPos = vec4( transformed, 1.0 );
      #ifdef USE_INSTANCING
        roomPos = instanceMatrix * roomPos;
      #endif
      vRoomPos = ( modelMatrix * roomPos ).xyz;`)
  shader.fragmentShader = shader.fragmentShader
    .replace('#include <common>', `#include <common>
      varying vec3 vRoomPos;
      uniform sampler3D uRoomLight;
      uniform vec3 uRoomLightMin, uRoomLightSize;
      uniform float uRoomLightOn, uRoomLamps, uWear;
      float wearHash( vec3 p ) { p = fract( p * 0.3183099 + 0.1 ); p *= 17.0; return fract( p.x * p.y * p.z * ( p.x + p.y + p.z ) ); }
      float wearNoise( vec3 p ) {
        vec3 i = floor( p ), f = fract( p ); f = f * f * ( 3.0 - 2.0 * f );
        return mix( mix( mix( wearHash( i ), wearHash( i + vec3( 1, 0, 0 ) ), f.x ), mix( wearHash( i + vec3( 0, 1, 0 ) ), wearHash( i + vec3( 1, 1, 0 ) ), f.x ), f.y ),
                    mix( mix( wearHash( i + vec3( 0, 0, 1 ) ), wearHash( i + vec3( 1, 0, 1 ) ), f.x ), mix( wearHash( i + vec3( 0, 1, 1 ) ), wearHash( i + vec3( 1, 1, 1 ) ), f.x ), f.y ), f.z );
      }
      float roomLightAt( vec3 n ) {
        vec3 at = ( vRoomPos + n * 0.18 - uRoomLightMin ) / uRoomLightSize;   // just off the surface
        vec4 t = texture( uRoomLight, at.xzy );
        float up = max( vRoomPos.y, 0.0 ), down = max( uRoomLightSize.y - vRoomPos.y, 0.0 );
        float edge = ( 1.0 - abs( n.y ) ) * ( 0.22 * exp( - up / 0.15 ) + 0.16 * exp( - down / 0.2 ) );
        float straight = dot( t.rgb, n );
        if ( straight < 0.0 ) straight *= 1.0 - 0.9 * uRoomLamps;             // the ceiling around a lamp is lit from the floor
        return max( t.a + straight, 0.12 ) * ( 1.0 - edge );
      }`)
    // Real floors are not evenly polished; it also hides that a picture repeats. Gloss only, never colour.
    .replace('#include <roughnessmap_fragment>', `#include <roughnessmap_fragment>
      #ifdef USE_ROUGHNESSMAP
        roughnessFactor = clamp( roughnessFactor * ( 1.0 + uWear * ( wearNoise( vRoomPos * 1.7 ) + 0.5 * wearNoise( vRoomPos * 6.1 ) - 0.75 ) ), 0.03, 1.0 );
      #endif`)
    .replace('#include <lights_fragment_end>', `
      if ( uRoomLightOn > 0.0 ) {
        vec3 roomNormal = inverseTransformDirection( normal, viewMatrix );
        float k = mix( 1.0, roomLightAt( roomNormal ), uRoomLightOn );
        #if defined( RE_IndirectDiffuse )
          irradiance *= k * ( 1.0 + 0.15 * uRoomLightOn * max( - roomNormal.y, 0.0 ) );   // floor light on the ceiling
          iblIrradiance *= k * ( 1.0 - 0.7 * uRoomLightOn );                              // the studio lights one side only
        #endif
        #if defined( RE_IndirectSpecular )
          radiance *= k;
        #endif
      }
      #include <lights_fragment_end>`)
}

/** Puts a finished light volume (buildLightVolume) on the surfaces. `on`: 0 = off .. 1 = full. */
export function RoomLight({ volume, height, on, lamps = false }) {
  const tex = useMemo(() => {
    const t = new THREE.Data3DTexture(Uint16Array.from(volume.data, THREE.DataUtils.toHalfFloat), volume.nx, volume.nz, volume.ny)
    t.type = THREE.HalfFloatType
    t.minFilter = t.magFilter = THREE.LinearFilter
    t.needsUpdate = true
    return t
  }, [volume])

  useLayoutEffect(() => {
    light.uRoomLight.value = tex
    light.uRoomLamps.value = lamps ? 1 : 0
    light.uRoomLightMin.value.set(volume.min[0], 0, volume.min[1])
    light.uRoomLightSize.value.set(volume.size[0], height, volume.size[1])
    return () => { light.uRoomLight.value = emptyVolume; tex.dispose() }
  }, [tex, volume, height, lamps])
  // Not a layout effect: RendererSetup must have made the studio reflections first, without this.
  useEffect(() => {
    light.uRoomLightOn.value = on
    return () => { light.uRoomLightOn.value = 0 }
  }, [on])
  return null
}

/* ─── Many boxes, one draw call ────────────────────────────────────────────
 * boxes: [{x, y, z, sx, sy, sz, yaw}] in world metres. */
const unitBox = new THREE.BoxGeometry(1, 1, 1)
export function Boxes({ boxes, material, castShadow = false }) {
  const ref = useRef(null)
  useLayoutEffect(() => {
    const m = ref.current
    if (!m) return
    const o = new THREE.Object3D()
    boxes.forEach((b, i) => {
      o.position.set(b.x, b.y, b.z)
      o.rotation.set(0, b.yaw || 0, 0)
      o.scale.set(b.sx, b.sy, b.sz)
      o.updateMatrix()
      m.setMatrixAt(i, o.matrix)
    })
    m.instanceMatrix.needsUpdate = true
    m.computeBoundingSphere()
  }, [boxes])
  if (!boxes.length) return null
  return <instancedMesh key={boxes.length} ref={ref} args={[unitBox, material, boxes.length]} castShadow={castShadow} receiveShadow raycast={() => null} />
}

/* ─── Ceilings ──────────────────────────────────────────────────────────────
 * Drawn only when looking around inside; from above the model stays open. Two layers: the
 * rooms' own ceilings, and just above them the `roof` (buildLightVolume), which reaches over
 * the walls: it keeps the sun out along their tops and closes places that belong to no room. */
const ceilingMat = new THREE.MeshStandardMaterial({ color: '#fbfaf8', roughness: 0.95, side: THREE.DoubleSide, shadowSide: THREE.DoubleSide })
const shapeOf = (pts) => new THREE.Shape(pts.map(([x, z]) => new THREE.Vector2(x, -z)))
export function Ceilings({ rooms, roof, height }) {
  const own = useMemo(() => rooms.filter(hasCeiling).map((r) => shapeOf(growOutline(r.pg, 0.06))), [rooms])
  const slab = useMemo(() => roof.map(([x1, z1, x2, z2]) => shapeOf([[x1, z1], [x2, z1], [x2, z2], [x1, z2]])), [roof])
  return (
    <group rotation={[-Math.PI / 2, 0, 0]}>
      {[[own, height], [slab, height + 0.03]].map(([shapes, y], i) => shapes.length > 0 && (
        <mesh key={i} position={[0, 0, y]} material={ceilingMat} castShadow receiveShadow raycast={() => null}>
          <shapeGeometry args={[shapes]} />
        </mesh>
      ))}
    </group>
  )
}

/* ─── What you see through the windows: soft sky and plain ground ────────── */
const skyMat = new THREE.ShaderMaterial({
  uniforms: { night: { value: 0 }, tonesLater: { value: 0 } },     // tonesLater: the exposure, set by photoLook.js
  side: THREE.BackSide, depthWrite: false, fog: false,
  vertexShader: 'varying float h; void main() { h = normalize( position ).y; gl_Position = projectionMatrix * modelViewMatrix * vec4( position, 1.0 ); }',
  fragmentShader: `varying float h; uniform float night, tonesLater; void main() {
    vec3 sky = mix( vec3( 0.93, 0.95, 0.96 ), vec3( 0.62, 0.77, 0.92 ), smoothstep( 0.0, 0.55, h ) );
    gl_FragColor = vec4( mix( vec3( 0.80, 0.81, 0.77 ), sky, smoothstep( - 0.02, 0.01, h ) ), 1.0 );
    gl_FragColor.rgb = mix( gl_FragColor.rgb, mix( vec3( 0.035, 0.04, 0.05 ), mix( vec3( 0.16, 0.19, 0.27 ), vec3( 0.05, 0.075, 0.14 ), smoothstep( 0.0, 0.5, h ) ), smoothstep( - 0.02, 0.01, h ) ), night );
    if ( tonesLater > 0.0 ) {                                      // as lightFor() there
      vec3 c = pow( gl_FragColor.rgb, vec3( 2.2 ) );
      float top = max( c.r, max( c.g, c.b ) );
      if ( top >= 0.76 ) { float peak = 0.0576 / ( 1.0 - top ) + 0.52, pale = 1.0 - 1.0 / ( 0.15 * ( peak - top ) + 1.0 ); c = ( c - pale * top ) / ( 1.0 - pale ) * peak / top; }
      float low = min( c.r, min( c.g, c.b ) );
      gl_FragColor.rgb = ( c + ( low < 0.04 ? sqrt( low / 6.25 ) - low : 0.04 ) ) / tonesLater;
    }
  }`,
})
export function Outside({ span, evening }) {
  useLayoutEffect(() => { skyMat.uniforms.night.value = evening ? 1 : 0 }, [evening])
  return (
    <mesh material={skyMat} renderOrder={-1} raycast={() => null}>
      <sphereGeometry args={[span * 3 + 20, 32, 16]} />
    </mesh>
  )
}

/* ─── Shadows only when something moved ─────────────────────────────────────
 * The sun and the house stand still, so the shadow map is drawn again when the scene is
 * re-rendered by React (a door opens, furniture is hidden, walls get higher), not every frame. */
export function StillShadows() {
  const gl = useThree((s) => s.gl)
  useEffect(() => {
    gl.shadowMap.autoUpdate = false
    return () => { gl.shadowMap.autoUpdate = true }
  }, [gl])
  useEffect(() => { gl.shadowMap.needsUpdate = true })
  return null
}

/* ─── Things that never move, drawn together ────────────────────────────────
 * Joins all meshes below it that share a material into one, so a furnished flat takes a
 * dozen draw calls instead of hundreds. For parts without click handlers. */
export function Merged({ children }) {
  const parts = useRef(null), joined = useRef(null)
  useLayoutEffect(() => {
    const src = parts.current, out = joined.current
    src.updateWorldMatrix(true, true)
    const byMaterial = new Map()
    src.traverse((m) => {
      if (!m.isMesh) return
      const key = `${m.material.uuid}|${m.castShadow}|${m.receiveShadow}`
      if (!byMaterial.has(key)) byMaterial.set(key, { m, geos: [] })
      const g = m.geometry.index ? m.geometry.toNonIndexed() : m.geometry.clone()
      for (const name of Object.keys(g.attributes)) if (!['position', 'normal', 'uv'].includes(name)) g.deleteAttribute(name)
      byMaterial.get(key).geos.push(g.applyMatrix4(m.matrixWorld))
    })
    for (const { m, geos } of byMaterial.values()) {
      const mesh = new THREE.Mesh(mergeGeometries(geos), m.material)
      mesh.castShadow = m.castShadow
      mesh.receiveShadow = m.receiveShadow
      mesh.raycast = () => null
      out.add(mesh)
      geos.forEach((g) => g.dispose())
    }
    src.visible = false
    return () => {
      src.visible = true
      for (const mesh of [...out.children]) { out.remove(mesh); mesh.geometry.dispose() }
    }
  }, [children])
  return <><group ref={parts}>{children}</group><group ref={joined} /></>
}
