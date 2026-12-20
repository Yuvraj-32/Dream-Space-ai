const $ = (q, r = document) => r.querySelector(q), $$ = (q, r = document) => [...r.querySelectorAll(q)]
const NAMES = { signup: 'Sign up', login: 'Log in', link: 'Email link', reset: 'Reset', empty: 'First visit', project: 'My project', editor: 'In the app', client: 'Client view', off: 'Link off' }
$('.review').innerHTML = Object.entries(NAMES).map(([k, n]) => `<a href="#${k}">${n}</a>`).join('')

function show() {
  const id = NAMES[location.hash.slice(1)] ? location.hash.slice(1) : 'signup'
  $$('dialog[open]').forEach((d) => d.close())
  $$('.screen').forEach((s) => s.classList.toggle('on', s.id === id))
  $$('.review a').forEach((a) => a.classList.toggle('on', a.hash === '#' + id))
  scrollTo(0, 0); swing(0); size()
}

// The door beside the form: it opens a little with every field that is filled in properly.
const OPEN = 28, frames = []
for (let i = 0; i < OPEN; i++) { const im = new Image(); im.src = `/landing/door/${String(i).padStart(3, '0')}.webp`; im.onload = () => draw(true); frames.push(im) }
let want = 0, now = 0, busy = false, last = -1
const canvas = () => $('.screen.on .door')
function draw(force) {
  const c = canvas(), i = Math.round(now * (OPEN - 1)), im = frames[i]
  if (!c || !im.naturalWidth || (i === last && !force)) return
  const g = c.getContext('2d'), w = c.width, h = c.height, k = Math.max(w / (im.width * 0.4), h / im.height)
  const x = w / 2 - im.width * 0.777 * k                                      // the doorway sits at 77.7% of the picture
  g.drawImage(im, Math.min(0, Math.max(w - im.width * k, x)), (h - im.height * k) * 0.55, im.width * k, im.height * k); last = i
}
function size() { const c = canvas(); if (!c) return; const r = Math.min(devicePixelRatio, 2); c.width = c.clientWidth * r; c.height = c.clientHeight * r; draw(true) }
function swing(to) { want = to; if (!busy) { busy = true; requestAnimationFrame(move) } }
function move() { now += (want - now) * 0.09; if (Math.abs(want - now) < 0.004) now = want; draw(); if (now === want) busy = false; else requestAnimationFrame(move) }

const good = { name: (v) => v.trim().length > 1, email: (v) => /^\S+@\S+\.\S+$/.test(v), password: (v) => v.length >= 8 }
const help = { email: 'Enter a full email address, like name@example.com', password: 'Use at least 8 characters' }
$$('.enter form').forEach((f) => {
  const fields = $$('input', f), hints = new Map(fields.map((i) => [i, i.nextElementSibling?.textContent || '']))
  const check = (i, say) => {
    const ok = good[i.name](i.value), em = i.nextElementSibling
    if (ok || say) { i.parentElement.classList.toggle('bad', !ok); if (em) em.textContent = ok ? hints.get(i) : help[i.name] || '' }
    return ok
  }
  f.addEventListener('input', (e) => { check(e.target); swing(0.8 * fields.filter((i) => good[i.name](i.value)).length / fields.length) })
  f.addEventListener('submit', (e) => {
    e.preventDefault()
    const bad = fields.filter((i) => !check(i, true))
    if (bad.length) return bad[0].focus()
    swing(1)
    if (f.dataset.go) setTimeout(() => { location.hash = f.dataset.go }, 900)
    else {
      const to = document.createElement('b'); to.textContent = $('[name=email]', f).value
      const done = document.createElement('div'); done.innerHTML = '<h1 tabindex="-1">Check your email</h1><p class="lead"></p><p class="alt"><a href="#login">Back to log in</a></p>'
      $('.lead', done).append('We sent a link to ', to, '. ' + f.dataset.sent); f.replaceChildren(...done.childNodes); $('h1', f).focus()
    }
  })
})

document.addEventListener('click', (e) => {
  const o = e.target.closest('[data-open]'), t = e.target.closest('[data-to]'), v = e.target.closest('[data-view]')
  if (o) $('#' + o.dataset.open).showModal()
  if (t) { if (t.closest('.enter')) { swing(1); setTimeout(() => { location.hash = t.dataset.to }, 900) } else location.hash = t.dataset.to }
  if (v) { $$('[data-view]').forEach((b) => b.setAttribute('aria-pressed', b === v)); $$('.view').forEach((i, n) => i.classList.toggle('on', n === +v.dataset.view)) }
  if (e.target.matches('dialog')) e.target.close()
  if (e.target.matches('.copy .btn')) { e.target.textContent = 'Copied'; setTimeout(() => { e.target.textContent = 'Copy link' }, 1600) }
})
$('.switch input').addEventListener('change', (e) => { $('.switch b').textContent = e.target.checked ? 'Link is on' : 'Link is off'; $('.copy').classList.toggle('no', !e.target.checked); $('#share .foot a').hash = e.target.checked ? '#client' : '#off' })
const empty = $('#empty')
empty.addEventListener('dragover', (e) => { e.preventDefault(); empty.classList.add('over') })
empty.addEventListener('dragleave', (e) => { if (!e.relatedTarget) empty.classList.remove('over') })
empty.addEventListener('drop', (e) => { e.preventDefault(); empty.classList.remove('over'); location.hash = 'editor' })
addEventListener('hashchange', show); addEventListener('resize', size); show()
