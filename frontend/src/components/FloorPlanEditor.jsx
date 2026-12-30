import { useEffect, useRef, useState, useCallback, useMemo, useDeferredValue } from 'react'
import { Stage, Layer, Image as KonvaImage, Line, Circle, Rect, Group, Text as KonvaText, Label, Tag } from 'react-konva'
import useImage from 'use-image'
import Icon from './Icon'
import ClaudeCheck from './ClaudeCheck'
import DoubtPanel from './DoubtPanel'
import { doubtOf, inPlan, SETTLED, unsettledOf, withUnsettled } from './openingDoubts'
import { isSliding, slidingPanels, switchStyle } from './slidingDoor'
import { updateRooms } from '../geometry/roomsFromWalls'

/* ─── constants ─────────────────────────────────────────────── */
const GRID_SIZE          = 20
const SNAP_RADIUS        = 14
const HANDLE_RADIUS      = 7
// Main walls — bold, fully opaque structural walls
const MAIN_WALL_STROKE   = 5
const MAIN_WALL_COLOR    = '#b8553a'
// Partition walls — slim, slightly muted interior dividers
const PART_WALL_STROKE   = 2
const PART_WALL_COLOR    = '#8c7f70'
// Selected state
const SEL_WALL_STROKE    = 6
const WALL_STROKE        = 3   // fallback if wall_type unknown
const WALL_COLOR         = '#b8553a'
const SEL_COLOR          = '#2563eb'
const HANDLE_COLOR       = '#ffffff'
const DOOR_COLOR         = '#2f7d5b'
const WIN_COLOR          = '#a8650f'
const DOUBT_COLOR        = '#d97706'
const OPENING_PICK_PX    = 22     // how close to a wall a click must be to place a door/window
const MIN_OPENING_M      = 0.4    // smallest opening a designer can make (metres)
const DEFAULT_OPENING_M  = { door: 0.9, window: 1.2 }
// faint room fills in the studio palette (terracotta, green, amber, blue)
const ROOM_FILLS = ['rgba(184,85,58,0.08)', 'rgba(47,125,91,0.08)', 'rgba(168,101,15,0.08)', 'rgba(37,99,235,0.07)']

/* ─── helpers ────────────────────────────────────────────────── */
function snapToGrid(v) {
  return Math.round(v / GRID_SIZE) * GRID_SIZE
}

function dist(ax, ay, bx, by) {
  return Math.hypot(bx - ax, by - ay)
}

function snapToCorners(x, y, walls, skipWallId, skipEndpoint) {
  let closestPt = null
  let minDist = SNAP_RADIUS
  for (const w of walls) {
    if (w.id === skipWallId) continue
    const pts = [
      { x: w.x1, y: w.y1, which: 'start' },
      { x: w.x2, y: w.y2, which: 'end' },
    ]
    for (const pt of pts) {
      const d = dist(x, y, pt.x, pt.y)
      if (d < minDist) {
        minDist = d
        closestPt = { x: pt.x, y: pt.y, snapped: true }
      }
    }
  }
  return closestPt || { x, y, snapped: false }
}

function getWallMidpoint(wall) {
  return { x: (wall.x1 + wall.x2) / 2, y: (wall.y1 + wall.y2) / 2 }
}

/* Closest point of a wall to (x, y): distance along the wall, the point, and how far off it is. */
function projectOnWall(wall, x, y) {
  const dx = wall.x2 - wall.x1, dy = wall.y2 - wall.y1
  const len = Math.hypot(dx, dy) || 1
  const ux = dx / len, uy = dy / len
  const t = Math.max(0, Math.min(len, (x - wall.x1) * ux + (y - wall.y1) * uy))
  const px = wall.x1 + ux * t, py = wall.y1 + uy * t
  return { t, len, ux, uy, x: px, y: py, d: Math.hypot(x - px, y - py) }
}

function nearestWall(walls, x, y, maxDist) {
  let best = null
  for (const w of walls) {
    const p = projectOnWall(w, x, y)
    if (p.d <= maxDist && (!best || p.d < best.p.d)) best = { wall: w, p }
  }
  return best
}

/* Canvas -> image pixels. Untouched items keep detection's exact coordinates, so an
   unedited plan compares equal to the detection (and keeps its detected rooms). */
function toImageWalls(walls, ratio) {
  const rx = ratio.x > 0 ? ratio.x : 1, ry = ratio.y > 0 ? ratio.y : 1
  return walls.map(w => ({
    id: w.id,
    ...(w.orig ?? { x1: Math.round(w.x1 / rx), y1: Math.round(w.y1 / ry), x2: Math.round(w.x2 / rx), y2: Math.round(w.y2 / ry) }),
    wall_type: w.wall_type,
    ...(w.thickness ? { thickness: w.thickness } : {}),          // image px; 3D falls back to 15 cm
    ...(w.curve != null ? { curve: w.curve } : {}),              // a piece of a curved wall: 3D draws them as one
  }))
}

/* Only what is in the plan: suggestions the designer hasn't added stay out of rooms and 3D. */
function toImageOpenings(openings, ratio) {
  const rx = ratio.x > 0 ? ratio.x : 1, ry = ratio.y > 0 ? ratio.y : 1
  return openings.filter(inPlan).map(({ orig, doubt, possible, ...o }) => ({
    ...o,
    ...(orig ?? { x: Math.round(o.x / rx), y: Math.round(o.y / ry) }),
  }))
}

/* How a detected door hangs, relative to its wall (image px): hinge_end 'start' | 'end'
   along the wall's x1->x2 direction, swing_side +1 | -1 along the wall's normal (-uy, ux).
   CAD gives the hinge and the open leaf's tip; JPG detection does not (swing_known false,
   the designer can flip it). */
function doorSwing(o, wall) {
  const out = { hinge_end: 'start', swing_side: 1, leaves: o.leaves || 1, swing_known: false }
  if (o.door_style) out.door_style = o.door_style                  // 'sliding'; hinged when absent
  if (!wall || !o.hinge) return out
  const dx = wall.x2 - wall.x1, dy = wall.y2 - wall.y1, L = Math.hypot(dx, dy) || 1
  const ux = dx / L, uy = dy / L
  out.hinge_end = (o.hinge[0] - o.x) * ux + (o.hinge[1] - o.y) * uy > 0 ? 'end' : 'start'
  if (o.leaf_end) {
    const side = (o.leaf_end[0] - o.hinge[0]) * -uy + (o.leaf_end[1] - o.hinge[1]) * ux
    out.swing_side = side < 0 ? -1 : 1
    out.swing_known = true
  }
  return out
}

/* Canvas outline of a door's swing: from each hinge, the open leaf and its quarter arc. */
function swingOutline(op, wall, ax, ay, bx, by) {
  const dx = wall.x2 - wall.x1, dy = wall.y2 - wall.y1, L = Math.hypot(dx, dy) || 1
  const ux = dx / L, uy = dy / L
  const side = op.swing_side === -1 ? -1 : 1
  const nx = -uy * side, ny = ux * side
  const leaves = (op.leaves || 1) > 1 ? 2 : 1
  const hinges = leaves === 2
    ? [[ax, ay, 1], [bx, by, -1]]
    : op.hinge_end === 'end' ? [[bx, by, -1]] : [[ax, ay, 1]]
  const r = Math.hypot(bx - ax, by - ay) / leaves
  const pts = []
  for (const [hx, hy, dir] of hinges) {
    // leaf tip open (perpendicular), then the arc back to the closed position along the wall
    pts.push(hx, hy, hx + nx * r, hy + ny * r)
    for (let k = 1; k <= 12; k++) {
      const a = (k / 12) * Math.PI / 2
      pts.push(hx + (nx * Math.cos(a) + ux * dir * Math.sin(a)) * r, hy + (ny * Math.cos(a) + uy * dir * Math.sin(a)) * r)
    }
    if (leaves === 2) pts.push(hx, hy)                   // back to the hinge before the second leaf
  }
  return pts
}

/* A sliding door's panels: one line each, on either side of the wall bar. */
function panelLines(op, ax, ay, bx, by) {
  const dx = bx - ax, dy = by - ay, L = Math.hypot(dx, dy) || 1
  return slidingPanels(op.leaves).map(({ from, to, track }) => {
    const ox = (-dy / L) * 7 * track, oy = (dx / L) * 7 * track
    return [ax + dx * from + ox, ay + dy * from + oy, ax + dx * to + ox, ay + dy * to + oy]
  })
}

/* ─── BackgroundImage ─────────────────────────────────────────── */
function BackgroundImage({ url, stageW, stageH }) {
  const [img] = useImage(url)
  if (!img) return null
  return (
    <KonvaImage
      image={img}
      x={0} y={0}
      width={stageW} height={stageH}
      opacity={0.55}
      listening={false}
    />
  )
}

/* ─── GridLayer ────────────────────────────────────────────────── */
function GridLayer({ stageW, stageH, visible }) {
  if (!visible) return null
  const lines = []
  for (let x = 0; x <= stageW; x += GRID_SIZE) {
    lines.push(
      <Line key={`gx-${x}`} points={[x, 0, x, stageH]}
        stroke="rgba(31,28,24,0.08)" strokeWidth={0.5} listening={false} />
    )
  }
  for (let y = 0; y <= stageH; y += GRID_SIZE) {
    lines.push(
      <Line key={`gy-${y}`} points={[0, y, stageW, y]}
        stroke="rgba(31,28,24,0.08)" strokeWidth={0.5} listening={false} />
    )
  }
  return <>{lines}</>
}

/* ─── Main Editor ────────────────────────────────────────────── */
/** `saved` is an earlier edit of this detection ({walls, openings, unsettled, confirmed}, image px); `onEdit` reports every change the same way. */
export default function FloorPlanEditor({ imageUrl, detection, planSource, onConfirm, saved, onEdit }) {
  const containerRef  = useRef(null)
  const stageRef      = useRef(null)
  const [stageSize,   setStageSz]   = useState({ w: 800, h: 600 })
  const [walls,       setWalls]     = useState([])
  const [openings,    setOpenings]  = useState([])
  const [selectedId,  setSelectedId] = useState(null)
  const [tool,        setTool]      = useState('select')   // 'select' | 'wall' | 'door' | 'window'
  const [snapGrid,    setSnapGrid]  = useState(true)
  const [showDims,    setShowDims]  = useState(true)   // wall-length labels
  const [drawState,   setDrawState] = useState(null)       // {x1,y1} while drawing
  const [scaleRatio,  setScaleRatio] = useState({ x: 1, y: 1 })
  const [confirmed,   setConfirmed] = useState(false)
  const nextId = useRef(1000)
  const justPlaced = useRef(false)   // the click that places a door/window must not also select the wall under it

  /* ── resize observer ──────────────────────────────────────── */
  useEffect(() => {
    const el = containerRef.current
    if (!el) return
    const obs = new ResizeObserver(() => {
      // Guard against firing after unmount
      if (!containerRef.current) return
      const { width, height } = containerRef.current.getBoundingClientRect()
      // Hidden behind another tab it has no size; drawing a faded suggestion at size 0 would crash the page.
      if (width && height) setStageSz({ w: width, h: height })
    })
    obs.observe(el)
    return () => obs.disconnect()
  }, [])

  const lastDetection = useRef(null)
  const prevScaleRatio = useRef({ x: 0, y: 0 })

  /* ── load detection into canvas coords ────────────────────── */
  useEffect(() => {
    if (!detection || !stageSize.w) return
    const { image_size, walls: dWalls, openings: dOpenings } = detection
    const rx = stageSize.w / image_size.width
    const ry = stageSize.h / image_size.height

    if (lastDetection.current !== detection) {
      // First time loading this detection: start from the saved edit if there is one, else from what was detected
      setWalls((saved?.walls || dWalls || []).map(w => ({
        id:   w.id,
        x1:   Math.round(w.x1 * rx),
        y1:   Math.round(w.y1 * ry),
        x2:   Math.round(w.x2 * rx),
        y2:   Math.round(w.y2 * ry),
        wall_type: w.wall_type,
        thickness: w.thickness,
        curve: w.curve,
        orig: { x1: w.x1, y1: w.y1, x2: w.x2, y2: w.y2 },   // image px, until the designer moves it
      })))

      const dWallById = new Map((dWalls || []).map(w => [w.id, w]))
      setConfirmed(!!saved?.confirmed)
      // new walls and openings must not reuse an id that is already taken
      for (const it of [...(saved?.walls || []), ...(saved?.openings || [])]) nextId.current = Math.max(nextId.current, (Number(/_new_(\d+)$/.exec(it.id)?.[1]) || 0) + 1)
      const suggested = (detection.possible_openings || []).map(o => ({ ...o, possible: true }))
      setOpenings(saved ? withUnsettled(saved).map(o => ({ ...o, x: Math.round(o.x * rx), y: Math.round(o.y * ry), orig: { x: o.x, y: o.y } })) : [...(dOpenings || []), ...suggested].map(o => ({
        id:       o.id,
        wallId:   o.wall_id,
        x:        Math.round(o.x * rx),
        y:        Math.round(o.y * ry),
        type:     o.type,
        width_px: o.width_px || (o.type === 'door' ? 90 : 120),
        orig:     { x: o.x, y: o.y },                       // image px, until the designer moves it
        possible: !!o.possible,                             // only a suggestion until the designer adds it
        doubt:    doubtOf(o),                               // why detection is unsure, until the designer settles it
        ...(o.type === 'door' ? doorSwing(o, dWallById.get(o.wall_id)) : {}),
      })))
      
      lastDetection.current = detection
    } else {
      // Stage resized, scale the existing walls and openings instead of wiping edits
      const px = prevScaleRatio.current.x
      const py = prevScaleRatio.current.y
      if (px > 0 && py > 0 && (px !== rx || py !== ry)) {
        const factorX = rx / px
        const factorY = ry / py
        
        setWalls(ws => ws.map(w => ({
          ...w,
          x1: Math.round(w.x1 * factorX),
          y1: Math.round(w.y1 * factorY),
          x2: Math.round(w.x2 * factorX),
          y2: Math.round(w.y2 * factorY),
        })))
        
        setOpenings(ops => ops.map(o => ({
          ...o,
          x: Math.round(o.x * factorX),
          y: Math.round(o.y * factorY),
        })))
      }
    }

    prevScaleRatio.current = { x: rx, y: ry }
    setScaleRatio({ x: rx, y: ry })
  }, [detection, stageSize.w, stageSize.h])

  /* ── report edits, so they can be saved before they are confirmed ── */
  useEffect(() => {
    if (lastDetection.current !== detection || !walls.length) return
    // Questions still open are saved too, so they are there again when the project is reopened.
    const unsettled = unsettledOf(openings).map(o => ({ ...toImageOpenings([{ ...o, possible: false }], scaleRatio)[0], doubt: o.doubt, possible: !!o.possible }))
    onEdit?.({ walls: toImageWalls(walls, scaleRatio), openings: toImageOpenings(openings, scaleRatio), ...(unsettled.length ? { unsettled } : {}), confirmed })
  }, [walls, openings, confirmed])

  /* ── keyboard: Delete selected wall ───────────────────────── */
  useEffect(() => {
    function onKey(e) {
      if (e.target && (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA')) return
      if ((e.key === 'Delete' || e.key === 'Backspace') && selectedId) {
        removeById(selectedId)
      }
      if (e.key === 'Escape') { setTool('select'); setDrawState(null) }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [selectedId])

  /* ── stage click (deselect / start drawing) ───────────────── */
  function onStageMouseDown(e) {
    justPlaced.current = false          // a new press: only the placing press itself is ignored by walls
    if (confirmed) return
    const pos  = stageRef.current.getPointerPosition()
    let   { x, y } = pos

    if (tool === 'door' || tool === 'window') {
      placeOpening(tool, x, y)
      return
    }

    if (snapGrid) { x = snapToGrid(x); y = snapToGrid(y) }
    const snapped = snapToCorners(x, y, walls, null, null)
    x = snapped.x; y = snapped.y

    if (tool === 'wall') {
      if (!drawState) {
        setDrawState({ x1: x, y1: y })
      } else {
        if (drawState.x1 === x && drawState.y1 === y) {
          // Reject zero-length wall; cancel drawing
          setDrawState(null)
          setTool('select')
          return
        }
        // Finish wall
        const id = `wall_new_${nextId.current++}`
        setWalls(ws => [...ws, { id, x1: drawState.x1, y1: drawState.y1, x2: x, y2: y, wall_type: 'partition' }])
        setDrawState(null)
        setTool('select')
        setSelectedId(id)
      }
    } else {
      // Deselect if clicking blank stage
      if (e.target === e.target.getStage()) setSelectedId(null)
    }
  }

  /* ── drag an endpoint ──────────────────────────────────────── */
  function onEndpointDrag(wallId, endpoint, e) {
    if (confirmed) return
    let { x, y } = e.target.position()
    if (snapGrid) { x = snapToGrid(x); y = snapToGrid(y) }
    const snapped = snapToCorners(x, y, walls, wallId, endpoint)
    x = snapped.x; y = snapped.y

    const moved = (() => {
      const w = walls.find(v => v.id === wallId)
      if (!w) return null
      return endpoint === 'start' ? { ...w, x1: x, y1: y, orig: null } : { ...w, x2: x, y2: y, orig: null }
    })()
    setWalls(ws => ws.map(w => (w.id === wallId && moved ? moved : w)))
    // Doors and windows on this wall slide along with it, kept on the new line.
    if (moved) {
      setOpenings(os => os.map(o => {
        if (o.wallId !== wallId) return o
        const p = projectOnWall(moved, o.x, o.y)
        return { ...o, x: Math.round(p.x), y: Math.round(p.y), orig: null }
      }))
    }
  }

  /* ── doors and windows ───────────────────────────────────── */
  // width_px stays in IMAGE pixels (as detection and 3D use it); on the canvas a length
  // along a wall is stretched by the stage's per-axis scale, so convert both ways here.
  function lenFactor(wall) {
    const dx = (wall.x2 - wall.x1) / (scaleRatio.x || 1), dy = (wall.y2 - wall.y1) / (scaleRatio.y || 1)
    const l = Math.hypot(dx, dy) || 1
    return Math.hypot((dx / l) * (scaleRatio.x || 1), (dy / l) * (scaleRatio.y || 1))
  }
  function metresToImagePx(m) {
    const ftPerPx = detection?.stats?.scale_ft_per_px ?? detection?.measurements?.scale_ft_per_px ?? null
    return ftPerPx ? (m / 0.3048) / ftPerPx : null
  }
  function defaultWidthPx(type) {
    return metresToImagePx(DEFAULT_OPENING_M[type]) ?? (type === 'door' ? 90 : 120)
  }
  function minWidthPx() {
    return metresToImagePx(MIN_OPENING_M) ?? 30
  }

  function placeOpening(type, x, y) {
    const hit = nearestWall(walls, x, y, OPENING_PICK_PX)
    if (!hit) return                         // a click away from every wall places nothing
    const id = `opening_new_${nextId.current++}`
    justPlaced.current = true
    const wallLenImg = hit.p.len / lenFactor(hit.wall)
    const width = Math.min(defaultWidthPx(type), wallLenImg)
    const half = (width * lenFactor(hit.wall)) / 2
    const p = projectOnWall(hit.wall, x, y)
    const t = Math.max(half, Math.min(p.len - half, p.t))
    setOpenings(os => [...os, {
      id, wallId: hit.wall.id, type, width_px: width,
      ...(type === 'door' ? { hinge_end: 'start', swing_side: 1, leaves: 1, swing_known: false } : {}),
      x: Math.round(hit.wall.x1 + p.ux * t), y: Math.round(hit.wall.y1 + p.uy * t),
    }])
    setSelectedId(id)
    setTool('select')
  }

  function selectWall(id) {
    if (confirmed || tool !== 'select' || justPlaced.current) return
    setSelectedId(id)
  }

  function removeById(id) {
    setWalls(ws => ws.filter(w => w.id !== id))
    setOpenings(os => os.filter(o => o.id !== id && o.wallId !== id))   // a wall's openings go with it
    setSelectedId(null)
  }

  function moveOpening(op) {
    if (confirmed) return
    const wall = walls.find(w => w.id === op.wallId)
    if (!wall) return
    const pos = stageRef.current.getPointerPosition()
    const half = (op.width_px * lenFactor(wall)) / 2
    const p = projectOnWall(wall, pos.x, pos.y)
    const t = Math.max(Math.min(half, p.len / 2), Math.min(p.len - half, p.t))
    const at = { x: Math.round(wall.x1 + p.ux * t), y: Math.round(wall.y1 + p.uy * t) }
    setOpenings(os => os.map(o => o.id === op.id ? { ...o, ...at, orig: null, ...SETTLED } : o))
    return at
  }

  function resizeOpening(op, end) {
    if (confirmed) return
    const wall = walls.find(w => w.id === op.wallId)
    if (!wall) return
    const f = lenFactor(wall)
    const pos = stageRef.current.getPointerPosition()
    const cur = projectOnWall(wall, op.x, op.y)
    const half = (op.width_px * f) / 2
    const fixed = end === 'start' ? cur.t + half : cur.t - half          // the opposite end stays put
    const t = projectOnWall(wall, pos.x, pos.y).t
    const lo = Math.min(t, fixed), hi = Math.max(t, fixed)
    const w = Math.max(minWidthPx() * f, hi - lo)
    const mid = Math.max(w / 2, Math.min(cur.len - w / 2, (lo + hi) / 2))
    setOpenings(os => os.map(o => o.id === op.id ? {
      ...o, width_px: w / f, x: Math.round(wall.x1 + cur.ux * mid), y: Math.round(wall.y1 + cur.uy * mid), orig: null, ...SETTLED,
    } : o))
    const tEnd = end === 'start' ? mid - w / 2 : mid + w / 2
    return { x: wall.x1 + cur.ux * tEnd, y: wall.y1 + cur.uy * tEnd }
  }

  function setOpeningType(id, type) {
    setOpenings(os => os.map(o => o.id === id
      ? { ...o, type, ...SETTLED, ...(type === 'door' && !o.hinge_end ? { hinge_end: 'start', swing_side: 1, leaves: 1, swing_known: false } : {}) }
      : o))
  }

  function acceptOpening(id) {
    setOpenings(os => os.map(o => o.id === id ? { ...o, ...SETTLED } : o))
  }

  function switchDoorStyle(id) {
    setOpenings(os => os.map(o => o.id === id ? { ...switchStyle(o, o.width_px / (metresToImagePx(1) ?? 100)), ...SETTLED } : o))
  }

  // Next way the door can hang: hinge at the other end, or opening to the other side.
  // (Double doors only change side.)
  function flipSwing(id) {
    setOpenings(os => os.map(o => {
      if (o.id !== id) return o
      const side = o.swing_side === -1 ? -1 : 1, end = o.hinge_end === 'end' ? 'end' : 'start'
      if ((o.leaves || 1) > 1) return { ...o, swing_side: -side, swing_known: true }
      const order = [['start', 1], ['start', -1], ['end', -1], ['end', 1]]
      const i = order.findIndex(([e, sd]) => e === end && sd === side)
      const [e2, s2] = order[(i + 1) % 4]
      return { ...o, hinge_end: e2, swing_side: s2, swing_known: true }
    }))
  }

  /* ── drag a whole wall ────────────────────────────────────── */
  function onWallDrag(wallId, e) {
    if (confirmed) return
    const node = e.target
    let dx = node.x(), dy = node.y()
    node.position({ x: 0, y: 0 })       // the line's points carry the move, not the node
    if (!dx && !dy) return
    const wall = walls.find(w => w.id === wallId)
    if (!wall) return
    if (snapGrid) {                      // snap the wall's start; the end follows by the same offset
      dx = snapToGrid(wall.x1 + dx) - wall.x1
      dy = snapToGrid(wall.y1 + dy) - wall.y1
    }
    // the wall leaves its detected position, and its doors and windows move with it
    setWalls(ws => ws.map(w => w.id === wallId
      ? { ...w, x1: w.x1 + dx, y1: w.y1 + dy, x2: w.x2 + dx, y2: w.y2 + dy, orig: null } : w))
    setOpenings(os => os.map(o => o.wallId === wallId
      ? { ...o, x: Math.round(o.x + dx), y: Math.round(o.y + dy), orig: null } : o))
  }

  /* ── delete selected ─────────────────────────────────────── */
  function deleteSelected() {
    if (selectedId) removeById(selectedId)
  }

  /* ── confirm layout ──────────────────────────────────────── */
  function handleConfirm() {
    setConfirmed(true)
    setTool('select')
    setSelectedId(null)
    // Image space for Phase 3; rooms recalculated where the designer changed walls
    const imageSpaceWalls = toImageWalls(walls, scaleRatio)
    const imageSpaceOpenings = toImageOpenings(openings, scaleRatio)
    const { rooms } = updateRooms({ detected: detection, walls: imageSpaceWalls, openings: imageSpaceOpenings, ftPerPx: scaleFtPerPx })
    onConfirm?.({ walls: imageSpaceWalls, openings: imageSpaceOpenings, rooms })
  }

  /* ── rooms that follow the edits (shown live, sent on confirm) ── */
  // Deferred so dragging stays smooth: React recalculates when it has a spare moment.
  const liveWalls = useDeferredValue(walls)
  const liveOpenings = useDeferredValue(openings)
  const liveRooms = useMemo(() => {
    if (!detection) return { rooms: [], changed: false }
    return updateRooms({
      detected: detection,
      walls: toImageWalls(liveWalls, scaleRatio),
      openings: toImageOpenings(liveOpenings, scaleRatio),
      ftPerPx: detection?.stats?.scale_ft_per_px ?? detection?.measurements?.scale_ft_per_px ?? null,
    })
  }, [detection, liveWalls, liveOpenings, scaleRatio])

  /* ── live preview line while drawing ─────────────────────── */
  const [mousePos, setMousePos] = useState({ x: 0, y: 0 })
  function onStageMouseMove(e) {
    if (tool !== 'wall' || !drawState) return
    const pos = stageRef.current.getPointerPosition()
    let { x, y } = pos
    if (snapGrid) { x = snapToGrid(x); y = snapToGrid(y) }
    setMousePos({ x, y })
  }

  /* ── real-world scale for dimension labels ────────────────── */
  const rxR = scaleRatio.x || 1
  const ryR = scaleRatio.y || 1
  // ft-per-pixel in ORIGINAL image space (set when detection ran with ?measure).
  const scaleFtPerPx = detection?.stats?.scale_ft_per_px
                    ?? detection?.measurements?.scale_ft_per_px ?? null
  function wallLabel(w) {
    // Convert canvas coords back to image space (x/rx, y/ry) so the length is
    // correct even when the stage aspect differs, then to feet if calibrated.
    const imgLen = dist(w.x1 / rxR, w.y1 / ryR, w.x2 / rxR, w.y2 / ryR)
    if (scaleFtPerPx) return `${(imgLen * scaleFtPerPx).toFixed(1)} ft`
    return `${Math.round(dist(w.x1, w.y1, w.x2, w.y2))} px`
  }

  const planOpenings = openings.filter(inPlan)
  const selectedOpening = openings.find(o => o.id === selectedId) || null

  /* ── render ──────────────────────────────────────────────── */
  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%', width: '100%', background: 'var(--bg-deep)' }}>

      {/* Toolbar */}
      <div className="editor-toolbar">
        <div className="toolbar-group">
          <button
            id="tool-select"
            className={`tool-btn ${tool === 'select' ? 'active' : ''}`}
            onClick={() => { setTool('select'); setDrawState(null) }}
            title="Select / Move (Esc)"
          >
            <Icon name="cursor" size={14} /> Select
          </button>
          <button
            id="tool-draw"
            className={`tool-btn ${tool === 'wall' ? 'active' : ''}`}
            onClick={() => { setTool('wall'); setSelectedId(null) }}
            disabled={confirmed}
            title="Draw Wall (click two points)"
          >
            <Icon name="pen" size={14} /> Draw wall
          </button>
          <button
            id="tool-door"
            className={`tool-btn ${tool === 'door' ? 'active' : ''}`}
            onClick={() => { setTool('door'); setDrawState(null); setSelectedId(null) }}
            disabled={confirmed}
            title="Add a door (click on a wall)"
          >
            <Icon name="door" size={14} /> Door
          </button>
          <button
            id="tool-window"
            className={`tool-btn ${tool === 'window' ? 'active' : ''}`}
            onClick={() => { setTool('window'); setDrawState(null); setSelectedId(null) }}
            disabled={confirmed}
            title="Add a window (click on a wall)"
          >
            <Icon name="window" size={14} /> Window
          </button>
          <button
            id="tool-delete"
            className="tool-btn danger"
            onClick={deleteSelected}
            disabled={!selectedId || confirmed}
            title="Delete the selected wall, door or window (Del)"
          >
            <Icon name="trash" size={14} /> Delete
          </button>
          {selectedOpening && !confirmed && (
            <button
              id="tool-switch-type"
              className="tool-btn"
              onClick={() => setOpeningType(selectedOpening.id, selectedOpening.type === 'door' ? 'window' : 'door')}
              title="Change this opening's type"
            >
              <Icon name={selectedOpening.type === 'door' ? 'window' : 'door'} size={14} /> Make it a {selectedOpening.type === 'door' ? 'window' : 'door'}
            </button>
          )}
          {selectedOpening?.type === 'door' && !confirmed && (
            <button
              id="tool-door-style"
              className="tool-btn"
              onClick={() => switchDoorStyle(selectedOpening.id)}
              title="Change between a sliding door and a hinged door"
            >
              <Icon name="door" size={14} /> Make it {isSliding(selectedOpening) ? 'hinged' : 'sliding'}
            </button>
          )}
          {selectedOpening?.type === 'door' && !isSliding(selectedOpening) && !confirmed && (
            <button
              id="tool-flip-swing"
              className="tool-btn"
              onClick={() => flipSwing(selectedOpening.id)}
              title="Change the hinge side and which way the door opens"
            >
              <Icon name="door" size={14} /> Flip swing
            </button>
          )}
        </div>

        <div className="toolbar-group">
          <label className="snap-toggle">
            <input type="checkbox" checked={snapGrid} onChange={e => setSnapGrid(e.target.checked)} />
            <span>Snap to grid</span>
          </label>
          <label className="snap-toggle" title="Show wall length labels">
            <input type="checkbox" checked={showDims} onChange={e => setShowDims(e.target.checked)} />
            <span>Dimensions{scaleFtPerPx ? ' (ft)' : ''}</span>
          </label>
          <div className="wall-count-badge">
            <Icon name="wall" size={13} /> {walls.length} walls{' · '}
            <Icon name="door" size={13} /> {planOpenings.filter(o => o.type === 'door').length}{' · '}
            <Icon name="window" size={13} /> {planOpenings.filter(o => o.type !== 'door').length}{' · '}
            <Icon name="room" size={13} /> {liveRooms.rooms.length} rooms
          </div>
        </div>

        <div className="toolbar-group">
        <DoubtPanel
          openings={openings}
          canvasWidth={stageSize.w}
          disabled={confirmed}
          onSelect={id => { setTool('select'); setDrawState(null); setSelectedId(id) }}
          onAccept={acceptOpening}
          onRetype={setOpeningType}
          onRemove={removeById}
        />
        {/* optional and paid: shows nothing unless the server has it switched on */}
        <ClaudeCheck
          key={planSource}
          source={planSource}
          openings={planOpenings}
          canvasWidth={stageSize.w}
          getPlan={() => ({ walls: toImageWalls(walls, scaleRatio), openings: toImageOpenings(openings, scaleRatio) })}
          disabled={confirmed}
          onSelect={id => { setTool('select'); setDrawState(null); setSelectedId(id) }}
          onRetype={setOpeningType}
          onRemove={removeById}
        />
        {confirmed && (
          <button
            id="btn-edit-layout"
            className="tool-btn"
            onClick={() => setConfirmed(false)}
            title="Unlock the layout to change walls, then confirm again"
          >
            <Icon name="edit" size={14} /> Edit layout
          </button>
        )}
        <button
          id="btn-confirm-layout"
          className={`confirm-btn ${confirmed ? 'done' : ''}`}
          onClick={handleConfirm}
          disabled={confirmed || walls.length === 0}
        >
          {confirmed
            ? <><Icon name="check" size={15} strokeWidth={2.25} /> Layout confirmed</>
            : <>Confirm layout <Icon name="arrowRight" size={15} /></>}
        </button>
        </div>
      </div>

      {/* Konva Stage */}
      <div ref={containerRef} style={{ flex: 1, overflow: 'hidden', cursor: tool === 'select' ? 'default' : 'crosshair' }}>
        <Stage
          ref={stageRef}
          width={stageSize.w}
          height={stageSize.h}
          onMouseDown={onStageMouseDown}
          onMouseMove={onStageMouseMove}
        >
          <Layer>
            {/* Background floor plan image */}
            {imageUrl && <BackgroundImage url={imageUrl} stageW={stageSize.w} stageH={stageSize.h} />}

            {/* Grid */}
            <GridLayer stageW={stageSize.w} stageH={stageSize.h} visible={snapGrid} />

            {/* Rooms: faint fills so the designer sees what each edit does to them.
                Rooms recalculated after an edit get a dashed outline. */}
            {stageSize.w > 0 && stageSize.h > 0 && liveRooms.rooms.map((room, i) => {
              if (!(room.polygon?.length >= 3)) return null
              const pts = room.polygon.flatMap(([px, py]) => [px * rxR, py * ryR])
              const name = room.type && !['room', 'undefined', 'unknown'].includes(room.type)
                ? room.type.replace(/_/g, ' ') : ''
              const size = room.area_sqft ? `${Math.round(room.area_sqft)} ft²` : ''
              const c = room.centroid ?? { x: room.bbox.x + room.bbox.w / 2, y: room.bbox.y + room.bbox.h / 2 }
              return (
                <Group key={`room-${room.id}`} listening={false}>
                  {/* perfectDrawEnabled off: fill + stroke would otherwise draw through a
                      stage-sized buffer, which throws once the editor is hidden (size 0) */}
                  <Line points={pts} closed fill={ROOM_FILLS[i % ROOM_FILLS.length]}
                    stroke={room.recalculated ? SEL_COLOR : undefined} strokeWidth={room.recalculated ? 1 : 0}
                    dash={room.recalculated ? [5, 4] : undefined} perfectDrawEnabled={false} />
                  {(name || size) && (
                    <KonvaText x={c.x * rxR - 60} y={c.y * ryR - 7} width={120} align="center"
                      text={[name, size].filter(Boolean).join(' · ')} fontSize={10}
                      fill="rgba(58,48,38,0.75)" fontFamily="'Albert Sans', sans-serif" />
                  )}
                </Group>
              )
            })}

            {/* Walls */}
            {walls.map(wall => {
              const isSel    = wall.id === selectedId
              const isMain   = wall.wall_type === 'main_wall'
              const baseColor  = isSel ? SEL_COLOR
                               : isMain ? MAIN_WALL_COLOR
                               : PART_WALL_COLOR
              const baseWidth  = isSel ? SEL_WALL_STROKE
                               : isMain ? MAIN_WALL_STROKE
                               : PART_WALL_STROKE
              const shadowBlur = isSel ? 6 : 0
              const opacity    = isMain ? 1.0 : 0.72

              return (
                <Group key={wall.id}>
                  {/* Hit area (wider, invisible). A selected wall can be dragged to move it whole. */}
                  <Line
                    points={[wall.x1, wall.y1, wall.x2, wall.y2]}
                    stroke="transparent"
                    strokeWidth={22}
                    lineCap="round"
                    draggable={isSel && !confirmed && tool === 'select'}
                    onMouseDown={() => !confirmed && tool === 'select' && setSelectedId(wall.id)}
                    onTap={() => !confirmed && setSelectedId(wall.id)}
                    onMouseEnter={e => { if (!confirmed && tool === 'select') e.target.getStage().container().style.cursor = isSel ? 'move' : 'pointer' }}
                    onMouseLeave={e => { e.target.getStage().container().style.cursor = '' }}
                    onDragMove={e => onWallDrag(wall.id, e)}
                    onDragEnd={e => onWallDrag(wall.id, e)}
                  />
                  {/* Visible wall line */}
                  <Line
                    points={[wall.x1, wall.y1, wall.x2, wall.y2]}
                    stroke={baseColor}
                    strokeWidth={baseWidth}
                    opacity={opacity}
                    lineCap="round"
                    shadowColor={baseColor}
                    shadowBlur={shadowBlur}
                    shadowOpacity={isSel ? 0.8 : 0.45}
                    listening={false}
                  />
                  {/* Length label — shown for all walls when dimensions are
                      on, and always for the selected wall. Real feet when the
                      plan was measured, else pixels. */}
                  {(showDims || isSel) && (() => {
                    const mid = getWallMidpoint(wall)
                    return (
                      <Label x={mid.x} y={mid.y} listening={false}>
                        <Tag
                          fill={isSel ? SEL_COLOR : 'rgba(255,255,255,0.94)'}
                          cornerRadius={3}
                          pointerDirection="down"
                          pointerWidth={0}
                          pointerHeight={0}
                        />
                        <KonvaText
                          text={wallLabel(wall)}
                          fontSize={11}
                          fontStyle={isMain ? 'bold' : 'normal'}
                          fill={isSel ? '#ffffff' : '#1f1c18'}
                          fontFamily="'Albert Sans', sans-serif"
                          padding={3}
                        />
                      </Label>
                    )
                  })()}
                  {/* Unselected endpoint dots */}
                  {!isSel && (
                    <>
                      <Circle x={wall.x1} y={wall.y1} radius={3} fill={WALL_COLOR} opacity={0.6} listening={false} />
                      <Circle x={wall.x2} y={wall.y2} radius={3} fill={WALL_COLOR} opacity={0.6} listening={false} />
                    </>
                  )}
                </Group>
              )
            })}

            {/* Doors and windows: a bar along the wall. Click to select, drag to slide,
                drag an end to resize. */}
            {openings.filter(op => !confirmed || inPlan(op)).map(op => {
              const wall = walls.find(w => w.id === op.wallId)
              const color = op.type === 'door' ? DOOR_COLOR : WIN_COLOR
              if (!wall) {
                return <Circle key={op.id} x={op.x} y={op.y} radius={10} stroke={color} strokeWidth={2} listening={false} />
              }
              const p = projectOnWall(wall, op.x, op.y)
              const half = (op.width_px * lenFactor(wall)) / 2
              const ax = op.x - p.ux * half, ay = op.y - p.uy * half
              const bx = op.x + p.ux * half, by = op.y + p.uy * half
              const isSel = op.id === selectedId
              return (
                <Group key={op.id} opacity={op.possible && !isSel ? 0.55 : 1}>
                  {op.doubt && !confirmed && (
                    <>
                      <Circle x={op.x} y={op.y} radius={16} stroke={DOUBT_COLOR} strokeWidth={2.5} dash={[5, 4]} listening={false} />
                      <KonvaText x={op.x + 13} y={op.y - 24} text="?" fontSize={15} fontStyle="bold"
                        fill={DOUBT_COLOR} fontFamily="Inter, sans-serif" listening={false} />
                    </>
                  )}
                  {isSliding(op) && !op.possible && panelLines(op, ax, ay, bx, by).map((pts, i) => (
                    <Line key={i} points={pts} stroke={color} strokeWidth={2.5} listening={false} />
                  ))}
                  {op.type === 'door' && !isSliding(op) && !op.possible && (
                    <Line points={swingOutline(op, wall, ax, ay, bx, by)} stroke={color}
                      strokeWidth={1.2} opacity={op.swing_known === false ? 0.45 : 0.85}
                      dash={op.swing_known === false ? [3, 3] : undefined} listening={false} />
                  )}
                  <Line points={[ax, ay, bx, by]} stroke={isSel ? SEL_COLOR : color} strokeWidth={isSel ? 9 : op.possible ? 3 : 7}
                    dash={op.possible ? [6, 5] : undefined} lineCap="butt" opacity={0.9} listening={false} />
                  <Circle
                    x={op.x} y={op.y} radius={isSel ? 9 : 8}
                    fill={op.type === 'door' ? 'rgba(47,125,91,0.25)' : 'rgba(168,101,15,0.25)'}
                    stroke={isSel ? SEL_COLOR : color} strokeWidth={2}
                    draggable={!confirmed && tool === 'select'}
                    onMouseDown={e => { if (!confirmed && tool === 'select') { e.cancelBubble = true; setSelectedId(op.id) } }}
                    onTap={() => !confirmed && setSelectedId(op.id)}
                    onDragMove={e => { const at = moveOpening(op); if (at) e.target.position(at) }}
                  />
                  {isSel && !confirmed && [['start', ax, ay], ['end', bx, by]].map(([end, hx, hy]) => (
                    <Rect
                      key={end} x={hx} y={hy} width={10} height={10} offsetX={5} offsetY={5}
                      fill={HANDLE_COLOR} stroke={SEL_COLOR} strokeWidth={2}
                      draggable
                      onMouseDown={e => { e.cancelBubble = true }}
                      onDragMove={e => { const at = resizeOpening(op, end); if (at) e.target.position(at) }}
                    />
                  ))}
                </Group>
              )
            })}

            {/* Drag handles for the selected wall, drawn above every wall so a
                handle at a shared corner isn't hidden by the neighbouring wall. */}
            {(() => {
              const wall = walls.find(w => w.id === selectedId)
              if (!wall || confirmed) return null
              return (
                <>
                  <Circle
                    x={wall.x1} y={wall.y1}
                    radius={HANDLE_RADIUS}
                    fill={HANDLE_COLOR}
                    stroke={SEL_COLOR}
                    strokeWidth={2}
                    draggable
                    onDragMove={e => onEndpointDrag(wall.id, 'start', e)}
                    dragBoundFunc={pos => pos}
                    onMouseEnter={e => { e.target.getStage().container().style.cursor = 'grab' }}
                    onMouseLeave={e => { e.target.getStage().container().style.cursor = '' }}
                  />
                  <Circle
                    x={wall.x2} y={wall.y2}
                    radius={HANDLE_RADIUS}
                    fill={HANDLE_COLOR}
                    stroke={SEL_COLOR}
                    strokeWidth={2}
                    draggable
                    onDragMove={e => onEndpointDrag(wall.id, 'end', e)}
                    dragBoundFunc={pos => pos}
                    onMouseEnter={e => { e.target.getStage().container().style.cursor = 'grab' }}
                    onMouseLeave={e => { e.target.getStage().container().style.cursor = '' }}
                  />
                </>
              )
            })()}

            {/* Live preview line while drawing */}
            {tool === 'wall' && drawState && (
              <Line
                points={[drawState.x1, drawState.y1, mousePos.x, mousePos.y]}
                stroke={SEL_COLOR}
                strokeWidth={2}
                dash={[6, 4]}
                lineCap="round"
                opacity={0.8}
                listening={false}
              />
            )}
          </Layer>
        </Stage>
      </div>

      {/* Hint bar */}
      <div className="editor-hint">
        <Icon name={confirmed ? 'checkCircle' : 'info'} size={14} />
        {confirmed
          ? 'Layout confirmed and sent to 3D. To change walls, click Edit layout, then confirm again.'
          : tool === 'wall' && !drawState
          ? 'Click to place the first end of the new wall.'
          : tool === 'wall' && drawState
          ? 'Click to place the second end and finish the wall.'
          : tool === 'door' || tool === 'window'
          ? `Click on a wall to place a ${tool} there.`
          : selectedOpening?.possible
          ? `Possible ${selectedOpening.type}, not in the plan yet. Add or ignore it in the "to check" list.`
          : selectedOpening
          ? `${selectedOpening.type === 'door' ? 'Door' : 'Window'} selected. Drag it along the wall, drag a square end to resize it, or press Delete to remove it.`
          : selectedId
          ? 'Drag the wall to move it, or drag its round handles to change its ends. Press Delete to remove it.'
          : 'Click a wall, door or window to select it. Use the tools to add missing walls, doors and windows, then confirm the layout.'}
      </div>
    </div>
  )
}
