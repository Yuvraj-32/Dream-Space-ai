import { useCallback, useEffect, useRef, useState } from 'react'
import { createProject, designText, saveVersion, stable } from './projects'

const WAIT = 1200
const explain = (e) => (e.message === 'project_limit_reached' ? 'Not saved: all your projects are in use.'
  : navigator.onLine === false ? 'You are offline. We will save when you are back.' : 'Could not save. Trying again soon.')

/**
 * Keeps a project saved. `recipe` is the design as it is now (null until there is one).
 * status: 'none' | 'saving' | 'saved' | 'error' | 'overtaken'
 */
export default function useSaver(project, recipe) {
  const [saved, setSaved] = useState(project ? { id: project.id, name: project.name } : null)
  const [status, setStatus] = useState(project ? 'saved' : 'none'), [problem, setProblem] = useState('')
  const r = useRef({ version: project?.version, last: project ? designText(project.version.recipe) : null, now: recipe, tried: new Set(), busy: false, timer: 0, tries: 0, stop: false })
  r.current.now = recipe

  const flush = useCallback(async () => {
    const s = r.current
    clearTimeout(s.timer)
    if (s.busy || s.stop || !s.version || !s.now) return
    const text = stable(s.now)
    if (text === s.last) { setStatus('saved'); return }
    s.busy = true; setStatus('saving'); s.tried.add(text)
    try {
      const at = await saveVersion(s.version.id, s.now, s.version.updated_at, s.tried)
      if (!at) { s.stop = true; setStatus('overtaken'); return }
      s.version = { ...s.version, updated_at: at }; s.last = text; s.tries = 0; s.tried.clear(); setProblem('')
      setStatus('saved')
    } catch (e) {
      console.error('Saving:', e)
      setProblem(explain(e)); setStatus('error')
      s.timer = setTimeout(flush, Math.min(60000, 3000 * 2 ** s.tries++))
      return
    } finally { s.busy = false }
    if (stable(s.now) !== s.last) s.timer = setTimeout(flush, WAIT)          // changed while saving
  }, [])

  const text = recipe ? stable(recipe) : null
  useEffect(() => {
    const s = r.current
    if (!s.version || s.stop || !text || text === s.last) return
    setStatus('saving')
    clearTimeout(s.timer); s.timer = setTimeout(flush, WAIT)
  }, [text, flush])

  useEffect(() => {
    const s = r.current
    const dirty = () => s.version && !s.stop && s.now && stable(s.now) !== s.last
    const leaving = (e) => { if (dirty() || s.busy) { flush(); e.preventDefault() } }
    addEventListener('beforeunload', leaving); addEventListener('online', flush)
    return () => { removeEventListener('beforeunload', leaving); removeEventListener('online', flush); clearTimeout(s.timer); if (dirty()) flush() }
  }, [flush])

  /** Called when a new plan has been read: makes its project. */
  const start = useCallback(async (plan) => {
    const s = r.current
    if (s.version || s.stop) return
    if (s.busy) { s.timer = setTimeout(() => start(plan), WAIT); return }
    clearTimeout(s.timer)
    s.busy = true; setStatus('saving'); setProblem('')
    plan.id ??= crypto.randomUUID()                                           // the same one on every try
    try {
      const first = s.now ?? plan.recipe                                     // includes edits made since the plan was read
      const p = await createProject({ ...plan, recipe: first })
      s.version = p.version; s.last = stable(first); s.tries = 0; setSaved({ id: p.id, name: p.name }); setStatus('saved')
      plan.done?.(p)
    } catch (e) {
      console.error('Saving:', e)
      setProblem(explain(e)); setStatus('error')
      if (e.message !== 'project_limit_reached') s.timer = setTimeout(() => start(plan), Math.min(60000, 3000 * 2 ** s.tries++))
      return
    } finally { s.busy = false }
    s.timer = setTimeout(flush, WAIT)
  }, [flush])

  /** Saves what is open and then holds still, so the plan can be read again on top of it. Returns the saved version, or null if it cannot be saved now. */
  const hold = useCallback(async () => {
    const s = r.current
    for (let n = 0; n < 3; n++) {
      while (s.busy) await new Promise((go) => setTimeout(go, 100))
      if (s.stop || !s.version || (s.now && stable(s.now) === s.last)) break
      await flush()
    }
    if (s.stop || !s.version || (s.now && stable(s.now) !== s.last)) return null
    s.stop = true; clearTimeout(s.timer)
    return s.version
  }, [flush])
  const resume = useCallback(() => { r.current.stop = false }, [])

  return { saved, status, problem, start, flush, hold, resume }
}
