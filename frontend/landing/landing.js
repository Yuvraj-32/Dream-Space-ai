// Hero: a pencil drawing that becomes the real room only where the visitor moves over it.
const hero = document.querySelector('.hero'), canvas = hero.querySelector('canvas'), g = canvas.getContext('2d')
const hint = hero.querySelector('.hint'), still = matchMedia('(prefers-reduced-motion: reduce)')
const PAPER = '242,235,223'
const mask = document.createElement('canvas'), m = mask.getContext('2d')      // where the room has been painted in
const paint = document.createElement('canvas'), c = paint.getContext('2d')    // the room, cut to that mask
const MASK = 0.5                                                              // mask resolution relative to the canvas

let W, H, ratio, box, tall, dirty = false, painted = 0, last = null
const load = (src) => { const i = new Image(); i.src = src; return i.decode().then(() => i) }
const drawing = load('/landing/sketch.webp'), photo = load('/landing/day.webp')
let sketch, room

// On arrival the pencil draws the room, object by object; colour still waits for the visitor.
const pencil = document.createElement('canvas'), n = pencil.getContext('2d')   // the part drawn so far
const veil = document.createElement('canvas'), o = veil.getContext('2d', { willReadFrequently: true })
let order = null, drawn = 1
async function drawIn() {
  if (still.matches || scrollY > 50) return
  drawn = 0
  try {
    const [map] = await Promise.all([load('/landing/draw-order.webp'), drawing])
    veil.width = map.width; veil.height = map.height; o.drawImage(map, 0, 0)
    const px = o.getImageData(0, 0, map.width, map.height)
    order = new Uint8Array(px.data.length / 4)
    for (let i = 0; i < order.length; i++) order[i] = px.data[i * 4]
    const from = performance.now()
    const step = (t) => {
      const k = Math.min(1, Math.max(0, (t - from) / 2600)), now = (k * (1.6 - 0.6 * k)) * 285
      for (let i = 0; i < order.length; i++) px.data[i * 4 + 3] = Math.min(255, Math.max(0, (now - order[i]) * 9))
      o.putImageData(px, 0, 0)
      pencil.width = 1920; pencil.height = 1080
      n.drawImage(sketch, 0, 0, 1920, 1080); n.globalCompositeOperation = 'destination-in'; n.drawImage(veil, 0, 0, 1920, 1080)
      n.globalCompositeOperation = 'destination-over'; n.fillStyle = 'rgb(243,236,225)'; n.fillRect(0, 0, 1920, 1080)   // still blank paper
      drawn = k; redraw()
      if (k < 1) requestAnimationFrame(step)
    }
    requestAnimationFrame(step)
  } catch { drawn = 1; redraw() }
}

function size() {
  const before = mask.width && Object.assign(document.createElement('canvas'), { width: mask.width, height: mask.height })
  if (before) before.getContext('2d').drawImage(mask, 0, 0)
  ratio = Math.min(devicePixelRatio || 1, 2)
  W = canvas.width = paint.width = Math.round(hero.clientWidth * ratio)
  H = canvas.height = paint.height = Math.round(hero.clientHeight * ratio)
  mask.width = W * MASK; mask.height = H * MASK
  if (before) m.drawImage(before, 0, 0, mask.width, mask.height)              // keep what was already painted
  tall = W / H < 0.8
  const s = tall ? Math.max((H * 0.6) / 1080, (W * 1.25) / 1920) : Math.max((W * 0.84) / 1920, H / 1080)
  box = tall ? [W - 1920 * s * 0.86, H - 1080 * s, 1920 * s, 1080 * s] : [Math.max(W * 0.2, W - 1920 * s * 0.93), (H - 1080 * s) / 2, 1920 * s, 1080 * s]
  redraw()
}

function redraw() { if (!dirty) { dirty = true; requestAnimationFrame(draw) } }

function draw() {
  dirty = false
  g.fillStyle = `rgb(${PAPER})`; g.fillRect(0, 0, W, H)
  if (sketch && (drawn === 1 || order)) { g.globalCompositeOperation = 'multiply'; g.drawImage(drawn < 1 ? pencil : sketch, ...box); g.globalCompositeOperation = 'source-over' }
  if (room && painted) {
    c.globalCompositeOperation = 'source-over'; c.clearRect(0, 0, W, H); c.drawImage(mask, 0, 0, W, H)
    c.globalCompositeOperation = 'source-in'; c.drawImage(room, ...box)
    g.drawImage(paint, 0, 0)
  }
  // The picture fades into blank paper behind the headline.
  const f = tall ? g.createLinearGradient(0, box[1], 0, box[1] + H * 0.16) : g.createLinearGradient(W * 0.22, 0, W * 0.62, 0)
  f.addColorStop(0, `rgb(${PAPER})`); f.addColorStop(0.35, `rgba(${PAPER},.82)`); f.addColorStop(1, `rgba(${PAPER},0)`)
  g.fillStyle = f; g.fillRect(0, 0, W, H)
  if (!tall) {                                                                // and behind the menu
    const top = g.createLinearGradient(0, 0, 0, 120 * ratio)
    top.addColorStop(0, `rgb(${PAPER})`); top.addColorStop(0.5, `rgba(${PAPER},.94)`); top.addColorStop(1, `rgba(${PAPER},0)`)
    g.fillStyle = top; g.fillRect(0, 0, W, 120 * ratio)
  }
}

function dab(x, y, r, strength) {
  x *= MASK; y *= MASK; r *= MASK
  const b = m.createRadialGradient(x, y, r * 0.3, x, y, r)
  b.addColorStop(0, `rgba(0,0,0,${strength})`); b.addColorStop(1, 'rgba(0,0,0,0)')
  m.fillStyle = b; m.fillRect(x - r, y - r, 2 * r, 2 * r)
}

/** Paint from the last point to this one (viewport coordinates). */
function brush(clientX, clientY) {
  const b = hero.getBoundingClientRect(), x = (clientX - b.left) * ratio, y = (clientY - b.top) * ratio
  if (!last) { last = [x, y]; return }                                        // arriving is not yet a stroke
  const [px, py] = last, far = Math.hypot(x - px, y - py), r = Math.max(W, H) * (tall ? 0.11 : 0.085)
  const n = Math.max(1, Math.ceil(far / (r * 0.22)))
  for (let i = 1; i <= n; i++) dab(px + ((x - px) * i) / n, py + ((y - py) * i) / n, r, 0.34)
  last = [x, y]
  if (x > box[0] && y > box[1]) painted += far / ratio
  if (painted > 900) hint.classList.add('done')
  redraw()
}

hero.addEventListener('pointermove', (e) => { if (e.pointerType !== 'touch') brush(e.clientX, e.clientY) })
hero.addEventListener('pointerleave', () => { last = null })
// Touch events keep arriving while the page scrolls, so a finger always paints.
hero.addEventListener('touchstart', () => { last = null }, { passive: true })
hero.addEventListener('touchmove', (e) => brush(e.touches[0].clientX, e.touches[0].clientY), { passive: true })

// The hint is also a button: it colours the whole room, for keyboard users or anyone in a hurry.
hint.addEventListener('click', () => {
  const from = performance.now(), time = still.matches ? 1 : 1500
  painted = 1e4; hint.classList.add('done')
  const step = (t) => {
    const k = Math.min(1, Math.max(0, (t - from) / time))
    dab(W * 0.7, H * 0.55, Math.hypot(W, H) * 1.25 * k + 1, k < 1 ? 0.2 : 1); redraw()
    if (k < 1) requestAnimationFrame(step); else { m.fillStyle = '#000'; m.fillRect(0, 0, mask.width, mask.height); redraw() }
  }
  requestAnimationFrame(step)
})

size()
addEventListener('resize', size)
drawing.then((i) => { sketch = i; redraw() })
drawIn()
photo.then((i) => { room = i; redraw() })

// The menu becomes a solid bar once the hero has scrolled away.
new IntersectionObserver(([e]) => document.body.classList.toggle('past', !e.isIntersecting), { rootMargin: '-80px 0px 0px' }).observe(hero)
// It slides away after the questions, once the door scene reaches the top of the screen.
new IntersectionObserver(([e]) => document.body.classList.toggle('ending', e.isIntersecting), { rootMargin: '0px 0px -90%' }).observe(document.querySelector('footer'))

// How it works: pre-rendered frames of the plan building itself, driven by scroll.
const how = document.querySelector('.how'), build = how.querySelector('.build')
const view = build.querySelector('canvas'), v = view.getContext('2d'), parts = [...build.querySelectorAll('.part')]
const COUNT = 112, BUILT = 71, frames = new Array(COUNT)
let at = 0, shown = -1, running = false, loading = false

function loadFrames() {
  if (loading) return
  loading = true
  // Coarse first, so a fast scroll always has something close to show; then fill the gaps.
  const order = [0, COUNT - 1], step = navigator.connection?.saveData ? 4 : innerWidth < 700 ? 2 : 1
  for (const k of [12, 6, 4, 2, 1]) if (k >= step) for (let i = 0; i < COUNT; i += k) if (!order.includes(i)) order.push(i)
  const next = () => {
    const i = order.shift()
    if (i !== undefined) load(`/landing/house/${String(i).padStart(3, '0')}.webp`).then((im) => { frames[i] = im; shown = -1; wake() }, () => {}).finally(next)
  }
  for (let k = 0; k < 6; k++) next()
}

function drawHouse() {
  const want = Math.round(Math.min(1, at / 0.94) * (COUNT - 1))
  let i = -1
  for (let d = 0; d < COUNT && i < 0; d++) i = frames[want - d] ? want - d : frames[want + d] ? want + d : -1
  if (i < 0 || i === shown) return
  const im = frames[i], w = view.width, h = view.height, up = w / h < 0.8
  const s = up ? (w * 1.06) / im.width : Math.min((w * 0.7) / im.width, (h * 1.04) / im.height)
  // Beside the words while the house builds, then filling the screen for the walk inside.
  const fill = Math.max(w / im.width, h / im.height), t = Math.min(1, Math.max(0, (i - BUILT) / 7)), k = t * t * (3 - 2 * t)
  const mix = (a, b) => a + (b - a) * k, z = s * (fill / s) ** k
  const x = mix(up ? w / 2 : w * 0.655, w / 2), y = mix(up ? h * 0.63 : h / 2, h / 2)
  v.clearRect(0, 0, w, h)
  v.drawImage(im, x - (im.width * z) / 2, y - (im.height * z) / 2, im.width * z, im.height * z)
  if (i > COUNT - 16) {                                                       // shade for the closing words
    const a = Math.min(1, (i - COUNT + 16) / 10), f = v.createLinearGradient(0, h, up ? 0 : w * 0.28, up ? h * 0.45 : h * 0.4)
    f.addColorStop(0, `rgba(31,19,12,${0.92 * a})`); f.addColorStop(0.45, `rgba(31,19,12,${0.6 * a})`); f.addColorStop(1, 'rgba(31,19,12,0)')
    v.fillStyle = f; v.fillRect(0, 0, w, h)
  }
  shown = i
}

function sizeHouse() {
  const r = Math.min(devicePixelRatio || 1, 2)
  view.width = build.clientWidth * r; view.height = build.clientHeight * r
  v.imageSmoothingQuality = 'high'; shown = -1; wake()
}

let before = 0
function wake() { if (!running) { running = true; before = performance.now(); requestAnimationFrame(scrub) } }
function scrub(t) {
  const b = how.getBoundingClientRect(), goal = Math.min(1, Math.max(0, -b.top / (b.height - innerHeight)))
  const dt = Math.min(0.1, Math.max(0, t - before) / 1000); before = t
  at = still.matches ? goal : at + (goal - at) * (1 - Math.exp(-10 * dt))
  if (Math.abs(goal - at) < 0.0005) at = goal
  drawHouse()
  for (const p of parts) p.classList.toggle('on', at >= +p.dataset.from && at < +p.dataset.to)
  if (at === goal) running = false; else requestAnimationFrame(scrub)
}
// Fetched from the first scroll on, so a visitor who never scrolls never downloads it.
addEventListener('scroll', loadFrames, { passive: true, once: true })
if (scrollY > 0) loadFrames()
addEventListener('scroll', wake, { passive: true })
addEventListener('resize', sizeHouse)
sizeHouse()

// One room, three looks: the chosen one opens outwards from the sample that was clicked.
const looks = document.querySelector('.room'), frame = looks.querySelector('.looks')
looks.addEventListener('click', (e) => {
  const b = e.target.closest('[data-set]'), now = frame.querySelector('.on')
  if (!b || now.dataset.look === b.dataset.set) return
  const r = b.getBoundingClientRect(), f = frame.getBoundingClientRect(), to = frame.querySelector(`[data-look=${b.dataset.set}]`)
  frame.querySelectorAll('picture').forEach((p) => p.classList.remove('under', 'open'))
  now.classList.replace('on', 'under')
  to.style.setProperty('--x', `${r.left + r.width / 2 - f.left}px`); to.style.setProperty('--y', `${r.top + r.height / 2 - f.top}px`)
  to.classList.add('on', 'open')
  looks.querySelectorAll('[data-set]').forEach((x) => x.setAttribute('aria-pressed', x === b))
})

// Who it is for: pointing at a name, focusing or tapping it changes the picture.
const who = document.querySelector('.who')
function pick(e) {
  const b = e.target.closest('[data-who]')
  if (!b) return
  who.querySelectorAll('[data-who]').forEach((x) => { x.setAttribute('aria-pressed', x === b); x.parentElement.classList.toggle('on', x === b) })
  who.querySelectorAll('[data-scene]').forEach((i) => i.classList.toggle('on', i.dataset.scene === b.dataset.who))
}
for (const type of ['pointerover', 'focusin', 'click']) who.addEventListener(type, pick)

// Phone menu.
const menu = document.querySelector('.menu')
document.querySelector('.menu-open').addEventListener('click', () => menu.showModal())
menu.addEventListener('click', (e) => { if (e.target.closest('a, .menu-close')) menu.close() })

// Questions: one open at a time, unfolding smoothly. Without this script the name attribute still keeps it to one.
const faq = [...document.querySelectorAll('.questions details')], folding = new Map()
function fold(d, show) {
  if (d.classList.contains('shown') === show) return
  const from = d.offsetHeight
  folding.get(d)?.cancel()
  d.classList.toggle('shown', show)
  if (show) d.open = true
  d.style.height = 'auto'
  const closed = d.querySelector('summary').offsetHeight + 1, to = show ? d.offsetHeight : closed
  const time = still.matches ? 0 : 450, curve = 'cubic-bezier(.2,.7,.2,1)'
  const a = d.animate({ height: [`${from}px`, `${to}px`] }, { duration: time, easing: curve })
  if (show) d.querySelector('p').animate({ opacity: [0, 1], transform: ['translateY(14px)', 'none'] }, { duration: time, delay: time / 5, easing: curve, fill: 'backwards' })
  folding.set(d, a)
  a.onfinish = () => { d.style.height = ''; if (!show) d.open = false }
}
faq.forEach((d) => {
  d.removeAttribute('name')
  d.querySelector('summary').addEventListener('click', (e) => {
    e.preventDefault()
    const show = !d.classList.contains('shown')
    faq.forEach((o) => fold(o, o === d && show))
  })
})

// Footer: the door opens as the page comes to its end.
const way = document.querySelector('.doorway'), panel = way.querySelector('canvas'), d = panel.getContext('2d')
const OPEN = 28, steps = new Array(OPEN)
let swing = -1
function drawDoor() {
  const b = way.getBoundingClientRect(), seen = (innerHeight - b.top) / b.height
  const want = Math.round(Math.min(1, Math.max(0, (seen - 0.45) / 0.5)) * (OPEN - 1))
  let i = -1
  for (let k = 0; k < OPEN && i < 0; k++) i = steps[want - k] ? want - k : steps[want + k] ? want + k : -1
  if (i < 0 || i === swing) return
  const im = steps[i], w = panel.width, h = panel.height, s = Math.max(w / im.width, h / im.height)
  d.drawImage(im, (w - im.width * s) * (w / h < 1.2 ? 0.93 : 0.82), (h - im.height * s) * 0.6, im.width * s, im.height * s)
  if (w / h < 1.2) { const f = d.createLinearGradient(0, 0, 0, h * 0.2); f.addColorStop(0, '#24150c'); f.addColorStop(1, '#24150c00'); d.fillStyle = f; d.fillRect(0, 0, w, h * 0.2) }
  swing = i
}
function sizeDoor() {
  const r = Math.min(devicePixelRatio || 1, 2)
  panel.width = panel.clientWidth * r; panel.height = panel.clientHeight * r
  d.imageSmoothingQuality = 'high'; swing = -1; drawDoor()
}
new IntersectionObserver((e, o) => {
  if (!e[0].isIntersecting) return
  o.disconnect()
  for (let i = 0; i < OPEN; i++) load(`/landing/door/${String(i).padStart(3, '0')}.webp`).then((im) => { steps[i] = im; swing = -1; drawDoor() }, () => {})
}, { rootMargin: '1500px' }).observe(way)
addEventListener('scroll', drawDoor, { passive: true })
addEventListener('resize', sizeDoor)
sizeDoor()
