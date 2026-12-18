/**
 * Rooms that follow the designer's wall edits.
 *
 * Detection finds rooms once; after the designer adds, moves or deletes walls those
 * rooms go stale (a floor under a deleted wall, no floor in a newly closed room).
 *
 * Detection is better at rooms than anything we can do here (it also reads the
 * drawing's own linework), so an UNEDITED plan keeps exactly the detected rooms, and
 * after an edit only the rooms the edit touches are recalculated:
 *
 *   1. Draw the walls at their real thickness into a coarse grid, plus doors and
 *      windows and "seal" lines across open doorways (ported from the CAD room
 *      finder, cad/rooms.py), and close hairline gaps.
 *   2. Do this twice: for the detected walls and for the edited walls. Cells that
 *      differ are the edit's footprint.
 *   3. A detected room the footprint touches is replaced by the recalculated room(s)
 *      at that place; all other detected rooms are kept as they are.
 *   4. A recalculated room inherits the identity (id, type, label) of the detected
 *      room whose centre it holds, so finishes chosen for that room stay on it. Where
 *      a deleted wall merges rooms the larger one's identity wins; where a new wall
 *      splits a room the part holding the old centre keeps it, the other is new.
 *
 * Pure functions, no DOM: usable from the editor, the 3D view and node tests.
 */

const MAX_GRID = 700                // grid cells along the longer side (speed vs detail)
const MIN_ROOM_M2 = 1.0             // smaller enclosed areas are not rooms (shafts, slivers)
const DEFAULT_WALL_M = 0.15         // assumed wall thickness when a wall has none
const CLOSE_M = 0.20                // hairline gaps closed (cad/rooms.py CLOSE_M)
const SEAL_COLLINEAR_M = [0.2, 2.0] // doorway between two wall ends on one line (cad/rooms.py)
const SEAL_RAY_M = [0.2, 1.6]       // door at a wall end, closing onto a facing wall
const CORNER_GAP_M = 0.5            // two perpendicular wall ends this close: a corner left open
const SAME_REGION_IOU = 0.97        // a room whose area changed less than this is left as detected
const TOUCH_SHARE = 0.03            // ... and so is one where the edit changes under 3% of its floor
const SPLIT_SHARE = 0.15            // a part holding this share of a touched room's floor is kept as a room
const SIN3 = Math.sin(3 * Math.PI / 180), SIN20 = Math.sin(20 * Math.PI / 180)

const FT = 0.3048

function median(v) {
  if (!v.length) return null
  const s = [...v].sort((a, b) => a - b)
  return s[Math.floor(s.length / 2)]
}

/* Fill every cell within `r` of segment (x1,y1)-(x2,y2): a wall with round ends. */
function stampSegment(grid, W, H, x1, y1, x2, y2, r) {
  const minX = Math.max(0, Math.floor(Math.min(x1, x2) - r))
  const maxX = Math.min(W - 1, Math.ceil(Math.max(x1, x2) + r))
  const minY = Math.max(0, Math.floor(Math.min(y1, y2) - r))
  const maxY = Math.min(H - 1, Math.ceil(Math.max(y1, y2) + r))
  const dx = x2 - x1, dy = y2 - y1
  const L2 = dx * dx + dy * dy || 1e-9
  const r2 = r * r
  for (let y = minY; y <= maxY; y++) {
    const py = y + 0.5
    for (let x = minX; x <= maxX; x++) {
      const px = x + 0.5
      let t = ((px - x1) * dx + (py - y1) * dy) / L2
      t = t < 0 ? 0 : t > 1 ? 1 : t
      const ex = x1 + dx * t - px, ey = y1 + dy * t - py
      if (ex * ex + ey * ey <= r2) grid[y * W + x] = 1
    }
  }
}

/* Square dilation (grow=1) or erosion (grow=0) by radius k, separable, O(cells). */
function morph(src, W, H, k, grow) {
  if (k < 1) return src
  const tmp = new Uint8Array(W * H), out = new Uint8Array(W * H)
  const want = grow ? 1 : 0                 // dilate: any set; erode: any clear
  for (let y = 0; y < H; y++) {
    let cnt = 0
    const row = y * W
    const hit = x => (src[row + x] === want ? 1 : 0)
    for (let x = 0; x <= Math.min(k, W - 1); x++) cnt += hit(x)
    for (let x = 0; x < W; x++) {
      tmp[row + x] = grow ? (cnt > 0 ? 1 : 0) : (cnt > 0 ? 0 : 1)
      if (x + k + 1 < W) cnt += hit(x + k + 1)
      if (x - k >= 0) cnt -= hit(x - k)
    }
  }
  for (let x = 0; x < W; x++) {
    let cnt = 0
    const hit = y => (tmp[y * W + x] === want ? 1 : 0)
    for (let y = 0; y <= Math.min(k, H - 1); y++) cnt += hit(y)
    for (let y = 0; y < H; y++) {
      out[y * W + x] = grow ? (cnt > 0 ? 1 : 0) : (cnt > 0 ? 0 : 1)
      if (y + k + 1 < H) cnt += hit(y + k + 1)
      if (y - k >= 0) cnt -= hit(y - k)
    }
  }
  return out
}

/* Virtual lines across doorways (cad/rooms.py seal_gaps), in image px. ppm: px per metre. */
function sealGaps(walls, thick, ppm) {
  const seals = []
  const info = walls.map(w => {
    const dx = w.x2 - w.x1, dy = w.y2 - w.y1, L = Math.hypot(dx, dy) || 1e-9
    return [L, dx / L, dy / L]
  })
  for (let i = 0; i < walls.length; i++) {
    const w = walls[i], [, ux, uy] = info[i]
    for (const [px, py, dx, dy] of [[w.x1, w.y1, -ux, -uy], [w.x2, w.y2, ux, uy]]) {
      let best = null
      for (let j = 0; j < walls.length; j++) {
        if (j === i) continue
        const v = walls[j], [Lv, vx, vy] = info[j]
        const cross = dx * vy - dy * vx
        if (Math.abs(cross) < SIN3) {
          const off = Math.abs((v.x1 - px) * -dy + (v.y1 - py) * dx)
          if (off > (thick[i] + thick[j]) / 2 + 0.05 * ppm) continue
          const t1 = (v.x1 - px) * dx + (v.y1 - py) * dy, t2 = (v.x2 - px) * dx + (v.y2 - py) * dy
          const near = Math.min(t1, t2)
          if (near >= SEAL_COLLINEAR_M[0] * ppm && near <= SEAL_COLLINEAR_M[1] * ppm && (!best || near < best[0])) {
            best = [near, t1 <= t2 ? [v.x1, v.y1] : [v.x2, v.y2]]
          }
          continue
        }
        if (Math.abs(cross) < SIN20) continue
        const s = ((v.x1 - px) * vy - (v.y1 - py) * vx) / cross
        const u = ((v.x1 - px) * dy - (v.y1 - py) * dx) / cross
        if (s >= SEAL_RAY_M[0] * ppm && s <= SEAL_RAY_M[1] * ppm && u >= -thick[j] / 2 && u <= Lv + thick[j] / 2
            && (!best || s < best[0])) {
          best = [s, [px + dx * s, py + dy * s]]
        }
      }
      if (!best) {                                       // a corner whose two walls stop short
        for (let j = 0; j < walls.length; j++) {
          if (j === i) continue
          const v = walls[j], [, vx, vy] = info[j]
          if (Math.abs(ux * vy - uy * vx) < SIN20) continue
          for (const [qx, qy] of [[v.x1, v.y1], [v.x2, v.y2]]) {
            const d = Math.hypot(qx - px, qy - py)
            if (d > 0.05 * ppm && d <= CORNER_GAP_M * ppm && (!best || d < best[0])) best = [d, [qx, qy]]
          }
        }
      }
      if (best) seals.push([px, py, best[1][0], best[1][1]])
    }
  }
  return seals
}

/* The plan's walls, doors and windows as an occupancy grid. */
function buildGrid(walls, openings, P) {
  const { W, H, s, ppm, thickOf } = P
  const grid = new Uint8Array(W * H)
  const thick = walls.map(w => thickOf(w.id))
  const byId = new Map()
  walls.forEach((w, i) => {
    byId.set(w.id, w)
    stampSegment(grid, W, H, w.x1 * s, w.y1 * s, w.x2 * s, w.y2 * s, Math.max(0.75, thick[i] * s / 2))
  })
  for (const [x1, y1, x2, y2] of sealGaps(walls, thick, ppm)) stampSegment(grid, W, H, x1 * s, y1 * s, x2 * s, y2 * s, 0.75)
  // doors and windows close their wall: draw them along it at their width
  const typical = P.typical
  for (const o of openings) {
    let wall = byId.get(o.wallId ?? o.wall_id)
    if (!wall) {                                         // unattached: use the closest wall
      // a door sitting in the gap between two wall pieces is half its width from either end
      let bestD = Math.max(3 * typical, (o.width_px || 0) / 2 + typical)
      for (const w of walls) {
        const dx = w.x2 - w.x1, dy = w.y2 - w.y1, L = Math.hypot(dx, dy) || 1
        const t = Math.max(0, Math.min(L, ((o.x - w.x1) * dx + (o.y - w.y1) * dy) / L))
        const d = Math.hypot(w.x1 + dx / L * t - o.x, w.y1 + dy / L * t - o.y)
        if (d < bestD) { bestD = d; wall = w }
      }
    }
    if (!wall) continue
    const dx = wall.x2 - wall.x1, dy = wall.y2 - wall.y1, L = Math.hypot(dx, dy) || 1
    const half = (o.width_px || 0) / 2, ux = dx / L, uy = dy / L
    stampSegment(grid, W, H, (o.x - ux * half) * s, (o.y - uy * half) * s,
      (o.x + ux * half) * s, (o.y + uy * half) * s, Math.max(0.75, thickOf(wall.id) * s / 2))
  }
  const k = Math.round(CLOSE_M * ppm * s / 2)           // morphological close, like cv2.MORPH_CLOSE
  return k >= 1 ? morph(morph(grid, W, H, k, 1), W, H, k, 0) : grid
}

/* 4-connected regions of empty cells. */
function labelGrid(grid, W, H) {
  const labels = new Int32Array(W * H)
  const R = [null]                                       // R[k] = {area, edge, first, sx, sy, box}
  const stack = new Int32Array(W * H)
  for (let i = 0; i < W * H; i++) {
    if (grid[i] || labels[i]) continue
    const k = R.length
    let top = 0, area = 0, edge = false, sx = 0, sy = 0, x0 = W, y0 = H, x1 = -1, y1 = -1
    stack[top++] = i; labels[i] = k
    while (top) {
      const c = stack[--top]
      const x = c % W, y = (c - x) / W
      area++; sx += x; sy += y
      if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y
      if (x === 0 || y === 0 || x === W - 1 || y === H - 1) edge = true
      if (x > 0 && !grid[c - 1] && !labels[c - 1]) { labels[c - 1] = k; stack[top++] = c - 1 }
      if (x < W - 1 && !grid[c + 1] && !labels[c + 1]) { labels[c + 1] = k; stack[top++] = c + 1 }
      if (y > 0 && !grid[c - W] && !labels[c - W]) { labels[c - W] = k; stack[top++] = c - W }
      if (y < H - 1 && !grid[c + W] && !labels[c + W]) { labels[c + W] = k; stack[top++] = c + W }
    }
    R.push({ area, edge, first: i, sx, sy, box: [x0, y0, x1, y1] })
  }
  return { labels, R }
}

/* Outer outline of one labelled area (Moore-neighbour tracing), as cells. */
function traceOutline(labels, W, H, lab, startIdx) {
  const inside = (x, y) => x >= 0 && y >= 0 && x < W && y < H && labels[y * W + x] === lab
  const NX = [-1, -1, 0, 1, 1, 1, 0, -1]               // 8 neighbours clockwise, from west
  const NY = [0, -1, -1, -1, 0, 1, 1, 1]
  const sx = startIdx % W, sy = (startIdx - sx) / W     // top-most, then left-most cell
  const pts = [[sx, sy]]
  let cx = sx, cy = sy, back = 0
  for (let guard = 0; guard < 4 * W * H; guard++) {
    let found = false
    for (let k = 1; k <= 8; k++) {
      const d = (back + k) % 8
      const nx = cx + NX[d], ny = cy + NY[d]
      if (inside(nx, ny)) {
        back = (d + 4) % 8                               // from the new cell, back where we came from
        cx = nx; cy = ny
        found = true
        break
      }
    }
    if (!found || (cx === sx && cy === sy)) break
    pts.push([cx, cy])
  }
  return pts
}

/* Douglas-Peucker on a closed ring. */
function simplify(ring, tol) {
  if (ring.length <= 4) return ring
  let b = 0, best = -1
  for (let i = 0; i < ring.length; i++) {
    const d = (ring[i][0] - ring[0][0]) ** 2 + (ring[i][1] - ring[0][1]) ** 2
    if (d > best) { best = d; b = i }
  }
  const dp = (pts) => {
    if (pts.length < 3) return pts
    const [x1, y1] = pts[0], [x2, y2] = pts[pts.length - 1]
    const dx = x2 - x1, dy = y2 - y1, L = Math.hypot(dx, dy) || 1e-9
    let far = -1, idx = 0
    for (let i = 1; i < pts.length - 1; i++) {
      const d = Math.abs((pts[i][0] - x1) * dy - (pts[i][1] - y1) * dx) / L
      if (d > far) { far = d; idx = i }
    }
    if (far <= tol) return [pts[0], pts[pts.length - 1]]
    const left = dp(pts.slice(0, idx + 1)), right = dp(pts.slice(idx))
    return [...left.slice(0, -1), ...right]
  }
  const h1 = dp(ring.slice(0, b + 1))
  const h2 = dp([...ring.slice(b), ring[0]])
  return [...h1.slice(0, -1), ...h2.slice(0, -1)]
}

function polygonArea(poly) {
  let a = 0
  for (let i = 0; i < poly.length; i++) {
    const [x1, y1] = poly[i], [x2, y2] = poly[(i + 1) % poly.length]
    a += x1 * y2 - x2 * y1
  }
  return Math.abs(a) / 2
}

function pointInPolygon(x, y, poly) {
  let inside = false
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, yi] = poly[i], [xj, yj] = poly[j]
    if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi || 1e-12) + xi) inside = !inside
  }
  return inside
}

const roomArea = r => r.area ?? (r.bbox ? r.bbox.w * r.bbox.h : 0)
const roomCentre = r => r.centroid ?? (r.bbox ? { x: r.bbox.x + r.bbox.w / 2, y: r.bbox.y + r.bbox.h / 2 } : null)

/* Grid size, scale and wall thickness shared by both passes. */
function setup({ walls, imageSize, detectedWalls = [], ftPerPx = null }) {
  const IW = imageSize?.width, IH = imageSize?.height
  if (!IW || !IH) return null
  const s = Math.min(1, MAX_GRID / Math.max(IW, IH))
  const thickById = new Map(detectedWalls.filter(w => w.thickness > 0).map(w => [w.id, w.thickness]))
  const known = median([...thickById.values()])
  const ppm = ftPerPx ? 1 / (ftPerPx * FT) : (known ? known / DEFAULT_WALL_M : Math.max(IW, IH) / 25)
  const typical = known ?? DEFAULT_WALL_M * ppm
  return {
    W: Math.max(1, Math.round(IW * s)), H: Math.max(1, Math.round(IH * s)), s, ppm, typical, ftPerPx,
    thickOf: id => thickById.get(id) ?? typical,
    minCells: MIN_ROOM_M2 * ppm * ppm * s * s,
  }
}

/* One labelled region -> room in the detection schema (identity filled in later). */
function regionToRoom(L, k, P) {
  const { W, H, s, ftPerPx } = P
  const r = L.R[k]
  const ring = traceOutline(L.labels, W, H, k, r.first)
  const polygon = simplify(ring, 1.0).map(([x, y]) => [Math.round((x + 0.5) / s), Math.round((y + 0.5) / s)])
  if (polygon.length < 3) return null
  const [x0, y0, x1, y1] = r.box
  const bbox = { x: Math.round(x0 / s), y: Math.round(y0 / s), w: Math.round((x1 - x0 + 1) / s), h: Math.round((y1 - y0 + 1) / s) }
  const areaPx = r.area / (s * s)
  const room = {
    type: 'room', area: Math.round(areaPx * 10) / 10, bbox, polygon, recalculated: true,
    centroid: { x: Math.round(r.sx / r.area / s), y: Math.round(r.sy / r.area / s) },
  }
  if (ftPerPx) {
    room.area_sqft = Math.round(areaPx * ftPerPx * ftPerPx * 10) / 10
    room.computed_dim_ft = [Math.round(bbox.w * ftPerPx * 10) / 10, Math.round(bbox.h * ftPerPx * 10) / 10]
  }
  return room
}

function inherit(room, owners, freshId) {
  owners.sort((a, b) => roomArea(b) - roomArea(a))
  const owner = owners[0]
  room.id = owner ? owner.id : freshId()
  if (owner?.type) room.type = owner.type
  if (owner?.label) room.label = owner.label
  if (owner?.label_dim) { room.label_dim = owner.label_dim; room.label_dim_ft = owner.label_dim_ft }
  if (owner?.type_source !== undefined) room.type_source = owner.type_source
  // printed names read inside the old room(s) that still fall inside this one
  const zones = owners.flatMap(r => r.zones || []).filter(z => pointInPolygon(z.x, z.y, room.polygon))
  if (zones.length) room.zones = zones
  if (owners.length > 1) room.merged_from = owners.map(r => r.id)
  return room
}

/**
 * Pure recalculation: every enclosed area of `walls` is a room.
 * @returns rooms in the detection schema, identities carried over from oldRooms.
 */
export function roomsFromWalls({ walls, openings = [], imageSize, oldRooms = [], detectedWalls = [], ftPerPx = null }) {
  const P = setup({ walls, imageSize, detectedWalls, ftPerPx })
  if (!P || !walls?.length) return []
  const L = labelGrid(buildGrid(walls, openings, P), P.W, P.H)
  const claims = new Map()
  for (const r of oldRooms) {
    const c = roomCentre(r)
    if (!c) continue
    const gx = Math.floor(c.x * P.s), gy = Math.floor(c.y * P.s)
    if (gx < 0 || gy < 0 || gx >= P.W || gy >= P.H) continue
    const lab = L.labels[gy * P.W + gx]
    if (lab) (claims.get(lab) ?? claims.set(lab, []).get(lab)).push(r)
  }
  let fresh = 0
  const rooms = []
  for (let k = 1; k < L.R.length; k++) {
    if (L.R[k].edge || L.R[k].area < P.minCells) continue
    const room = regionToRoom(L, k, P)
    if (room) rooms.push(inherit(room, claims.get(k) || [], () => `room_edit_${fresh++}`))
  }
  const order = new Map(oldRooms.map((r, i) => [r.id, i]))
  rooms.sort((a, b) => (order.get(a.id) ?? 1e9) - (order.get(b.id) ?? 1e9))
  return rooms
}

/**
 * Rooms after an edit: detected rooms the edit does not touch are kept exactly; the
 * rest are recalculated from the edited walls.
 *
 * @param p.detected   the detection result {walls, openings, rooms, image_size}
 * @param p.walls      edited walls, image px [{id, x1, y1, x2, y2}]
 * @param p.openings   edited openings, image px [{wallId|wall_id, x, y, width_px}]
 * @param p.ftPerPx    plan scale when measured
 * @returns {{rooms: Array, changed: boolean}}
 */
export function updateRooms({ detected, walls, openings = [], ftPerPx = null }) {
  const oldRooms = detected?.rooms || []
  const detWalls = detected?.walls || []
  const detOpenings = (detected?.openings || []).map(o => ({ ...o, wallId: o.wallId ?? o.wall_id }))
  const P = setup({ walls, imageSize: detected?.image_size, detectedWalls: detWalls, ftPerPx })
  if (!P) return { rooms: oldRooms, changed: false }
  const { W, H, s } = P
  const g0 = buildGrid(detWalls, detOpenings, P)
  const g1 = buildGrid(walls || [], openings, P)

  // the edit's footprint: cells that are wall in one version and not in the other
  const diff = []
  for (let i = 0; i < W * H; i++) if (g0[i] !== g1[i]) diff.push(i)
  if (!diff.length) return { rooms: oldRooms, changed: false }

  const L0 = labelGrid(g0, W, H), L1 = labelGrid(g1, W, H)
  // An edited-plan region is untouched when it is (almost) the same area as one region
  // before the edit. "Almost": a deleted wall's rounded end freeing a few cells at a
  // neighbouring room's edge must not count as an edit to that room.
  const same = new Uint8Array(L1.R.length)
  {
    const overlap = new Map()                            // k * (n0 + 1) + j -> shared cells
    const n0 = L0.R.length
    for (let i = 0; i < W * H; i++) {
      const k = L1.labels[i], j = L0.labels[i]
      if (!k || !j) continue
      const key = k * (n0 + 1) + j
      overlap.set(key, (overlap.get(key) || 0) + 1)
    }
    const best = new Map()                               // k -> [j, shared]
    for (const [key, n] of overlap) {
      const k = Math.floor(key / (n0 + 1)), j = key % (n0 + 1)
      if (!best.has(k) || n > best.get(k)[1]) best.set(k, [j, n])
    }
    for (let k = 1; k < L1.R.length; k++) {
      const b = best.get(k)
      if (!b) continue
      const [j, n] = b
      const iou = n / (L1.R[k].area + L0.R[j].area - n)
      same[k] = iou >= SAME_REGION_IOU && L1.R[k].edge === L0.R[j].edge ? 1 : 0
    }
  }
  const isRoom = k => k > 0 && !L1.R[k].edge && L1.R[k].area >= P.minCells
  const centreLabel = r => {
    const c = roomCentre(r)
    if (!c) return 0
    const gx = Math.floor(c.x * s), gy = Math.floor(c.y * s)
    return gx < 0 || gy < 0 || gx >= W || gy >= H ? 0 : L1.labels[gy * W + gx]
  }

  // Sample each detected room's floor (~2000 cells): which edited-plan regions it lies
  // in now, and how much of it the edit changed. Sampling the whole floor, not the
  // centre point: a centre can sit on a doorway seal or under a new wall.
  const sampleRoom = r => {
    const poly = r.polygon
    const votes = new Map()
    let total = 0, changed = 0
    if (poly?.length >= 3) {
      let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity
      for (const [x, y] of poly) { x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x); y1 = Math.max(y1, y) }
      const gx0 = Math.max(0, Math.floor(x0 * s)), gx1 = Math.min(W - 1, Math.ceil(x1 * s))
      const gy0 = Math.max(0, Math.floor(y0 * s)), gy1 = Math.min(H - 1, Math.ceil(y1 * s))
      const step = Math.max(1, Math.floor(Math.sqrt(((gx1 - gx0 + 1) * (gy1 - gy0 + 1)) / 2000)))
      for (let gy = gy0; gy <= gy1; gy += step) {
        for (let gx = gx0; gx <= gx1; gx += step) {
          if (!pointInPolygon((gx + 0.5) / s, (gy + 0.5) / s, poly)) continue
          const i = gy * W + gx
          total++
          const k = L1.labels[i]
          if (g0[i] !== g1[i] || (k > 0 && !same[k])) changed++
          if (isRoom(k)) votes.set(k, (votes.get(k) || 0) + 1)
        }
      }
    }
    if (!total) {                                        // no polygon: fall back to the centre
      const k = centreLabel(r)
      total = 1
      if (k > 0 && !same[k]) changed = 1
      if (isRoom(k)) votes.set(k, 1)
    }
    return { votes, total, changed }
  }
  const samples = new Map(oldRooms.map(r => [r.id, sampleRoom(r)]))

  // detected rooms the edit touched: more than a sliver of their floor changed
  const touched = new Set()
  for (const r of oldRooms) {
    const sm = samples.get(r.id)
    if (sm.changed > TOUCH_SHARE * sm.total) touched.add(r.id)
  }

  // Where did each touched room go? Its name goes to the region covering most of its old
  // floor; every other region holding a real share of it (a split) is added as a new room.
  const claims = new Map()
  const newRegions = new Set()
  for (const r of oldRooms) {
    if (!touched.has(r.id)) continue
    const { votes, total } = samples.get(r.id)
    let best = 0, bestN = 0
    for (const [k, n] of votes) {
      if (n > bestN) { best = k; bestN = n }
      if (n >= SPLIT_SHARE * total) newRegions.add(k)
    }
    if (best) { (claims.get(best) ?? claims.set(best, []).get(best)).push(r); newRegions.add(best) }
  }
  // changed enclosed regions next to the edit: a newly closed room
  for (const i of diff) {
    for (const n of [i - 1, i + 1, i - W, i + W]) {
      const k = n >= 0 && n < W * H ? L1.labels[n] : 0
      if (isRoom(k) && !same[k]) newRegions.add(k)
    }
  }
  // a kept detected room's centre must not sit in a region we add (it would double up)
  for (const r of oldRooms) {
    if (touched.has(r.id)) continue
    const k = centreLabel(r)
    if (newRegions.has(k)) { touched.add(r.id); (claims.get(k) ?? claims.set(k, []).get(k)).push(r) }
  }

  let fresh = 0
  const taken = new Set(oldRooms.map(r => r.id))
  const freshId = () => { let id; do { id = `room_edit_${fresh++}` } while (taken.has(id)); taken.add(id); return id }
  const added = []
  for (const k of newRegions) {
    const room = regionToRoom(L1, k, P)
    if (room) added.push(inherit(room, claims.get(k) || [], freshId))
  }
  const byId = new Map(added.map(r => [r.id, r]))
  const rooms = []
  for (const r of oldRooms) {                            // keep the detected order (the tour follows it)
    if (!touched.has(r.id)) rooms.push(r)
    else if (byId.has(r.id)) { rooms.push(byId.get(r.id)); byId.delete(r.id) }
  }
  rooms.push(...byId.values())
  return { rooms, changed: true }
}

export const _internals = { stampSegment, morph, sealGaps, traceOutline, simplify, polygonArea, pointInPolygon }
