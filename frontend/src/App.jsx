import { useRef, useState, useEffect } from 'react'
import axios from 'axios'
import UploadPanel from './components/UploadPanel'
import SceneCanvas from './components/SceneCanvas'
import DetectionOverlay from './components/DetectionOverlay'
import DetectionStats from './components/DetectionStats'
import FloorPlanEditor from './components/FloorPlanEditor'
import Icon from './components/Icon'
import Logo from './components/Logo'
import AccountMenu from './components/AccountMenu'
import useSaver from './lib/useSaver'
import { planFile as fetchPlan, redetect, saveThumbnail } from './lib/projects'
import { carryFinishes, firstLayout } from './lib/carry'
import CadReviewPanel from '@cad/CadReviewPanel'
import { cadUrl, detectCad, inspectCad, isCadFile } from '@cad/cadApi'
import CadProgress from '@cad/CadProgress'
import './index.css'
import { API_BASE } from './config'

// Detection engine: 'ml' (CubiCasa5k model — accurate, ~5-13s/image) or
// 'classical' (OpenCV pipeline — fast, less accurate). Switch here.
const DETECT_ENGINE = 'ml'
// Read the plan's printed dimension labels (OCR) to report real-world wall
// lengths and room sizes. Adds ~10s the first time (OCR model load).
const MEASURE = true

/**
 * The studio. With accounts it is opened by Workspace, either on a saved `project` or with a new `file`;
 * without them it runs on its own and keeps nothing.
 */
export default function App({ project = null, name = null, file = null, onHome, homeLabel = 'My projects', onCreated, onRename, onAsk, onReopen, onUndo }) {
  const [uploadData,      setUploadData]      = useState(project ? { original_name: project.planName } : null)
  const [imageUrl,        setImageUrl]        = useState(project?.imageUrl ?? null)
  const [detection,       setDetection]       = useState(project?.detection ?? null)
  const [detectLoading,   setDetectLoading]   = useState(false)
  const [confirmedLayout, setConfirmedLayout] = useState(project?.version.recipe.layout?.confirmed ? { ...project.version.recipe.layout, rooms: project.version.recipe.rooms } : null)
  const [detectionError,  setDetectionError]  = useState(null)
  const [showcaseMode,    setShowcaseMode]    = useState(false)
  const [activeView,      setActiveView]      = useState(project && !project.version.recipe.layout?.confirmed ? 'editor' : '3d')
  const [detectStep,      setDetectStep]      = useState('Idle')
  const [detectStarted,   setDetectStarted]   = useState(null)   // ms timestamp while detecting
  const [detectSecs,      setDetectSecs]      = useState(0)
  const [modelsLoading,   setModelsLoading]   = useState(false)  // server still loading its AI models

  // While a detection runs: a running timer, and whether the server is still loading
  // its AI models (GET /status). The backend reports no finer stages, so none are shown.
  useEffect(() => {
    if (!detectStarted) return
    let alive = true
    const tick = setInterval(() => setDetectSecs(Math.floor((Date.now() - detectStarted) / 1000)), 500)
    const poll = async () => {
      try {
        const r = await axios.get(`${API_BASE}/status`, { timeout: 4000 })
        if (alive) setModelsLoading(r.data?.models?.state === 'loading')
      } catch { if (alive) setModelsLoading(false) }
    }
    poll()
    const statusTimer = setInterval(poll, 2000)
    return () => { alive = false; clearInterval(tick); clearInterval(statusTimer) }
  }, [detectStarted])
  const [cadFile,         setCadFile]         = useState(null)   // upload response for a .dwg/.dxf
  const [cadInspect,      setCadInspect]      = useState(null)
  const [cadLoading,      setCadLoading]      = useState(false)
  const [cadGenerating,   setCadGenerating]   = useState(false)
  const [cadError,        setCadError]        = useState(null)
  const [welcomeDrag,     setWelcomeDrag]     = useState(false)
  const uploadRef = useRef(null)

  // ── saving ──
  const planFile = useRef(null), snapshot = useRef(null)
  const earlier = project && detection === project.detection ? project.version.recipe : null   // only fits its own plan
  const [layout, setLayout] = useState(earlier?.layout ?? null)   // {walls, openings, confirmed}, image px, also while unconfirmed
  const [scene,  setScene]  = useState(earlier?.scene ?? null)
  const recipe = detection && layout && scene
    ? { layout, scene, ...(layout.confirmed && confirmedLayout?.rooms ? { rooms: confirmedLayout.rooms } : {}) } : null
  const { saved, status, problem, start, flush, hold, resume } = useSaver(project, recipe)

  function keep(found, background) {
    if (!onHome || !planFile.current) return
    start({ file: planFile.current, detection: found, background, done: onCreated, recipe: { layout: firstLayout(found), scene: scene ?? {} } })
  }

  // ── reading the same plan again ──
  const [again, setAgain] = useState('')                          // why it did not work
  const agreed = useRef(false)
  function detectAgain() {
    onAsk('detect', async () => {
      setAgain('')
      try {
        const file = planFile.current ?? await fetchPlan(project), form = new FormData()
        planFile.current = file
        form.append('file', file)
        if (isCadFile(file)) { agreed.current = true; setActiveView('cad'); setCadInspect(null); setCadError(null); setCadLoading(true); setCadFile({ filename: null }) }
        else { setActiveView('detect'); setDetectLoading(true); setDetectSecs(0); setDetectStarted(Date.now()); setDetectStep('Reading your plan again…') }
        const { data } = await axios.post(`${API_BASE}/upload`, form)
        if (isCadFile(file)) { setCadFile(data); setCadInspect(await inspectCad(data.filename)) }
        else await applyReading((await axios.post(`${API_BASE}/detect/${encodeURIComponent(data.filename)}?engine=${DETECT_ENGINE}&measure=${MEASURE}`)).data)
      } catch (e) { notAgain(e) } finally { setDetectLoading(false); setDetectStarted(null); setCadLoading(false) }
    })
  }
  function notAgain(e) {
    console.error('Detect again:', e)
    setAgain(e.message === 'plan_locked' ? 'This is a different floor plan. Start a new project for it.' : e.message === 'overtaken' ? 'This project was changed in another window. Refresh the page first.' : e.message === 'unsaved' ? 'Your latest changes are not saved yet. Try again when it says Saved.' : 'The plan could not be read again. Nothing has changed. Try again in a moment.')
    setActiveView(confirmedLayout ? '3d' : 'editor')
  }
  /** Puts a new reading in place: corrections start fresh, finishes move to the walls and rooms that are still there. */
  async function applyReading(found, background) {
    if (!found.walls?.length) throw new Error('no walls')
    const version = await hold()
    if (!version) throw new Error('unsaved')
    try {
      const fresh = firstLayout(found)
      const surfaces = carryFinishes(scene?.surfaces, { walls: layout.walls, rooms: confirmedLayout?.rooms ?? detection.rooms }, { walls: fresh.walls, rooms: found.rooms }, detection.image_size?.width)
      await redetect({ id: saved.id, version, detection: found, background, recipe: { layout: fresh, scene: { ...scene, surfaces } } })
    } catch (e) { resume(); throw e }
    onReopen(saved.id)
  }

  // a cover picture: once the model stands, and again at most every 20 s while the design changes
  const coverAt = useRef(0)
  useEffect(() => {
    if (status !== 'saved' || !saved || !confirmedLayout || activeView !== '3d') return
    const t = setTimeout(async () => {
      const picture = await snapshot.current?.()
      if (picture) { coverAt.current = Date.now(); saveThumbnail(saved.id, picture).catch((e) => console.warn('Cover picture:', e.message)) }
    }, Math.max(2500, coverAt.current + 20000 - Date.now()))
    return () => clearTimeout(t)
  }, [status, saved, confirmedLayout, activeView])

  const begun = useRef(false)                              // React starts effects twice in development
  useEffect(() => { if (file && !begun.current) { begun.current = true; uploadRef.current?.handleFile(file) } }, [])
  // 'cad' | 'detect' | 'editor' | '3d'

  async function handleCadUpload(data) {
    setUploadData(data)
    setImageUrl(null)
    setDetection(null)
    setConfirmedLayout(null)
    setDetectionError(null)
    setCadFile(data)
    setCadInspect(null)
    setCadError(null)
    setCadLoading(true)
    setActiveView('cad')
    try {
      setCadInspect(await inspectCad(data.filename))
    } catch (err) {
      setCadError(err.message)
    } finally {
      setCadLoading(false)
    }
  }

  async function handleCadGenerate(choice) {
    if (saved && !agreed.current) { onAsk('detect', () => { agreed.current = true; handleCadGenerate(choice) }); return }
    setCadGenerating(true)
    setCadError(null)
    try {
      const res = await detectCad(cadFile.filename, choice)
      if (saved) {
        const picture = await fetch(cadUrl(res.preview_url))
        if (!picture.ok) throw new Error('The drawing could not be loaded. Try again.')
        try { await applyReading(res, await picture.blob()) } catch (e) { agreed.current = false; notAgain(e) }
        return
      }
      // The page keeps its own copy of the picture: the server deletes its copy after a while.
      const picture = await fetch(cadUrl(res.preview_url)).then((r) => (r.ok ? r.blob() : null)).catch(() => null)
      setImageUrl(picture ? URL.createObjectURL(picture) : cadUrl(res.preview_url))
      setDetection(res)
      setLayout(null)
      setConfirmedLayout(null)
      setActiveView('editor')
      if (picture) keep(res, picture)
    } catch (err) {
      setCadError(err.message)
    } finally {
      setCadGenerating(false)
    }
  }

  async function handleUploadSuccess(data, localObjectUrl, original) {
    planFile.current = original
    setLayout(null)
    if (data.kind === 'cad') return handleCadUpload(data)
    setCadFile(null)
    setCadInspect(null)
    setUploadData(data)
    setImageUrl(localObjectUrl)
    setDetection(null)
    setConfirmedLayout(null)
    setDetectionError(null)
    setDetectLoading(true)
    setDetectSecs(0)
    setDetectStarted(Date.now())
    setDetectStep('Finding walls, rooms, doors and windows…')
    setActiveView('detect')

    try {
      const res = await axios.post(`${API_BASE}/detect/${encodeURIComponent(data.filename)}?engine=${DETECT_ENGINE}&measure=${MEASURE}`)
      setDetectStep('Found ' + (res.data.walls?.length ?? 0) + ' walls. Opening the editor…')
      setDetection(res.data)
      keep(res.data)

      // Auto-switch to editor once detection is done
      setActiveView('editor')
    } catch (err) {
      console.error('Detection failed:', err)
      const msg = err.response?.data?.error ?? err.response?.data?.detail ?? err.message
      setDetectionError(msg)
      setDetectStep('Error: ' + msg)
      setActiveView('detect')
    } finally {
      setDetectLoading(false)
      setDetectStarted(null)
    }
  }

  function handleConfirmLayout(layout) {
    setConfirmedLayout(layout)
    setActiveView('3d')
  }

  function openFilePicker() {
    uploadRef.current?.openPicker()
  }

  function onWelcomeDrop(e) {
    e.preventDefault()
    setWelcomeDrag(false)
    uploadRef.current?.handleFile(e.dataTransfer.files[0])
  }

  /* ── header status ── */
  const busy = detectLoading || cadLoading || cadGenerating
  const headerStatus = detectLoading
    ? 'Detecting walls and rooms…'
    : cadLoading
    ? 'Reading the drawing…'
    : cadGenerating
    ? 'Building walls from the drawing…'
    : confirmedLayout
    ? `Layout confirmed · ${confirmedLayout.walls.length} walls`
    : detection
    ? `${(layout?.walls ?? detection.walls).length} walls · review and confirm`
    : cadInspect
    ? 'Choose the floor plan to use'
    : 'No plan loaded'

  const showWelcome = !uploadData && activeView === '3d'
  const goHome = async () => { await flush(); onHome() }

  return (
    <div className={`app ${showcaseMode ? 'showcase-mode' : ''}`}>
      {/* ── Header ── */}
      <header className="header">
        <div className="header-logo">
          {onHome
            ? <>
                <button className="home-link" onClick={goHome} aria-label={`DreamSpace: back to ${homeLabel.toLowerCase()}`}><Logo /></button>
                <button className="back-link" onClick={goHome}><Icon name="arrowLeft" size={15} />{homeLabel}</button>
              </>
            : <Logo />}
          {saved && <button className="project-name" title="Rename" onClick={() => onRename?.(saved)}>{name ?? saved.name}</button>}
          {onHome && status !== 'none' && (
            <span className={`save-state ${status}`} role="status" title={problem || undefined}>
              {{ saving: 'Saving…', saved: 'Saved', error: problem, overtaken: 'Changed in another window.' }[status]}
              {status === 'overtaken' && <button onClick={() => location.reload()}>Load the latest</button>}
            </span>
          )}
        </div>

        {/* View tabs */}
        <nav className="view-toggle" aria-label="Views" style={{ visibility: showWelcome ? 'hidden' : 'visible' }}>
          {cadFile && (
            <button
              id="btn-view-cad"
              className={`view-btn ${activeView === 'cad' ? 'active' : ''}`}
              onClick={() => setActiveView('cad')}
            >
              <Icon name="drawing" size={15} /> Drawing
            </button>
          )}
          <button
            id="btn-view-detect"
            className={`view-btn ${activeView === 'detect' ? 'active' : ''}`}
            onClick={() => setActiveView('detect')}
            disabled={!imageUrl}
          >
            <Icon name="scan" size={15} /> Detection
          </button>
          <button
            id="btn-view-editor"
            className={`view-btn ${activeView === 'editor' ? 'active' : ''}`}
            onClick={() => setActiveView('editor')}
            disabled={!detection}
          >
            <Icon name="edit" size={15} /> Edit
          </button>
          <button
            id="btn-view-3d"
            className={`view-btn ${activeView === '3d' ? 'active' : ''}`}
            onClick={() => setActiveView('3d')}
          >
            <Icon name="cube" size={15} /> 3D
          </button>
        </nav>

        <div className="header-right">
          <div className="header-phase">
            <div className={`phase-dot ${busy ? 'busy' : confirmedLayout ? 'ready' : ''}`} />
            <span>{headerStatus}</span>
          </div>
          {confirmedLayout && (
            <button
              id="btn-showcase"
              className="btn btn-dark btn-sm"
              onClick={() => {
                setActiveView('3d')
                setShowcaseMode(true)
              }}
            >
              <Icon name="present" size={14} /> Present
            </button>
          )}
          <AccountMenu onProjects={onHome && goHome} label={homeLabel} />
        </div>
      </header>

      {/* ── Main ── */}
      <main className={`main ${showWelcome ? 'no-sidebar' : ''}`}>
        <aside className="sidebar">
          <UploadPanel
            ref={uploadRef}
            onUploadSuccess={handleUploadSuccess}
            currentStep={confirmedLayout ? 3 : detection ? 2 : imageUrl || cadFile ? 1 : 0}
            detectionError={again || detectionError}
            opened={project}
            locked={!!saved}
            onDetectAgain={busy ? undefined : detectAgain}
            onUndo={project?.canUndo && !busy ? () => onAsk('undo', async () => { if (await hold()) onUndo(saved.id, resume); else notAgain(new Error('unsaved')) }) : undefined}
          />
          <DetectionStats detection={detection} loading={detectLoading} />
        </aside>

        <section className="canvas-area" aria-label="Preview">

          {/* ── CAD review: pick plan, confirm layers/units ── */}
          <div className="view-pane" style={{ display: activeView === 'cad' ? 'flex' : 'none', flexDirection: 'column' }}>
            {cadLoading && <CadProgress filename={cadFile?.filename} />}
            {!cadLoading && cadInspect && (
              <CadReviewPanel
                key={cadInspect.session_id}
                inspect={cadInspect}
                generating={cadGenerating}
                error={cadError}
                locked={saved ? detection?.stats?.cluster_id : undefined}
                onGenerate={handleCadGenerate}
                onCancel={() => { agreed.current = false; setCadFile(null); setCadInspect(null); setActiveView(saved && !confirmedLayout ? 'editor' : '3d') }}
              />
            )}
            {!cadLoading && !cadInspect && cadError && (
              <div className="panel-card error" style={{ margin: 'auto', maxWidth: 520 }}>
                <b>We couldn't read this CAD file.</b><br />{cadError}
              </div>
            )}
          </div>

          {/* ── Detection view: read-only overlay ── */}
          <div className="view-pane" style={{ display: activeView === 'detect' ? 'flex' : 'none', alignItems: 'center', justifyContent: 'center' }}>
            {imageUrl ? (
              <DetectionOverlay imageUrl={imageUrl} detection={detection} />
            ) : (
              <div className="canvas-empty-state">
                <span className="canvas-empty-icon"><Icon name="scan" size={24} /></span>
                <div className="canvas-empty-title">Nothing to show yet</div>
                <div className="canvas-empty-sub">Upload a floor plan and the detected walls, rooms and openings appear here.</div>
              </div>
            )}
            {detectLoading && (
              <div className="busy-overlay">
                <div className="busy-card">
                  <div className="spinner spinner-lg" />
                  <div className="busy-title">
                    {modelsLoading && !detectStep.startsWith('Found')
                      ? 'Loading the AI models (only after the server has just started)…'
                      : detectStep}
                  </div>
                  <div className="busy-sub">
                    {Math.floor(detectSecs / 60)}:{String(detectSecs % 60).padStart(2, '0')} · usually under a minute
                  </div>
                </div>
              </div>
            )}
          </div>

          {/* ── Editor view: interactive Konva canvas ── */}
          <div className="view-pane" style={{ display: activeView === 'editor' ? 'flex' : 'none', flexDirection: 'column' }}>
            {detection ? (
              <FloorPlanEditor
                imageUrl={imageUrl}
                detection={detection}
                planSource={detection.preview_url ?? uploadData?.filename}
                onConfirm={handleConfirmLayout}
                saved={earlier?.layout}
                onEdit={setLayout}
              />
            ) : (
              <div className="canvas-empty-state" style={{ margin: 'auto' }}>
                <span className="canvas-empty-icon"><Icon name="edit" size={24} /></span>
                <div className="canvas-empty-title">The editor opens after detection</div>
                <div className="canvas-empty-sub">Upload a floor plan first. You can then fix walls before building the 3D model.</div>
              </div>
            )}
          </div>

          {/* ── 3D scene view ── */}
          <div className="view-pane" style={{ display: activeView === '3d' ? 'block' : 'none' }}>
            <SceneCanvas
              uploadData={uploadData}
              detection={detection}
              confirmedLayout={confirmedLayout}
              showcaseMode={showcaseMode}
              setShowcaseMode={setShowcaseMode}
              saved={earlier?.scene}
              onScene={setScene}
              snapshot={onHome ? snapshot : undefined}
            />
          </div>

          {/* ── First-run welcome ── */}
          {showWelcome && (
            <div
              className={`welcome ${welcomeDrag ? 'dragging' : ''}`}
              onDragOver={(e) => { e.preventDefault(); setWelcomeDrag(true) }}
              onDragLeave={() => setWelcomeDrag(false)}
              onDrop={onWelcomeDrop}
            >
              <div className="welcome-card">
                <img src="/logo.svg" alt="DreamSpace AI" width="210" className="welcome-mark" />
                <div className="welcome-eyebrow">AI interior design</div>
                <h1 className="welcome-title">Turn a floor plan into a space your clients can walk through</h1>
                <p className="welcome-sub">
                  Upload a plan image or an AutoCAD drawing. DreamSpace finds the walls, rooms, doors and
                  windows, lets you correct them, and builds a 3D model you can finish with real materials.
                </p>
                <div className="welcome-steps">
                  <div className="welcome-step"><Icon name="upload" size={18} /><b>Upload</b>JPG, PNG or AutoCAD DWG/DXF</div>
                  <div className="welcome-step"><Icon name="edit" size={18} /><b>Review</b>Check and fix the detected walls</div>
                  <div className="welcome-step"><Icon name="cube" size={18} /><b>Explore</b>Apply materials and walk through</div>
                </div>
                <div className="welcome-actions">
                  <button className="btn btn-primary" onClick={openFilePicker}>
                    <Icon name="upload" size={15} /> Upload floor plan
                  </button>
                  <span className="welcome-note">or drag and drop it anywhere on this page</span>
                </div>
              </div>
            </div>
          )}

          {/* Status pill after confirmation */}
          {confirmedLayout && activeView === '3d' && !showcaseMode && (
            <div className="canvas-badge" style={{ top: 'auto', bottom: 16, right: 'auto', left: 16, zIndex: 10 }}>
              <div className="canvas-badge-dot" />
              {confirmedLayout.walls.length} walls · {confirmedLayout.openings?.length ?? 0} openings
            </div>
          )}
        </section>
      </main>
    </div>
  )
}
