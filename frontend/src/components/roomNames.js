/* What to call a room in the 3D view: the guided tour's captions, the room picker and the
 * names of saved images. Prefers what is printed on the plan. */

// Where the size starts in a printed label: 12'-8" x 12'-0", 3.50 x 4.20, 10 ft, 3600 mm
const SIZE = /\d+\s*(?:['’′"]|(?:ft|feet|mm|cm|m)\b|[x×*]\s*\d|[.,]\d).*$/i
const PART_ORDER = ['living_room', 'dining', 'kitchen']
const PART_NAMES = { living_room: 'LIVING' }
const TYPE_NAMES = { bath: 'BATHROOM', entry: 'ENTRANCE' }

const typeName = (t) => TYPE_NAMES[t] || t.replace(/_/g, ' ').toUpperCase()

/** Printed name, else the detected type, in capitals; null when neither is known. */
export function roomName(r) {
  // An open-plan space is all of its parts, not just the label that was read last.
  const parts = [...new Set((r.zones || []).map((z) => z.type))]
  if (parts.length > 1) {
    const rank = (t) => (PART_ORDER.indexOf(t) + PART_ORDER.length + 1) % (PART_ORDER.length + 1)
    const names = parts.sort((a, b) => rank(a) - rank(b)).map((t) => PART_NAMES[t] || typeName(t))
    return `${names.slice(0, -1).join(', ')} & ${names[names.length - 1]}`
  }
  const printed = (r.label || '').replace(SIZE, '')
    .replace(/\s*(?:[-–:]|#|\bno\.?)\s*(?=\d+\s*$)/i, ' ')      // "BED ROOM - 1", "BEDROOM #2" -> "BED ROOM 1", "BEDROOM 2"
    .replace(/[\s\-–:,(#]+$/, '').trim()
  if (printed.replace(/[^a-z]/gi, '').length >= 3) return printed.toUpperCase()
  return r.type && r.type !== 'undefined' && r.type !== 'room' ? typeName(r.type) : null
}

/**
 * Size caption: the printed size, unless it clearly belongs to a different space (an open-plan
 * room carrying the dining area's label), then the measured size.
 */
export function roomDims(r, sqft) {
  const measured = r.computed_dim_ft ? `${r.computed_dim_ft[0]} × ${r.computed_dim_ft[1]} ft` : ''
  const printed = (r.label_dim || '').match(SIZE)?.[0] || ''
  if (!printed) return measured
  const lf = r.label_dim_ft
  if (Array.isArray(lf) && lf[0] > 0 && lf[1] > 0 && sqft > 0) {
    const ratio = (lf[0] * lf[1]) / sqft
    if (ratio < 0.65 || ratio > 1.5) return measured || printed
  }
  return printed
}

export const titleCase = (t) => t.toLowerCase().replace(/\b[a-z]/g, (c) => c.toUpperCase())

/** Names for a list the user picks from: [{ id, label }], every label different. */
export function roomLabels(rooms) {
  const base = rooms.map((r) => {
    const name = roomName(r)
    return name ? titleCase(name) : 'Room'
  })
  const repeated = (list, i) => list.filter((x) => x === list[i]).length > 1
  const sized = base.map((b, i) => ((b === 'Room' || repeated(base, i)) && rooms[i].area_sqft
    ? `${b} (${Math.round(rooms[i].area_sqft)} sq ft)` : b))
  const seen = {}
  return rooms.map((r, i) => {
    if (!repeated(sized, i)) return { id: r.id, label: sized[i] }
    seen[sized[i]] = (seen[sized[i]] || 0) + 1
    return { id: r.id, label: `${sized[i]} · ${seen[sized[i]]}` }
  })
}
