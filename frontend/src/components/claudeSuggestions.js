// Turns Claude's verdicts on doors and windows into suggestions for the designer.
// Pure functions: compared with the plan as it is NOW, so a suggestion disappears once it
// is applied, and a verdict stops counting once its door/window has been moved.

const MOVED_PX = 8          // image px; canvas rounding stays well below this

const ARTICLE = { door: 'a door', window: 'a window' }

/** What the backend needs: image-pixel openings with their wall's direction. */
export function checkPayload(openings, walls) {
  const byId = new Map(walls.map(w => [w.id, w]))
  return openings.filter(o => byId.has(o.wallId)).map(o => {
    const w = byId.get(o.wallId)
    return {
      id: String(o.id), type: o.type === 'door' ? 'door' : 'window',
      x: o.x, y: o.y, width_px: o.width_px,
      angle: Math.atan2(w.y2 - w.y1, w.x2 - w.x1),
    }
  })
}

/**
 * verdicts: [{id, x, y, kind, certainty, reason}], openings: the current ones in image px.
 * Returns { suggestions, agreed, stale }. A suggestion's `action` is 'retype' | 'remove' | null
 * (null: only worth a look, there is nothing safe to apply with one click).
 */
export function suggestionsFrom(verdicts, openings, ignored = new Set()) {
  const byId = new Map(openings.map(o => [String(o.id), o]))
  const out = { suggestions: [], agreed: 0, stale: 0 }
  for (const v of verdicts || []) {
    const o = byId.get(String(v.id))
    if (!o) continue                                                   // removed since
    if (Math.hypot(o.x - v.x, o.y - v.y) > MOVED_PX) { out.stale++; continue }
    const now = o.type === 'door' ? 'door' : 'window'
    if (v.kind === now) { out.agreed++; continue }
    if (ignored.has(String(v.id))) continue
    const base = { id: o.id, now, reason: v.reason, certainty: v.certainty }
    const sure = v.certainty !== 'low'
    if ((v.kind === 'door' || v.kind === 'window') && sure) {
      out.suggestions.push({ ...base, action: 'retype', to: v.kind, text: `This ${now} looks like ${ARTICLE[v.kind]}` })
    } else if (v.kind === 'nothing' && sure) {
      out.suggestions.push({ ...base, action: 'remove', text: `No ${now} seems to be drawn here` })
    } else if (v.kind === 'open_passage' && sure) {
      out.suggestions.push({ ...base, action: null, text: `This ${now} looks like an open passage` })
    } else {
      out.suggestions.push({ ...base, action: null, text: `Claude isn't sure about this ${now}` })
    }
  }
  const rank = { retype: 0, remove: 0 }
  out.suggestions.sort((a, b) => (rank[a.action] ?? 1) - (rank[b.action] ?? 1))
  return out
}

/** Rough price before sending, e.g. "about $0.07"; null when the model's price isn't known. */
export function priceText(estimate, count) {
  if (!estimate) return null
  const usd = estimate.usd_base + estimate.usd_per_opening * count
  return usd < 0.01 ? 'less than $0.01' : `about $${usd.toFixed(2)}`
}
