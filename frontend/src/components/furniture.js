/* ─── Static furniture planner ──────────────────────────────────────────────
 * Furnishes each recognised room with a standard set of pieces, placed by
 * simple interior-design rules:
 *   - wall-backed pieces (bed, sofa, wardrobe, counter, WC…) sit flat against a
 *     wall of the room and face into it,
 *   - nothing goes in front of a door's swing, and tall pieces keep clear of
 *     windows,
 *   - every piece keeps a walking space in front of it, and pieces never
 *     overlap each other or the walls,
 *   - each piece picks the best wall by its own rule (bed: headboard away from
 *     the door; TV unit: facing the sofa; counters: the longest free run…).
 * Rooms with no recognised type stay empty rather than guessing.
 *
 * Works in "plan metres": x = px * scale, z = py * scale (image pixels scaled
 * to metres, no centring). The scene subtracts (cx, cy) * scale to render.
 *
 * Each item: { id, kind, roomId, x, z, yaw, w, d, h, variant }
 *   w along the piece's width, d its depth; its front faces local +Z, which
 *   points into the room; yaw rotates local +Z onto world (sin yaw, cos yaw).
 */

const WALL_HALF = 0.075        // the 3D walls are 0.15 m thick, centred on the wall line
const WALL_GAP = 0.02          // small gap between a piece and the wall face
const SAMPLE = 0.12            // footprint sampling step, m
const MAX_PUSH = 0.45          // a wall-backed piece may sit at most this far off the room outline

// ── geometry ───────────────────────────────────────────────────────────────
function pointInPoly(x, z, pg) {
  let c = false
  for (let i = 0, j = pg.length - 1; i < pg.length; j = i++) {
    const [xi, zi] = pg[i]
    const [xj, zj] = pg[j]
    if ((zi > z) !== (zj > z) && x < ((xj - xi) * (z - zi)) / (zj - zi) + xi) c = !c
  }
  return c
}

function distToSegment(px, pz, x1, z1, x2, z2) {
  const dx = x2 - x1, dz = z2 - z1
  const L = dx * dx + dz * dz
  const t = L ? Math.max(0, Math.min(1, ((px - x1) * dx + (pz - z1) * dz) / L)) : 0
  return Math.hypot(px - x1 - t * dx, pz - z1 - t * dz)
}

const polyArea = (pg) => Math.abs(pg.reduce((s, [x, z], i) => {
  const [x2, z2] = pg[(i + 1) % pg.length]
  return s + x * z2 - x2 * z
}, 0)) / 2

// Oriented rectangle: centre, width axis u, depth axis n (front), half sizes.
function rect(x, z, yaw, w, d) {
  return { x, z, ux: Math.cos(yaw), uz: -Math.sin(yaw), nx: Math.sin(yaw), nz: Math.cos(yaw), hw: w / 2, hd: d / 2 }
}
// Local offset (along width a, along depth b) to a world point.
const at = (r, a, b) => [r.x + r.ux * a + r.nx * b, r.z + r.uz * a + r.nz * b]

function inRect(r, px, pz, pad = 0) {
  const dx = px - r.x, dz = pz - r.z
  return Math.abs(dx * r.ux + dz * r.uz) <= r.hw + pad && Math.abs(dx * r.nx + dz * r.nz) <= r.hd + pad
}

// Sample points over a rectangle, edges included.
function samples(r) {
  const out = []
  const na = Math.max(1, Math.ceil((2 * r.hw) / SAMPLE))
  const nb = Math.max(1, Math.ceil((2 * r.hd) / SAMPLE))
  for (let i = 0; i <= na; i++) {
    for (let j = 0; j <= nb; j++) out.push(at(r, -r.hw + (2 * r.hw * i) / na, -r.hd + (2 * r.hd * j) / nb))
  }
  return out
}

// ── room recognition ───────────────────────────────────────────────────────
export function roomKind(r) {
  const text = `${r.type || ''} ${r.label || ''}`.toLowerCase().replace(/_/g, ' ')
  if (/\b(wardrobe|closet|store|storage|shaft|duct|void|stair|lift|corridor|passage|lobby|entry|foyer|garage|parking|utility|laundry|wash)\b/.test(text)) return null
  if (/\b(bath|toilet|wc|powder|w\.c)\b/.test(text)) return 'bath'
  if (/\b(kitchen|pantry)\b/.test(text)) return 'kitchen'
  if (/\bbed/.test(text) || /\bmaster\b/.test(text)) return 'bedroom'
  if (/\b(living|drawing|lounge|family|hall)\b/.test(text)) return /\bdining\b/.test(text) ? 'living_dining' : 'living'
  if (/\bdining\b/.test(text)) return 'dining'
  if (/\b(study|office|library)\b/.test(text)) return 'study'
  if (/\b(balcony|terrace|sit ?out|verandah?|deck|patio|outdoor)\b/.test(text)) return 'balcony'
  return null
}

// ── the planner ────────────────────────────────────────────────────────────
export function planFurniture(detection, confirmedLayout, scale) {
  // rooms that follow the designer's wall edits when the layout was confirmed, else detection's
  const rooms = confirmedLayout?.rooms || detection?.rooms || []
  const walls = confirmedLayout?.walls?.length ? confirmedLayout.walls : (detection?.walls || [])
  const openings = confirmedLayout?.openings || detection?.openings || []
  if (!rooms.length || !walls.length || !(scale > 0)) return []

  const W = walls.map((w) => [w.x1 * scale, w.y1 * scale, w.x2 * scale, w.y2 * scale])
  const doors = openings.filter((o) => o.type === 'door').map((o) => {
    const width = Math.min(Math.max((o.width_px || 0) * scale, 0.7), 1.8)
    // Keep-out around the doorway: the leaf sweeps up to its width from the
    // hinge, i.e. roughly 0.6 x width from the opening's centre on either side.
    return { x: o.x * scale, z: o.y * scale, r: width * 0.6 + 0.25 }
  })
  const windows = openings.filter((o) => o.type === 'window')
    .map((o) => ({ x: o.x * scale, z: o.y * scale, r: Math.max((o.width_px || 0) * scale, 0.6) / 2 + 0.15 }))

  const kinds = rooms.map((r) => roomKind(r))
  const hasDining = kinds.some((k) => k === 'dining' || k === 'living_dining')
  const placed = []          // { body, front, item }
  const items = []

  for (let ri = 0; ri < rooms.length; ri++) {
    const r = rooms[ri]
    const kind = kinds[ri]
    if (!kind) continue
    const raw = typeof r.polygon === 'string' ? JSON.parse(r.polygon) : r.polygon
    if (!Array.isArray(raw) || raw.length < 3) continue
    const pg = raw.map(([x, y]) => [x * scale, y * scale])
    const area = polyArea(pg)
    if (area < 1.5) continue
    const xs = pg.map((p) => p[0]), zs = pg.map((p) => p[1])
    const box = [Math.min(...xs) - 0.6, Math.min(...zs) - 0.6, Math.max(...xs) + 0.6, Math.max(...zs) + 0.6]
    const nearW = W.filter(([x1, z1, x2, z2]) => Math.max(x1, x2) >= box[0] && Math.min(x1, x2) <= box[2] && Math.max(z1, z2) >= box[1] && Math.min(z1, z2) <= box[3])
    const edges = sidesOf(nearW, pg)
    // Open-plan parts from detection (living / dining / kitchen anchors).
    const zones = {}
    for (const z of r.zones || []) if (!zones[z.type]) zones[z.type] = { x: z.x * scale, z: z.y * scale }
    const room = { id: r.id, pg, area, edges, items: [], zones }
    const ctx = { W: nearW, doors, windows, placed, items, room }

    const sqm = area
    if (kind === 'bedroom') furnishBedroom(ctx, sqm)
    else if (kind === 'living' || kind === 'living_dining') {
      // An open-plan kitchen gets its counters first, at its own end.
      if (zones.kitchen) furnishKitchen(ctx)
      furnishLiving(ctx, sqm)
      if (kind === 'living_dining' || zones.dining || (zones.kitchen && sqm >= 18) || (!hasDining && sqm >= 26)) placeDining(ctx, sqm)
    } else if (kind === 'dining') placeDining(ctx, sqm)
    else if (kind === 'kitchen') {
      furnishKitchen(ctx, sqm)
      if (!hasDining && sqm >= 15) placeDining(ctx, sqm, true)
    } else if (kind === 'bath') furnishBath(ctx, sqm)
    else if (kind === 'study') furnishStudy(ctx)
    else if (kind === 'balcony') furnishBalcony(ctx)
  }
  return items
}

// Wall faces that look into the room: each wall line near the room, on each
// side where the room lies. Pieces back onto these, so they sit square to
// the real walls rather than to the room outline's pixel staircase.
function sidesOf(walls, pg) {
  const out = []
  for (const [ax, az, bx, bz] of walls) {
    const L = Math.hypot(bx - ax, bz - az)
    if (L < 0.5) continue
    const ux = (bx - ax) / L, uz = (bz - az) / L
    for (const sgn of [1, -1]) {
      const nx = -uz * sgn, nz = ux * sgn
      // Some stretch of this face must border the room.
      let touches = false
      for (let t = 0.1; t < L - 0.1 && !touches; t += 0.25) {
        touches = pointInPoly(ax + ux * t + nx * 0.35, az + uz * t + nz * 0.35, pg)
      }
      if (!touches) continue
      // Start the face at the wall surface, not its centre line.
      const off = WALL_HALF + WALL_GAP
      out.push({ ax: ax + nx * off, az: az + nz * off, bx: bx + nx * off, bz: bz + nz * off, L, ux, uz, nx, nz })
    }
  }
  return out
}

// Is a body (and its front walking zone) free?
function fits(ctx, body, front, { tall = false, decor = false } = {}) {
  const { room, W, doors, windows, placed } = ctx
  const pts = samples(body)
  for (const [x, z] of pts) {
    if (!pointInPoly(x, z, room.pg) && !nearOutline(x, z, room.pg, 0.12)) return false
    for (const [x1, z1, x2, z2] of W) if (distToSegment(x, z, x1, z1, x2, z2) < WALL_HALF + WALL_GAP - 1e-6) return false
    if (decor) continue
    for (const d of doors) if (Math.hypot(x - d.x, z - d.z) < d.r) return false
    if (tall) for (const w of windows) if (Math.hypot(x - w.x, z - w.z) < w.r) return false
    for (const p of placed) if (inRect(p.body, x, z, 0.01) || (p.front && inRect(p.front, x, z))) return false
  }
  if (decor) return true
  // Existing bodies must not intrude on this piece, nor on its walking zone.
  for (const p of placed) {
    for (const [x, z] of samples(p.body)) if (inRect(body, x, z, 0.01)) return false
  }
  if (front) {
    for (const [x, z] of samples(front)) {
      if (!pointInPoly(x, z, room.pg)) return false
      for (const [x1, z1, x2, z2] of W) if (distToSegment(x, z, x1, z1, x2, z2) < WALL_HALF) return false
      for (const p of placed) if (inRect(p.body, x, z)) return false
    }
  }
  return true
}

function nearOutline(x, z, pg, tol) {
  for (let i = 0; i < pg.length; i++) {
    const [ax, az] = pg[i]
    const [bx, bz] = pg[(i + 1) % pg.length]
    if (distToSegment(x, z, ax, az, bx, bz) < tol) return true
  }
  return false
}

const frontOf = (b, depth) => depth > 0
  ? rect(...at(b, 0, b.hd + depth / 2), Math.atan2(b.nx, b.nz), Math.max(2 * b.hw - 0.1, 0.4), depth)
  : null

function commit(ctx, kind, body, opts = {}) {
  const item = {
    id: `${ctx.room.id}:${kind}:${ctx.room.items.length}`,
    kind, roomId: ctx.room.id,
    x: body.x, z: body.z, yaw: Math.atan2(body.nx, body.nz),
    w: 2 * body.hw, d: 2 * body.hd, h: opts.h || 0.8, variant: opts.variant,
  }
  if (!opts.decor) ctx.placed.push({ body, front: opts.front || null, item })
  ctx.items.push(item)
  ctx.room.items.push(item)
  return { item, body }
}

/**
 * Place a piece of width w and depth d with its back flat against a wall face.
 * score(body, side, s) ranks the candidates; the best that fits wins.
 * With `candidates: true`, returns every fitting spot (best first) instead.
 */
function placeAgainstWall(ctx, kind, w, d, { front = 0.6, tall = false, h, variant, score, step = 0.2, decor = false, candidates = false, accept = null } = {}) {
  const found = []
  for (const e of ctx.room.edges) {
    if (e.L < w + 0.05) continue
    const yaw = Math.atan2(e.nx, e.nz)
    const span = e.L - w
    const n = Math.max(1, Math.round(span / step))
    for (let k = 0; k <= n; k++) {
      const s = w / 2 + (span * k) / n
      const body = rect(e.ax + e.ux * s + e.nx * (d / 2 + 0.005), e.az + e.uz * s + e.nz * (d / 2 + 0.005), yaw, w, d)
      if (accept && !accept(body)) continue
      const fr = frontOf(body, front)
      if (!fits(ctx, body, fr, { tall, decor })) continue
      const sc = (score ? score(body, e, s) : 0) - Math.abs(s - e.L / 2) * 0.02
      found.push({ sc, body, fr })
    }
  }
  found.sort((a, b) => b.sc - a.sc)
  if (candidates) return found
  if (!found.length) return null
  return commit(ctx, kind, found[0].body, { front: found[0].fr, h, variant, decor })
}

// In an open-plan room, is this spot in the given part (nearest its anchor)?
function inZone(ctx, type, b) {
  const zs = ctx.room.zones || {}
  if (!zs[type]) return true
  const d = (t) => (zs[t] ? Math.hypot(b.x - zs[t].x, b.z - zs[t].z) : Infinity)
  return Object.keys(zs).every((t) => t === type || d(type) <= d(t))
}

// Pull towards (or, with a negative weight, away from) an open-plan zone.
function zonePull(ctx, type, b, weight) {
  const a = ctx.room.zones?.[type]
  return a ? -Math.min(Math.hypot(b.x - a.x, b.z - a.z), 6) * weight : 0
}

// Free-standing piece at the room's most open spot (near `anchor` if given).
function placeFree(ctx, kind, w, d, { h, variant, clearance = 0.3, anchor = null } = {}) {
  const { room } = ctx
  const xs = room.pg.map((p) => p[0]), zs = room.pg.map((p) => p[1])
  const longest = room.edges.reduce((a, e) => (!a || e.L > a.L ? e : a), null)   // align with the main walls
  const base = longest ? Math.atan2(longest.ux, longest.uz) : 0
  const rects = room.items.map((it) => rect(it.x, it.z, it.yaw, it.w, it.d))
  const others = rects.flatMap((r) => samples(r))
  // Cheap score first (distance from the centre to walls and pieces), then
  // the full fit test only on the most promising spots.
  const spots = []
  for (let x = Math.min(...xs); x <= Math.max(...xs); x += 0.1) {
    for (let z = Math.min(...zs); z <= Math.max(...zs); z += 0.1) {
      if (!pointInPoly(x, z, room.pg)) continue
      let gap = Infinity
      for (const [x1, z1, x2, z2] of ctx.W) gap = Math.min(gap, distToSegment(x, z, x1, z1, x2, z2))
      for (const [ox, oz] of others) gap = Math.min(gap, Math.hypot(x - ox, z - oz))
      spots.push({ x, z, gap: gap - (anchor ? Math.hypot(x - anchor.x, z - anchor.z) * 0.5 : 0) })
    }
  }
  spots.sort((a, b) => b.gap - a.gap)
  for (const { x, z } of spots) {
    for (const yaw of [base + Math.PI / 2, base]) {
      const body = rect(x, z, yaw, w, d)
      const pad = rect(x, z, yaw, w + 2 * clearance, d + 2 * clearance)
      if (!fits(ctx, body, null) || !fits(ctx, pad, null, { decor: true })) continue
      if (rects.some((r) => samples(pad).some(([px, pz]) => inRect(r, px, pz)))) continue
      return commit(ctx, kind, body, { h, variant })
    }
  }
  return null
}

const doorDist = (ctx, x, z) => ctx.doors.reduce((m, d) => Math.min(m, Math.hypot(x - d.x, z - d.z)), 10)
const nearCorner = (e, s, w) => Math.min(s - w / 2, e.L - s - w / 2)

// ── rooms ──────────────────────────────────────────────────────────────────
function furnishBedroom(ctx, sqm) {
  // Bed with nightstands, biggest that fits: queen, double, then single.
  const beds = sqm >= 12 ? [[1.6, 2.0, 2], [1.4, 1.95, 2], [1.4, 1.95, 1], [0.95, 1.95, 1]]
    : sqm >= 8 ? [[1.4, 1.95, 2], [1.4, 1.95, 1], [0.95, 1.95, 1]] : [[0.95, 1.95, 1], [0.95, 1.95, 0]]
  // Headboard on the wall that puts the bed furthest from the door.
  const bedScore = (b) => doorDist(ctx, b.x, b.z) * 1.5 - (windowBehind(ctx, b) ? 2.5 : 0)
  let bed = null
  for (const [bw, bd, stands] of beds) {
    const w = bw + stands * 0.5
    bed = placeAgainstWall(ctx, 'bed', w, bd, { front: 0.55, h: 1.0, variant: { bedWidth: bw, stands }, score: bedScore })
    if (bed) break
  }
  // Wardrobe: tucked towards a corner, away from the bed's foot.
  for (const ww of [1.8, 1.5, 1.2, 0.9]) {
    if (placeAgainstWall(ctx, 'wardrobe', ww, 0.6, { front: 0.75, tall: true, h: 2.1, score: (b, e, s) => -nearCorner(e, s, ww) * 0.6 })) break
  }
  // Desk in roomy bedrooms.
  if (sqm >= 13) placeAgainstWall(ctx, 'desk', 1.0, 0.55, { front: 0.7, h: 0.75, score: (b) => windowBonus(ctx, b) })
  if (bed && sqm >= 10) placeAgainstWall(ctx, 'plant', 0.4, 0.4, { front: 0, h: 1.1, decor: false, score: (b, e, s) => -nearCorner(e, s, 0.4) })
}

// A window in the wall right behind a piece (e.g. over a headboard).
const windowBehind = (ctx, b) => ctx.windows.some((w) => {
  const dx = w.x - b.x, dz = w.z - b.z
  const along = Math.abs(dx * b.ux + dz * b.uz), back = -(dx * b.nx + dz * b.nz)
  return along < b.hw + 0.1 && back > b.hd - 0.1 && back < b.hd + 0.4
})

const windowBonus = (ctx, b) => ctx.windows.some((w) => Math.hypot(w.x - b.x, w.z - b.z) < 1.2) ? 1 : 0

function furnishLiving(ctx, sqm) {
  // Sofa and TV unit are chosen together: the sofa on a wall away from the
  // door, the TV straight across from it, ideally 2-4 m apart.
  const tvScore = (sb) => (b) => {
    const facing = -(b.nx * sb.nx + b.nz * sb.nz)            // 1 = straight across
    const lateral = Math.abs((b.x - sb.x) * sb.ux + (b.z - sb.z) * sb.uz)
    const dist = Math.hypot(b.x - sb.x, b.z - sb.z)
    if (facing < 0.95 || lateral > 1.2 || dist < 1.8 || dist > 5.5) return -100
    return 4 - Math.abs(dist - 3) * 0.6 - lateral * 1.5
  }
  let best = null
  for (const [sw, sd] of [[2.2, 0.9], [1.9, 0.88], [1.5, 0.85]]) {
    const cands = placeAgainstWall(ctx, 'sofa', sw, sd, {
      front: 1.4, candidates: true, accept: (b) => inZone(ctx, 'living_room', b),
      score: (b) => Math.min(doorDist(ctx, b.x, b.z), 3) + zonePull(ctx, 'living_room', b, 0.4) - zonePull(ctx, 'kitchen', b, 0.6),
    })
    for (const c of cands.slice(0, 12)) {
      ctx.placed.push({ body: c.body, front: c.fr })
      const tv = placeAgainstWall(ctx, 'tv', 1.6, 0.45, { front: 0.6, candidates: true, score: tvScore(c.body) })[0]
      ctx.placed.pop()
      const total = c.sc + (tv && tv.sc > -50 ? tv.sc + 5 : 0) + sw
      if (!best || total > best.total) best = { total, c, tv: tv && tv.sc > -50 ? tv : null, sw }
    }
    if (best?.tv) break
  }
  if (!best) return
  const sofa = commit(ctx, 'sofa', best.c.body, { front: best.c.fr, h: 0.85 })
  const sb = sofa.body
  // No wall straight across the sofa: leave the TV out rather than put it anywhere.
  if (best.tv) commit(ctx, 'tv', best.tv.body, { front: best.tv.fr, h: 0.5 })
  // Rug and coffee table in front of the sofa (inside its walking zone).
  const ct = rect(...at(sb, 0, sb.hd + 0.45 + 0.3), Math.atan2(sb.nx, sb.nz), 1.0, 0.55)
  const rug = rect(...at(sb, 0, sb.hd + 0.75), Math.atan2(sb.nx, sb.nz), Math.min(2 * sb.hw + 0.4, 2.4), 1.7)
  const rugIn = samples(rug).filter(([x, z]) => pointInPoly(x, z, ctx.room.pg)).length / samples(rug).length
  if (rugIn > 0.97) commit(ctx, 'rug', rug, { h: 0.01, decor: true })
  if (samples(ct).every(([x, z]) => pointInPoly(x, z, ctx.room.pg))) commit(ctx, 'coffee_table', ct, { h: 0.42, decor: true })
  // An armchair beside the sofa, angled into the seating area, in larger rooms.
  if (sqm >= 16) {
    placeAgainstWall(ctx, 'armchair', 0.85, 0.85, {
      front: 0.6, h: 0.8,
      score: (b) => {
        const perpendicular = 1 - Math.abs(b.nx * sb.nx + b.nz * sb.nz)
        return perpendicular * 2 - Math.hypot(b.x - sb.x, b.z - sb.z) * 0.8
      },
    })
  }
  placeAgainstWall(ctx, 'plant', 0.45, 0.45, { front: 0, h: 1.3, score: (b, e, s) => -nearCorner(e, s, 0.45) * 2 })
}

function placeDining(ctx, sqm, small = false) {
  const sets = small || sqm < 12 ? [[1.2, 0.8, 4]] : [[1.6, 0.9, 6], [1.2, 0.8, 4]]
  for (const [tw, td, seats] of sets) {
    // Footprint includes chairs pulled up: 0.5 m on long sides, 0.5 on ends for 6.
    const w = tw + (seats === 6 ? 1.0 : 0), d = td + 1.0
    // Chairs need ~0.3 m to pull out; tighter in a kitchen corner.
    const anchor = ctx.room.zones?.dining || null
    if (placeFree(ctx, 'dining', w, d, { h: 0.95, variant: { tableW: tw, tableD: td, seats }, clearance: small ? 0.25 : 0.35, anchor })) return
  }
}

function furnishKitchen(ctx) {
  // Longest counter run that fits, then a second run, then the fridge.
  let first = null
  for (let cw = 3.0; cw >= 1.2 - 1e-9; cw -= 0.3) {
    first = placeAgainstWall(ctx, 'counter', cw, 0.6, { front: 0.9, h: 0.9, variant: { sink: true, hob: true }, score: (b, e, s) => -nearCorner(e, s, cw) * 0.5 + zonePull(ctx, 'kitchen', b, 1.5), accept: (b) => inZone(ctx, 'kitchen', b) })
    if (first) break
  }
  if (first) {
    const fb = first.body
    for (let cw = 2.4; cw >= 1.0 - 1e-9; cw -= 0.3) {
      const ok = placeAgainstWall(ctx, 'counter', cw, 0.6, {
        front: 0.9, h: 0.9, variant: { sink: false, hob: false },
        score: (b) => (1 - Math.abs(b.nx * fb.nx + b.nz * fb.nz)) * 2 - Math.hypot(b.x - fb.x, b.z - fb.z) * 0.3 + zonePull(ctx, 'kitchen', b, 1.0),
        accept: (b) => inZone(ctx, 'kitchen', b),
      })
      if (ok) break
    }
  }
  placeAgainstWall(ctx, 'fridge', 0.7, 0.7, { front: 0.8, tall: true, h: 1.8, score: (b, e, s) => -nearCorner(e, s, 0.7) + zonePull(ctx, 'kitchen', b, 1.0), accept: (b) => inZone(ctx, 'kitchen', b) })
}

function furnishBath(ctx, sqm) {
  placeAgainstWall(ctx, 'wc', 0.42, 0.68, { front: 0.45, h: 0.8, score: (b) => doorDist(ctx, b.x, b.z) })
  placeAgainstWall(ctx, 'basin', 0.55, 0.45, { front: 0.5, h: 0.85 })
  if (sqm >= 4) placeAgainstWall(ctx, 'shower', 0.9, 0.9, { front: 0, h: 0.06, score: (b, e, s) => -nearCorner(e, s, 0.9) + doorDist(ctx, b.x, b.z) })
}

function furnishStudy(ctx) {
  placeAgainstWall(ctx, 'desk', 1.2, 0.6, { front: 0.8, h: 0.75, score: (b) => windowBonus(ctx, b) })
  placeAgainstWall(ctx, 'bookshelf', 0.9, 0.35, { front: 0.6, tall: true, h: 1.9 })
}

function furnishBalcony(ctx) {
  placeFree(ctx, 'bistro', 1.3, 0.7, { h: 0.75, clearance: 0.15 })
  placeAgainstWall(ctx, 'plant', 0.4, 0.4, { front: 0, h: 1.0, score: (b, e, s) => -nearCorner(e, s, 0.4) })
}

/** Each room's main piece, for the guided tour's final view: [{x, y, weight}] in pixels. */
const HERO = { bed: 1, sofa: 1, dining: 0.9, counter: 0.8, tv: 0.6, wc: 0.5, desk: 0.6 }
export function furnitureFocusPx(items, scale) {
  return items.filter((it) => HERO[it.kind]).map((it) => ({ x: it.x / scale, y: it.z / scale, weight: HERO[it.kind] }))
}

/** Footprints for the tour to walk around: past low pieces a person squeezes by, tall ones get more room. */
export function tourObstaclesPx(items, scale) {
  const tall = (it) => it.h >= 1.3
  return [...furnitureObstaclesPx(items.filter(tall), scale, 0.15), ...furnitureObstaclesPx(items.filter((it) => !tall(it)), scale, 0.03)]
}

/**
 * Footprints as polygons in image pixels, grown by `padM` metres — for the
 * guided tour's walkable grid. Decor (rugs) is left out: you walk over it.
 */
export function furnitureObstaclesPx(items, scale, padM = 0) {
  return items.filter((it) => it.kind !== 'rug').map((it) => {
    const r = rect(it.x, it.z, it.yaw, it.w + 2 * padM, it.d + 2 * padM)
    return [at(r, -r.hw, -r.hd), at(r, r.hw, -r.hd), at(r, r.hw, r.hd), at(r, -r.hw, r.hd)]
      .map(([x, z]) => [x / scale, z / scale])
  })
}
