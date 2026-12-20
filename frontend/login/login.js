import { supabase, signInMethods } from '../src/lib/supabase'

const $ = (q, r = document) => r.querySelector(q), $$ = (q, r = document) => [...r.querySelectorAll(q)]
const VIEWS = ['signup', 'login', 'link', 'reset', 'new-password', 'sent'], APP = '/app/'
const here = new URL(location.href), back = (extra = '') => `${location.origin}/login/${extra}`
const recovering = here.searchParams.get('for') === 'password'
let view = 'login'

function show(id) {
  view = id
  VIEWS.forEach((v) => { document.getElementById(v).hidden = v !== id })
  $$('.problem').forEach((p) => p.replaceChildren())
  swing(0); measure()
}
const fromHash = () => { const h = location.hash.slice(1); return ['signup', 'login', 'link', 'reset'].includes(h) ? h : 'login' }

// ── the door: it opens a little with every field that is filled in properly ──
const OPEN = 28, frames = [], canvas = $('.door')
let want = 0, now = 0, busy = false, last = -1
for (let i = 0; i < OPEN; i++) { const im = new Image(); im.onload = () => draw(true); im.src = `/landing/door/${String(i).padStart(3, '0')}.webp`; frames.push(im) }
function draw(force) {
  const i = Math.round(now * (OPEN - 1)), im = frames[i]
  if (!im.naturalWidth || (i === last && !force)) return
  const g = canvas.getContext('2d'), w = canvas.width, h = canvas.height, k = Math.max(w / (im.width * 0.4), h / im.height)
  const x = w / 2 - im.width * 0.777 * k                                      // the doorway sits at 77.7% of the picture
  g.drawImage(im, Math.min(0, Math.max(w - im.width * k, x)), (h - im.height * k) * 0.55, im.width * k, im.height * k); last = i
}
function measure() { const r = Math.min(devicePixelRatio, 2); canvas.width = canvas.clientWidth * r; canvas.height = canvas.clientHeight * r; draw(true) }
function swing(to) { want = to; if (!busy) { busy = true; requestAnimationFrame(move) } }
function move() { now += (want - now) * 0.09; if (Math.abs(want - now) < 0.004) now = want; draw(); if (now === want) busy = false; else requestAnimationFrame(move) }
function enter() { swing(1); setTimeout(() => location.replace(APP), matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 900) }

// ── fields ──
const good = { name: (v) => v.trim().length > 0, email: (v) => /^\S+@\S+\.\S+$/.test(v.trim()), password: (v) => v.length >= 8 }
const help = { name: 'Enter your name', email: 'Enter a full email address, like name@example.com', password: 'Use at least 8 characters' }
const hints = new Map($$('input').map((i) => [i, i.nextElementSibling.textContent]))
function check(i, say) {
  // An existing password may be any length; only new ones have to follow the rule.
  const ok = i.autocomplete === 'current-password' ? i.value.length > 0 : good[i.name](i.value)
  if (ok || say) {
    i.parentElement.classList.toggle('bad', !ok); i.setAttribute('aria-invalid', !ok)
    i.nextElementSibling.textContent = ok ? hints.get(i) : i.autocomplete === 'current-password' ? 'Enter your password' : help[i.name]
  }
  return ok
}

const MESSAGES = {
  invalid_credentials: 'That email and password do not match. Check both, or use a login link instead.',
  user_already_exists: 'There is already an account with this email. Log in instead.',
  over_email_send_rate_limit: 'Too many emails were sent in a short time. Wait an hour and try again.',
  over_request_rate_limit: 'Too many tries. Wait a few minutes and try again.',
  email_address_not_authorized: 'We cannot send email to this address yet. DreamSpace is still in testing.',
  email_address_invalid: 'This email address cannot be used. Try another one.',
  weak_password: 'This password is too easy to guess. Try a longer one.',
  same_password: 'This is already your password. Choose a different one.',
  signup_disabled: 'New accounts are closed at the moment.',
  otp_disabled: 'There is no account with this email yet. Create one first.',
}
function problem(form, error) {
  const p = $('.problem', form)
  if (error.code === 'email_not_confirmed') {
    const b = document.createElement('button'); b.type = 'button'; b.textContent = 'Send the email again'
    b.onclick = async () => {
      const email = $('[name=email]', form).value.trim()
      const { error: e } = await supabase.auth.resend({ type: 'signup', email, options: { emailRedirectTo: back() } })
      if (e) problem(form, e); else sent(email, 'Open it to confirm your account.')
    }
    p.replaceChildren('Confirm your email first: open the link we sent you. ', b)
  } else {
    p.textContent = MESSAGES[error.code] || (error.name === 'AuthRetryableFetchError' ? 'We could not reach DreamSpace. Check your internet connection and try again.' : 'Something went wrong. Please try again.')
    if (!MESSAGES[error.code]) console.error('Login:', error.code || error.name, error.message)
  }
}
function sent(email, what) {
  show('sent'); swing(0.8)
  const b = document.createElement('b'); b.textContent = email
  $('#sent .lead').replaceChildren('We sent a link to ', b, `. ${what} If it does not arrive in a few minutes, look in your spam folder.`)
  $('#sent h1').focus()
}

// ── what each form does ──
const act = {
  async signup({ name, email, password }) {
    const { data, error } = await supabase.auth.signUp({ email, password, options: { data: { name }, emailRedirectTo: back() } })
    if (error) return error
    if (data.session) enter(); else sent(email, 'Open it in this browser to confirm your account. If you already have an account, log in instead.')
  },
  async login({ email, password }) {
    const { error } = await supabase.auth.signInWithPassword({ email, password })
    if (error) return error
    enter()
  },
  async link({ email }) {
    const { error } = await supabase.auth.signInWithOtp({ email, options: { shouldCreateUser: false, emailRedirectTo: back() } })
    if (error) return error
    sent(email, 'Open it in this browser and you are in.')
  },
  async reset({ email }) {
    const { error } = await supabase.auth.resetPasswordForEmail(email, { redirectTo: back('?for=password') })
    if (error) return error
    sent(email, 'Open it in this browser to choose a new password.')
  },
  async 'new-password'({ password }) {
    const { error } = await supabase.auth.updateUser({ password })
    if (error) return error
    enter()
  },
}
for (const [id, run] of Object.entries(act)) {
  const form = document.getElementById(id), fields = $$('input', form), button = $('.btn', form)
  button.disabled = false
  form.addEventListener('input', (e) => { check(e.target); swing((0.8 * fields.filter((i) => check(i)).length) / fields.length) })
  form.addEventListener('submit', async (e) => {
    e.preventDefault()
    const bad = fields.filter((i) => !check(i, true))
    if (bad.length) return bad[0].focus()
    if (button.ariaBusy === 'true') return
    $('.problem', form).replaceChildren(); button.ariaBusy = 'true'
    const error = await run(Object.fromEntries(fields.map((i) => [i.name, i.name === 'password' ? i.value : i.value.trim()]))).catch((x) => x)
    button.ariaBusy = 'false'
    if (error) problem(form, error)
  })
}
// The button is always there; whether Google is switched on is asked quietly, and only matters on a click.
const methods = supabase && signInMethods()
$$('.google').forEach((b) => b.addEventListener('click', async () => {
  if ((await methods)?.google === false) { $('.problem', b.closest('form')).textContent = 'Google login is not switched on yet. Use your email for now.'; return }
  const { error } = await supabase.auth.signInWithOAuth({ provider: 'google', options: { redirectTo: back() } })
  if (error) problem(b.closest('form'), error)
}))

// ── arriving: from a link in an email, already logged in, or neither ──
async function start() {
  show(fromHash())
  if (!supabase) { $('.problem', document.getElementById(view)).textContent = 'Accounts are not set up on this copy of DreamSpace.'; return }
  const failed = here.searchParams.get('error_code') || here.searchParams.get('error') || new URLSearchParams(location.hash.slice(1)).get('error_code')
  const came = failed || here.searchParams.has('code')
  const { data } = await supabase.auth.getSession()                           // also trades a link's code for a session
  if (came) history.replaceState(null, '', '/login/')
  if (data.session && recovering) show('new-password')
  else if (data.session) return enter()
  else if (came) {
    show(recovering ? 'reset' : 'link')
    $('.problem', document.getElementById(view)).textContent = 'That link did not work. It may be old, already used, or opened in a different browser. Send yourself a new one.'
  }
}
addEventListener('hashchange', () => show(fromHash()))
addEventListener('resize', measure)
start()
