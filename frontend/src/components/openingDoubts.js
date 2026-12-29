// Doors and windows the CAD detection isn't sure about, as a list for the designer.
// Pure functions. An opening is either in the plan, or only `possible`: suggested, and left out
// of rooms and 3D until the designer adds it. Its `doubt` is dropped as soon as the designer
// changes it or says it is right, so nothing is asked twice.

/** What an opening becomes once the designer has dealt with it. */
export const SETTLED = { doubt: null, possible: false }

export const inPlan = o => !o.possible

/** What to keep from a detected opening; null when detection is sure or gave no score (JPG/PNG). */
export function doubtOf(o) {
  if (o.confidence_level !== 'medium' && o.confidence_level !== 'low') return null
  return { score: o.confidence, maybe: o.maybe === 'door' ? 'door' : null, reasons: o.reasons || [] }
}

/** Openings the designer still has to deal with: doubtful ones, and suggestions not added. */
export const unsettledOf = openings => openings.filter(o => o.doubt || o.possible)

/** The openings of a saved layout, with its open questions and suggestions (`unsettled`) put back. */
export function withUnsettled({ openings = [], unsettled = [] }) {
  const open = new Map(unsettled.map(o => [o.id, o]))
  return [
    ...openings.map(o => (open.has(o.id) ? { ...o, doubt: open.get(o.id).doubt } : o)),
    ...unsettled.filter(o => o.possible),
  ]
}

/** toCheck: in the plan but doubtful, least certain first. possible: suggestions, likeliest first. */
export function doubtful(openings) {
  const all = openings.filter(o => o.doubt)
  return {
    toCheck: all.filter(inPlan).sort((a, b) => a.doubt.score - b.doubt.score),
    possible: all.filter(o => !inPlan(o))
      .sort((a, b) => !!b.doubt.maybe - !!a.doubt.maybe || b.doubt.score - a.doubt.score),
  }
}

export function doubtText(o) {
  const now = o.type === 'door' ? 'door' : 'window'
  const maybe = o.doubt.maybe && o.doubt.maybe !== now ? o.doubt.maybe : null
  if (o.possible) return maybe ? `Possible ${maybe}` : `Possible ${now}, but unlikely`
  return maybe ? `This ${now} may be a ${maybe}` : `Check this ${now}`
}
