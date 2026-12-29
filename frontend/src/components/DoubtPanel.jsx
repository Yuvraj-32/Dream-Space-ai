import { useState } from 'react'
import Icon from './Icon'
import { doubtful, doubtText } from './openingDoubts'

/**
 * "To check": doors and windows detection isn't sure about, with one-click answers, and the
 * unlikely ones it left out of the plan. Renders nothing when there are none.
 * `openings` are the editor's own, in canvas pixels.
 */
export default function DoubtPanel({ openings, canvasWidth, disabled, onSelect, onAccept, onRetype, onRemove }) {
  const [open, setOpen] = useState(false)
  const [side, setSide] = useState('right')
  const { toCheck, possible } = doubtful(openings)
  if (!toCheck.length && !possible.length) return null

  // Select an item on the plan, and move the panel off it if it would cover it.
  function show(o) {
    setSide(o.x > canvasWidth / 2 ? 'left' : 'right')
    onSelect(o.id)
  }

  function item(o) {
    const now = o.type === 'door' ? 'door' : 'window'
    const other = now === 'door' ? 'window' : 'door'
    const retype = { label: o.possible ? `Add as ${other}` : `Make it a ${other}`, run: () => { show(o); onRetype(o.id, other) } }
    const keep = { label: o.possible ? `Add as ${now}` : "It's right", run: () => onAccept(o.id) }
    const likely = o.doubt.maybe === other ? other : now
    return (
      <li key={o.id}>
        <button className="review-item" onClick={() => show(o)} title="Show it on the plan">
          <Icon name={o.possible ? likely : now} size={14} />
          <span>{doubtText(o)}<small>{o.doubt.reasons.join(' · ')}</small></span>
        </button>
        <div className="review-actions">
          <button className="btn btn-ghost btn-sm" onClick={() => onRemove(o.id)}>{o.possible ? 'Ignore' : 'Remove'}</button>
          {(likely === now ? [retype, keep] : [keep, retype]).map(a => (
            <button key={a.label} className="btn btn-sm" onClick={a.run}>{a.label}</button>
          ))}
        </div>
      </li>
    )
  }

  return (
    <div className="review-box">
      <button
        id="btn-doubts"
        className={`tool-btn doubt-btn ${open ? 'active' : ''}`}
        onClick={() => setOpen(v => !v)}
        disabled={disabled}
        title="Doors and windows the detection isn't sure about"
      >
        <Icon name="alert" size={14} /> {toCheck.length ? `${toCheck.length} to check` : `${possible.length} suggested`}
      </button>

      {open && !disabled && (
        <div className={`review-panel ${side}`} role="dialog" aria-label="Doors and windows to check">
          <button className="review-close" onClick={() => setOpen(false)} aria-label="Close"><Icon name="x" size={14} /></button>
          {toCheck.length > 0 && (
            <>
              <b>{toCheck.length} to check</b>
              <p>In your plan, but detection isn't sure. Click one to see it.</p>
              <ul>{toCheck.map(item)}</ul>
            </>
          )}
          {possible.length > 0 && (
            <div className="review-more">
              <b>{possible.length} left out</b>
              <p>Probably not a door or window here, so not in your plan. Add any that are.</p>
              <ul>{possible.map(item)}</ul>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
