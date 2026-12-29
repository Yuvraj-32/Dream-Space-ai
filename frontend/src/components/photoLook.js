import { Color, Vector2 } from 'three'
import { EffectComposer } from 'three/examples/jsm/postprocessing/EffectComposer.js'
import { RenderPass } from 'three/examples/jsm/postprocessing/RenderPass.js'
import { GTAOPass } from 'three/examples/jsm/postprocessing/GTAOPass.js'
import { UnrealBloomPass } from 'three/examples/jsm/postprocessing/UnrealBloomPass.js'
import { OutputPass } from 'three/examples/jsm/postprocessing/OutputPass.js'

/* The "High quality" look: soft shade where things touch or meet, and a glow around lamps.
 * Colours stay as chosen: only light brighter than white glows, and there is no colour grade.
 * All from three.js itself. Costs too much for walking around on a basic laptop, so it is a switch. */
/** The light that three's NeutralToneMapping turns into `shown` (both linear): it undoes that curve. */
export function lightFor([r, g, b], exposure = 1) {
  const START = 0.76, d = 1 - START, top = Math.min(0.995, Math.max(r, g, b))
  let c = [r, g, b]
  if (top >= START) {
    const peak = (d * d) / (1 - top) - d + START, pale = 1 - 1 / (0.15 * (peak - top) + 1)
    c = c.map((v) => (((v - pale * top) / (1 - pale)) * peak) / top)
  }
  const low = Math.max(0, Math.min(...c)), lift = low < 0.04 ? Math.sqrt(low / 6.25) - low : 0.04
  return c.map((v) => (v + lift) / exposure)
}

/** `live`: for the moving view, with the shade worked out at half size and with fewer samples. */
export function makeLook(gl, scene, camera, width, height, live = false) {
  const composer = new EffectComposer(gl)
  composer.setPixelRatio(1)
  composer.renderTarget1.samples = composer.renderTarget2.samples = 4      // smooth edges
  const shade = new GTAOPass(scene, camera, width, height, undefined,
    { radius: 0.35, distanceExponent: 1.4, thickness: 0.6, scale: 1.1, samples: live ? 8 : 16, screenSpaceRadius: false },
    { radius: live ? 5 : 10, samples: live ? 8 : 16, rings: 2, depthPhi: 2, normalPhi: 3 })
  shade.blendIntensity = 0.75
  const drawShade = shade.render.bind(shade)
  shade.render = (...args) => {                                            // glass, soft shadows and outlines are no solid things
    const hidden = []
    scene.traverse((o) => {
      if (o.visible && o.isMesh && (o.userData.editMark || o.material?.wireframe || o.material?.depthWrite === false)) { hidden.push(o); o.visible = false }
    })
    try { drawShade(...args) } finally { for (const o of hidden) o.visible = true }
  }
  const glow = new UnrealBloomPass(new Vector2(width, height), 0.05, 0.4, 12)       // far above any sunlit wall
  for (const pass of [new RenderPass(scene, camera), shade, glow, new OutputPass()]) composer.addPass(pass)
  composer.setSize(width, height)
  if (live) shade.setSize(Math.ceil(width / 2), Math.ceil(height / 2))
  return {
    /** Tones are set last here, for the whole picture: what is plain colour otherwise (background, sky) and
     * glass, which would look milky, are prepared for that while drawing. */
    render() {
      const glass = new Map(), skies = new Set(), was = scene.background
      scene.traverse(({ material: m }) => {
        if (m?.name === 'window glass') glass.set(m, m.opacity)
        if (m?.uniforms?.tonesLater) skies.add(m)
      })
      try {
        for (const m of glass.keys()) m.opacity *= 0.3
        for (const m of skies) m.uniforms.tonesLater.value = gl.toneMappingExposure
        if (was?.isColor) scene.background = new Color(...lightFor(was.toArray(), gl.toneMappingExposure))
        composer.render()
      } finally {
        for (const [m, o] of glass) m.opacity = o
        for (const m of skies) m.uniforms.tonesLater.value = 0
        scene.background = was
      }
    },
    dispose() { for (const p of composer.passes) p.dispose?.(); composer.dispose() },
  }
}
