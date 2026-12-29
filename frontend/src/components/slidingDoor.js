// Sliding doors: glass panels on two tracks, sliding past each other. Pure functions, shared by the
// 2D editor and the 3D scene. Positions are shares of the door's width (0 = one end, 1 = the other).

export const isSliding = o => o?.type === 'door' && o.door_style === 'sliding'

const OVERLAP = 0.04       // neighbouring panels overlap by this share of the width when closed

/** [{ from, to, track }] for a door `open` (0 closed .. 1 fully open); track is -1 or +1, one per side. */
export function slidingPanels(leaves, open = 0) {
  const n = Math.max(2, Math.min(4, Math.round(leaves) || 2))
  const w = (1 + OVERLAP * (n - 1)) / n, step = w - OVERLAP
  // each moving panel ends up in front of a neighbour; with four, the middle two part
  const goesTo = { 2: [0, 0], 3: [0, 0, 2], 4: [0, 0, 3, 3] }[n]
  return goesTo.map((to, i) => {
    const from = (i + (to - i) * Math.max(0, Math.min(1, open))) * step
    // neighbours stand on different tracks; the middle two of four meet on the same one
    return { from, to: from + w, track: n === 4 ? (i === 0 || i === 3 ? -1 : 1) : i % 2 ? 1 : -1 }
  })
}

/** What a door becomes when the designer switches it between sliding and hinged. */
export function switchStyle(o, widthM) {
  if (isSliding(o)) return { ...o, door_style: 'hinged', leaves: widthM > 1.2 ? 2 : 1 }
  return { ...o, door_style: 'sliding', leaves: widthM > 2.8 ? 4 : 2 }
}
