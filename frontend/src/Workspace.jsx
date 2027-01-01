import { useCallback, useEffect, useRef, useState } from 'react'
import App from './App'
import AccountMenu from './components/AccountMenu'
import { LogoMark } from './components/Logo'
import { ACCEPT } from './components/UploadPanel'
import { BIN_DAYS, binProject, listProjects, myPlaces, openProject, renameProject, restoreProject, undoRedetect } from './lib/projects'
import './workspace.css'

const ago = (t) => {
  const m = Math.round((Date.now() - new Date(t)) / 60000)
  if (m < 1) return 'just now'
  if (m < 60) return m === 1 ? '1 minute ago' : `${m} minutes ago`
  const h = Math.round(m / 60)
  if (h < 24) return h === 1 ? '1 hour ago' : `${h} hours ago`
  return `on ${new Date(t).toLocaleDateString(undefined, { day: 'numeric', month: 'long' })}`
}
const daysLeft = (p) => Math.max(1, Math.ceil(BIN_DAYS - (Date.now() - new Date(p.deleted_at)) / 864e5))
const wanted = () => /^#p\/([0-9a-f-]{36})$/.exec(location.hash)?.[1]

const several = (n) => `${n} project${n === 1 ? '' : 's'}`

/** What a logged-in designer sees: their projects, or the place to bring in a first plan. The studio opens from here. */
export default function Workspace() {
  const [projects, setProjects] = useState(null), [places, setPlaces] = useState({ limit: 1, used: 0, mistakes_left: 0 }), [studio, setStudio] = useState(null)   // studio: { key, project? , file? }
  const [problem, setProblem] = useState(''), [busy, setBusy] = useState('')
  const [ask, setAsk] = useState(null)                                                     // { kind, project, file? }
  const picker = useRef(null)

  const refresh = useCallback(async () => {
    try { const [all, most] = await Promise.all([listProjects(), myPlaces()]); setPlaces(most); setProjects(all); return all } catch (e) { console.error(e); setProblem('We could not load your projects. Check your internet connection and try again.'); return [] }
  }, [])

  const open = useCallback(async (id) => {
    setBusy('Opening your project…'); setProblem('')
    try { const project = await openProject(id); setStudio({ key: `${id} ${Date.now()}`, project }); history.replaceState(null, '', `#p/${id}`) }
    catch (e) { console.error(e); setProblem(e.message?.startsWith('This project') ? e.message : 'We could not open this project. Try again in a moment.'); history.replaceState(null, '', location.pathname) }
    setBusy('')
  }, [])

  useEffect(() => { refresh().then((all) => { const id = wanted(); if (id && all.some((p) => p.id === id && !p.deleted_at)) open(id) }) }, [refresh, open])

  const home = useCallback(() => { setStudio(null); history.replaceState(null, '', location.pathname); refresh() }, [refresh])
  const begin = (file) => { if (file && places.used < places.limit) { setProblem(''); setStudio({ key: `new-${Date.now()}`, file }) } }

  async function act(work, after) {
    setBusy('One moment…'); setAsk(null); setProblem('')
    try { await work(); await after?.() } catch (e) {
      console.error(e)
      setProblem(e.message === 'project_limit_reached' ? `All your projects are in use (${places.limit} of ${places.limit}).` : 'That did not work. Try again in a moment.')
    }
    setBusy('')
  }

  const dialog = ask && (
    <Ask key={ask.kind} {...ask} places={places} onClose={() => setAsk(null)}
      onRename={(name) => act(() => renameProject(ask.project.id, name), () => {
        setStudio((s) => (s ? { ...s, name } : s)); return refresh()
      })}
      onRun={() => { const { run } = ask; setAsk(null); run() }}
      onDelete={() => act(() => binProject(ask.project.id), home)} />
  )

  const active = projects?.filter((p) => !p.deleted_at) ?? [], binned = projects?.filter((p) => p.deleted_at) ?? []
  const room = places.used < places.limit, pick = () => picker.current.click()

  if (studio) {
    return (
      <>
        <App key={studio.key} project={studio.project} name={studio.name} file={studio.file} onHome={home}
          homeLabel={places.limit === 1 && active.length < 2 ? 'My project' : 'My projects'}
          onCreated={(p) => { history.replaceState(null, '', `#p/${p.id}`); setStudio((s) => ({ ...s, name: p.name })); refresh() }}
          onRename={(project) => setAsk({ kind: 'rename', project: { ...project, name: studio.name ?? project.name } })}
          onAsk={(kind, run) => setAsk({ kind, project: {}, run })} onReopen={open}
          onUndo={async (id, resume) => {
            setBusy('Bringing back your earlier version…')
            try { await undoRedetect(id); await open(id) } catch (e) { console.error(e); resume(); setBusy('') }
          }} />
        {dialog}
        {busy && <div className="ws ws-wait" role="status">{busy}</div>}
      </>
    )
  }

  return (
    <div className="ws">
      <header><a className="ws-brand" href="/"><img src="/logo-picture.svg" alt="" width="102" height="56" /><span>DreamSpace <b>AI</b></span></a><AccountMenu /></header>
      {problem && <p className="ws-problem" role="alert">{problem} {!projects && <button onClick={() => { setProblem(''); refresh() }}>Try again</button>}</p>}
      {busy || (!projects && !problem) ? <p className="ws-loading" role="status">{busy || 'Loading your projects…'}</p>
        : active.length > 1 ? <Many projects={active} places={places} onOpen={open} onAsk={(kind, project) => setAsk({ kind, project })} onNew={pick} />
        : active.length ? <Mine project={active[0]} places={places} room={room} onOpen={() => open(active[0].id)} onAsk={(kind) => setAsk({ kind, project: active[0] })} onPick={pick} />
        : projects && (room ? <First onFile={begin} onPick={pick} places={places} /> : <AllUsed places={places} />)}
      {!busy && binned.length > 0 && (
        <section className="ws-bin">
          <h2>Deleted projects</h2>
          <ul>{binned.map((p) => (
            <li key={p.id}><span><b>{p.name}</b>{daysLeft(p) === 1 ? 'Last day to bring it back' : `${daysLeft(p)} days left to bring it back`}</span>
              <button disabled={!!p.freed_at && !room} onClick={() => act(() => restoreProject(p.id), refresh)}>Bring back</button></li>))}</ul>
        </section>
      )}
      <input ref={picker} type="file" accept={ACCEPT} hidden onChange={(e) => {
        const file = e.target.files[0]; e.target.value = ''
        begin(file)
      }} />
      {dialog}
    </div>
  )
}

const MORE = <a href="mailto:dreamspaceai03@gmail.com?subject=More%20projects">Write to us</a>

function AllUsed({ places }) {
  return (
    <main className="ws-used">
      <h1>{places.limit === 1 ? 'Your project is used' : 'All your projects are used'}</h1>
      <p>Each project is for one floor plan, and it stays counted after you delete it. {MORE} if you need more.</p>
    </main>
  )
}

function First({ onFile, onPick, places }) {
  const [over, setOver] = useState(false)
  useEffect(() => {
    const drag = (e) => { e.preventDefault(); setOver(true) }, out = (e) => { if (!e.relatedTarget) setOver(false) }
    const drop = (e) => { e.preventDefault(); setOver(false); onFile(e.dataTransfer.files[0]) }
    addEventListener('dragover', drag); addEventListener('dragleave', out); addEventListener('drop', drop)
    return () => { removeEventListener('dragover', drag); removeEventListener('dragleave', out); removeEventListener('drop', drop) }
  }, [onFile])
  return (
    <main className="ws-first">
      <div>
        <h1>Bring in your plan</h1>
        <p>Drop the file anywhere on this page, or choose it from your computer.</p>
        <button className="ws-btn" onClick={onPick}>Choose a plan</button>
        <small>JPG, PNG, WebP, BMP, TIFF, DWG or DXF</small>
        <small>{places.limit - places.used === 1 ? 'You have 1 project left.' : `You have ${places.limit - places.used} projects left.`} Each one is for a single floor plan, which cannot be swapped later.</small>
      </div>
      {over && <div className="ws-drop">Let go to open this plan</div>}
    </main>
  )
}

const about = (p) => `${p.stats?.rooms_detected ? `${several(p.stats.rooms_detected).replace('project', 'room')}. ` : ''}Edited ${ago(p.edited)}.`

function Cover({ project, onOpen, mark = 60 }) {
  return (
    <button className={`ws-cover ${project.cover ? '' : 'bare'}`} onClick={onOpen} aria-label={`Open ${project.name}`}>
      {project.cover ? <img src={project.cover} alt="" /> : <LogoMark size={mark} title="" />}
    </button>
  )
}

function Many({ projects, places, onOpen, onAsk, onNew }) {
  const full = places.used >= places.limit
  return (
    <main className="ws-many">
      <div className="ws-top">
        <h1>My projects</h1>
        <button className="ws-btn" disabled={full} onClick={onNew}>New project</button>
      </div>
      <p className="ws-full">{places.used} of {places.limit} projects used. {full && <>{MORE} if you need more.</>}</p>
      <ul>{[...projects].sort((a, b) => (a.edited < b.edited ? 1 : -1)).map((p) => (
        <li key={p.id}>
          <Cover project={p} onOpen={() => onOpen(p.id)} />
          <h2>{p.name}</h2>
          <p>{about(p)}</p>
          <p className="ws-quiet"><button onClick={() => onAsk('rename', p)}>Rename</button><button onClick={() => onAsk('delete', p)}>Delete</button></p>
        </li>))}</ul>
    </main>
  )
}

function Mine({ project, places, room, onOpen, onAsk, onPick }) {
  return (
    <main className="ws-mine">
      <Cover project={project} onOpen={onOpen} mark={90} />
      <div>
        <h1>{project.name}</h1>
        <p>{about(project)}</p>
        <p>{places.used} of {places.limit} projects used. {!room && <>{MORE} if you need more.</>}</p>
        {!project.cover && <p>Confirm the layout and open the 3D view to give this project a picture.</p>}
        <div className="ws-do"><button className="ws-btn" onClick={onOpen}>Open project</button>{room && <button className="ws-btn line" onClick={onPick}>New project</button>}</div>
        <p className="ws-quiet"><button onClick={() => onAsk('rename')}>Rename</button><button onClick={() => onAsk('delete')}>Delete</button></p>
      </div>
    </main>
  )
}

function Ask({ kind, project, places, onClose, onRename, onRun, onDelete }) {
  const ref = useRef(null), [name, setName] = useState(project.name || '')
  const mistake = places.mistakes_left > 0 && Date.now() - new Date(project.created_at) < 36e5          // the database decides; this is what it will say
  useEffect(() => { ref.current.showModal() }, [])
  const text = {
    rename: ['Rename project', null, 'Cancel', 'Save name', () => name.trim() && onRename(name.trim())],
    detect: ['Detect this plan again?', 'DreamSpace reads the same plan from the start, so your corrections to walls, doors and windows are replaced. Finishes stay where the walls match. You can bring your earlier version back afterwards.', 'Cancel', 'Detect again', onRun],
    undo: ['Bring back your earlier version?', 'You get back the walls, doors and windows from before the plan was detected again. Everything you changed since then is lost.', 'Cancel', 'Bring it back', onRun],
    delete: [`Delete ${project.name}?`, mistake
      ? `You added it less than an hour ago, so you get this project back for another floor plan. You can do this ${places.mistakes_left === 1 ? 'once more' : `${places.mistakes_left} more times`} this month.`
      : `It still counts as ${places.limit === 1 ? 'your 1 project' : `one of your ${places.limit} projects`}, so deleting it does not make room for another floor plan. You can bring it back for ${BIN_DAYS} days.`, 'Keep it', 'Delete project', onDelete],
  }[kind]
  return (
    <dialog ref={ref} className="ws-dialog" onClose={onClose} onClick={(e) => { if (e.target === ref.current) onClose() }}>
      <form onSubmit={(e) => { e.preventDefault(); text[4]() }}>
        <h2>{text[0]}</h2>
        {text[1] && <p>{text[1]}</p>}
        {kind === 'rename' && <label>Project name<input value={name} maxLength={120} autoFocus onChange={(e) => setName(e.target.value)} /></label>}
        <div className="ws-foot"><button type="button" className="ws-plain" onClick={onClose}>{text[2]}</button><button className="ws-btn" disabled={kind === 'rename' && !name.trim()}>{text[3]}</button></div>
      </form>
    </dialog>
  )
}
