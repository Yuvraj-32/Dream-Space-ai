import { useEffect, useMemo, useRef, useState } from 'react'
import Icon from './Icon'
import { API_BASE } from '../config'
import { checkPayload, priceText, suggestionsFrom } from './claudeSuggestions'

/**
 * "Check with Claude": an optional, paid second opinion on the doors and windows.
 * Renders nothing unless the server has it switched on (backend/claude_check.py).
 * Asks before every send, and only ever suggests: the designer applies or ignores.
 *
 * getPlan() returns the current plan in image pixels: { walls, openings }.
 * `openings` are the editor's own, in canvas pixels (0..canvasWidth).
 */
export default function ClaudeCheck({ source, openings, getPlan, canvasWidth, disabled, onSelect, onRetype, onRemove }) {
  const [info, setInfo] = useState(null)
  const [stage, setStage] = useState('idle')        // idle | ask | busy | done | error
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [ignored, setIgnored] = useState(() => new Set())
  const [side, setSide] = useState('right')
  const request = useRef(null)

  useEffect(() => {
    const ctl = new AbortController()
    fetch(`${API_BASE}/claude-check/status`, { signal: ctl.signal })
      .then(r => (r.ok ? r.json() : null)).then(setInfo).catch(() => {})
    return () => { ctl.abort(); request.current?.abort() }
  }, [])

  // `openings` is here so the list is worked out again after every edit.
  const view = useMemo(
    () => (result ? suggestionsFrom(result.verdicts, getPlan().openings, ignored) : null),
    [result, openings, ignored])  // eslint-disable-line react-hooks/exhaustive-deps

  if (!info?.enabled) return null

  const total = openings.length
  const count = Math.min(total, info.max_openings)
  const price = priceText(info.estimate, count)

  async function send() {
    const plan = getPlan()
    const ctl = new AbortController()
    request.current = ctl
    setStage('busy')
    setIgnored(new Set())
    try {
      const res = await fetch(`${API_BASE}/claude-check`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, signal: ctl.signal,
        body: JSON.stringify({ source, openings: checkPayload(plan.openings, plan.walls) }),
      })
      const data = await res.json().catch(() => ({}))
      if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : `The check failed (${res.status}).`)
      setResult(data)
      setStage('done')
    } catch (err) {
      if (err.name === 'AbortError') return
      setError(err instanceof TypeError ? 'Could not reach the DreamSpace server.' : err.message)
      setStage('error')
    }
  }

  // Select an item on the plan, and move the panel off it if it would cover it.
  function show(id) {
    const o = openings.find(v => v.id === id)
    if (o) setSide(o.x > canvasWidth / 2 ? 'left' : 'right')
    onSelect(id)
  }

  return (
    <div className="review-box">
      <button
        id="btn-claude-check"
        className={`tool-btn ${stage !== 'idle' ? 'active' : ''}`}
        onClick={() => setStage(stage === 'idle' ? (result ? 'done' : 'ask') : stage === 'busy' ? 'busy' : 'idle')}
        disabled={disabled || !source || total === 0}
        title="Ask Claude for a second opinion on the doors and windows"
      >
        <Icon name="sparkles" size={14} /> Check with Claude
      </button>

      {stage !== 'idle' && !disabled && (
        <div className={`review-panel ${side}`} role="dialog" aria-label="Check with Claude">
          {stage !== 'busy' && (
            <button className="review-close" onClick={() => setStage('idle')} aria-label="Close"><Icon name="x" size={14} /></button>
          )}

          {stage === 'ask' && (
            <>
              <b>Send {count} close-ups to Claude?</b>
              <p>
                Small pictures of the plan around {count === 1 ? 'the door or window' : `${count} doors and windows`} go
                to Anthropic, an outside company. The full plan and the file name are not sent.
              </p>
              {total > count && <p>This plan has {total}. Only the first {count} will be checked.</p>}
              <p>This is a paid service{price ? <>: <b>{price}</b> (rough estimate)</> : ''}. Nothing in your plan changes until you apply a suggestion.</p>
              <div className="review-actions">
                <button className="btn btn-sm" onClick={() => setStage('idle')}>Cancel</button>
                <button id="btn-claude-send" className="btn btn-primary btn-sm" onClick={send}>Send and check</button>
              </div>
            </>
          )}

          {stage === 'busy' && (
            <div className="review-busy"><div className="spinner" /> Claude is looking at {count} doors and windows…</div>
          )}

          {stage === 'error' && (
            <>
              <b>The check didn't finish</b>
              <p>{error}</p>
              <div className="review-actions"><button className="btn btn-sm" onClick={() => setStage('ask')}>Try again</button></div>
            </>
          )}

          {stage === 'done' && view && (
            <>
              <b>{view.suggestions.length === 0 ? 'Nothing to review' : `${view.suggestions.length} to review`}</b>
              <p>
                Claude agrees with {view.agreed} of {result.asked}.
                {result.unanswered > 0 && ` ${result.unanswered} got no answer.`}
                {result.left_out > 0 && ` ${result.left_out} were not checked.`}
                {view.stale > 0 && ` ${view.stale} moved since the check.`}
                {result.usd != null && ` Cost: $${result.usd < 0.01 ? result.usd.toFixed(4) : result.usd.toFixed(2)}.`}
              </p>
              <ul>
                {view.suggestions.map(s => (
                  <li key={s.id}>
                    <button className="review-item" onClick={() => show(s.id)} title="Show it on the plan">
                      <Icon name={s.now} size={14} />
                      <span>{s.text}<small>{s.reason}{s.action ? ` (${s.certainty} certainty)` : ''}</small></span>
                    </button>
                    <div className="review-actions">
                      <button className="btn btn-ghost btn-sm" onClick={() => setIgnored(prev => new Set(prev).add(String(s.id)))}>Ignore</button>
                      {s.action === 'retype' && <button className="btn btn-sm" onClick={() => { onSelect(s.id); onRetype(s.id, s.to) }}>Make it a {s.to}</button>}
                      {s.action === 'remove' && <button className="btn btn-sm" onClick={() => onRemove(s.id)}>Remove</button>}
                    </div>
                  </li>
                ))}
              </ul>
              <div className="review-actions"><button className="btn btn-ghost btn-sm" onClick={() => setStage('ask')}>Check again</button></div>
            </>
          )}
        </div>
      )}
    </div>
  )
}
