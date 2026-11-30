import { useState, useEffect } from 'react'
import axios from 'axios'
import UploadPanel from './components/UploadPanel'
import SceneCanvas from './components/SceneCanvas'
import DetectionOverlay from './components/DetectionOverlay'
import DetectionStats from './components/DetectionStats'
import FloorPlanEditor from './components/FloorPlanEditor'
import CadReviewPanel from '@cad/CadReviewPanel'
import { cadUrl, detectCad, inspectCad } from '@cad/cadApi'
import CadProgress from '@cad/CadProgress'
import './index.css'
import { API_BASE } from './config'

// Detection engine: 'ml' (CubiCasa5k model — accurate, ~5-13s/image) or
// 'classical' (OpenCV pipeline — fast, less accurate). Switch here.
const DETECT_ENGINE = 'ml'
// Read the plan's printed dimension labels (OCR) to report real-world wall
// lengths and room sizes. Adds ~10s the first time (OCR model load).
const MEASURE = true

export default function App() {
  const [uploadData,      setUploadData]      = useState(null)
  const [imageUrl,        setImageUrl]        = useState(null)
  const [detection,       setDetection]       = useState(null)
  const [detectLoading,   setDetectLoading]   = useState(false)
  const [confirmedLayout, setConfirmedLayout] = useState(null)
  const [detectionError,  setDetectionError]  = useState(null)
  const [showcaseMode,    setShowcaseMode]    = useState(false)
  const [activeView,      setActiveView]      = useState('3d')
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
  // 'detect' | 'editor' | '3d'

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
    setCadGenerating(true)
    setCadError(null)
    try {
      const res = await detectCad(cadFile.filename, choice)
      setImageUrl(cadUrl(res.preview_url))
      setDetection(res)
      setActiveView('editor')
    } catch (err) {
      setCadError(err.message)
    } finally {
      setCadGenerating(false)
    }
  }

  async function handleUploadSuccess(data, localObjectUrl) {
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
    setDetectStep('Finding walls, doors, windows and rooms…')
    setActiveView('detect')

    try {
      const res = await axios.post(`${API_BASE}/detect/${encodeURIComponent(data.filename)}?engine=${DETECT_ENGINE}&measure=${MEASURE}`)

      setDetectStep('Found ' + (res.data.walls?.length ?? 0) + ' walls. Opening the editor…')
      setDetection(res.data)
      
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
    setActiveView('3d')  // jump to 3D preview — Phase 3 will use this layout
  }

  /* ── header status text ── */
  const headerStatus = detectLoading
    ? 'Detecting walls, doors and rooms…'
    : confirmedLayout
    ? `Layout confirmed · ${confirmedLayout.walls.length} walls locked`
    : detection
    ? `${detection.walls.length} walls detected · Edit and confirm`
    : 'Upload a floor plan to start'

  /* ── header badge phase ── */
  const headerPhase = confirmedLayout ? 'Phase 3 Ready' : detection ? 'Phase 2' : 'Phase 1'

  return (
    <div className={`app ${showcaseMode ? 'showcase-mode' : ''}`}>
      {/* ── Header ── */}
      <header className="header">
        <div className="header-logo">
          <div className="header-logo-icon">🏠</div>
          <span className="header-logo-text">DreamSpace AI</span>
          <span className="header-badge">{headerPhase}</span>
        </div>

        {/* View toggle — only show relevant tabs */}
        <div className="view-toggle">
          {cadFile && (
            <button
              id="btn-view-cad"
              className={`view-btn ${activeView === 'cad' ? 'active' : ''}`}
              onClick={() => setActiveView('cad')}
            >
              📐 CAD
            </button>
          )}
          <button
            id="btn-view-detect"
            className={`view-btn ${activeView === 'detect' ? 'active' : ''}`}
            onClick={() => setActiveView('detect')}
            disabled={!imageUrl}
          >
            🔍 Detect
          </button>
          <button
            id="btn-view-editor"
            className={`view-btn ${activeView === 'editor' ? 'active' : ''}`}
            onClick={() => setActiveView('editor')}
            disabled={!detection}
          >
            ✏️ Editor
          </button>
          <button
            id="btn-view-3d"
            className={`view-btn ${activeView === '3d' ? 'active' : ''}`}
            onClick={() => setActiveView('3d')}
          >
            🧊 3D
          </button>
          {confirmedLayout && (
            <button
              id="btn-showcase"
              className="view-btn"
              style={{
                background: 'linear-gradient(135deg, var(--teal), var(--accent))',
                color: '#fff',
                marginLeft: 4,
                boxShadow: '0 2px 8px var(--accent-glow)'
              }}
              onClick={() => {
                setActiveView('3d')
                setShowcaseMode(true)
              }}
            >
              ✨ Showcase
            </button>
          )}
        </div>

        <div className="header-phase">
          <div className="phase-dot" />
          <span>{headerStatus}</span>
        </div>
      </header>

      {/* ── Main ── */}
      <main className="main">
        {/* Sidebar */}
        <aside className="sidebar">
          <UploadPanel 
            onUploadSuccess={handleUploadSuccess} 
            currentStep={confirmedLayout ? 3 : detection ? 2 : imageUrl ? 1 : 0}
            detectionError={detectionError}
          />
          <DetectionStats detection={detection} loading={detectLoading} />
        </aside>

        {/* Canvas area */}
        <section className="canvas-area" aria-label="Preview">

          {/* ── CAD review: pick plan, confirm layers/units ── */}
          <div style={{
            position: 'absolute', inset: 0,
            display: activeView === 'cad' ? 'flex' : 'none',
            flexDirection: 'column', background: 'var(--bg-deep)',
          }}>
            {cadLoading && <CadProgress filename={cadFile?.filename} />}
            {!cadLoading && cadInspect && (
              <CadReviewPanel
                key={cadInspect.session_id}
                inspect={cadInspect}
                generating={cadGenerating}
                error={cadError}
                onGenerate={handleCadGenerate}
                onCancel={() => { setCadFile(null); setCadInspect(null); setActiveView('3d') }}
              />
            )}
            {!cadLoading && !cadInspect && cadError && (
              <div style={{ margin: 'auto', maxWidth: 520, padding: 20, color: '#ffb4b4', fontSize: 14, lineHeight: 1.5 }}>
                <b>Couldn't read this CAD file.</b><br />{cadError}
              </div>
            )}
          </div>

          {/* ── Detect view: read-only SVG overlay ── */}
          <div style={{
            position: 'absolute', inset: 0,
            display: activeView === 'detect' ? 'flex' : 'none',
            alignItems: 'center', justifyContent: 'center',
            background: 'var(--bg-deep)',
          }}>
            {imageUrl ? (
              <DetectionOverlay imageUrl={imageUrl} detection={detection} />
            ) : (
              <div className="canvas-empty-state">
                <span className="canvas-empty-icon">🔍</span>
                <div className="canvas-empty-title">Detection View</div>
                <div className="canvas-empty-sub">Upload a floor plan to run CV detection</div>
              </div>
            )}
            {detectLoading && (
              <div style={{
                position: 'absolute', inset: 0,
                background: 'rgba(10,12,20,0.85)',
                display: 'flex', flexDirection: 'column',
                alignItems: 'center', justifyContent: 'center', gap: 16,
              }}>
                <div className="spinner" style={{ width: 40, height: 40, borderWidth: 3 }} />
                <div style={{ color: 'var(--text-secondary)', fontSize: 14, fontWeight: 600, textAlign: 'center', padding: '0 20px' }}>
                  {modelsLoading && !detectStep.startsWith('Found')
                    ? 'Loading the AI models (only after the server has just started)…'
                    : detectStep}
                </div>
                <div style={{ color: 'var(--text-muted)', fontSize: 12, textAlign: 'center' }}>
                  {Math.floor(detectSecs / 60)}:{String(detectSecs % 60).padStart(2, '0')} · usually under a minute
                </div>
              </div>
            )}
          </div>

          {/* ── Editor view: interactive Konva canvas ── */}
          <div style={{
            position: 'absolute', inset: 0,
            display: activeView === 'editor' ? 'flex' : 'none',
            flexDirection: 'column',
          }}>
            {detection ? (
              <FloorPlanEditor
                imageUrl={imageUrl}
                detection={detection}
                onConfirm={handleConfirmLayout}
              />
            ) : (
              <div className="canvas-empty-state" style={{ margin: 'auto' }}>
                <span className="canvas-empty-icon">✏️</span>
                <div className="canvas-empty-title">2D Editor</div>
                <div className="canvas-empty-sub">Run detection first to open the editor</div>
              </div>
            )}
          </div>

          {/* ── 3D scene view ── */}
          <div style={{
            position: 'absolute', inset: 0,
            display: activeView === '3d' ? 'block' : 'none',
          }}>
            <SceneCanvas 
              uploadData={uploadData} 
              detection={detection} 
              confirmedLayout={confirmedLayout} 
              showcaseMode={showcaseMode}
              setShowcaseMode={setShowcaseMode}
            />
          </div>

          {/* Corner badge */}
          {activeView !== 'editor' && !showcaseMode && (
            <div className="canvas-badge" style={{ zIndex: 10 }}>
              <div className="canvas-badge-dot" />
              {activeView === 'detect'
                ? 'Image AI · walls, doors, windows, rooms'
                : activeView === 'cad'
                ? 'AutoCAD · exact vector geometry'
                : 'Three.js · react-three-fiber'}
            </div>
          )}

          {/* Bottom badge when layout confirmed */}
          {confirmedLayout && activeView === '3d' && !showcaseMode && (
            <div className="canvas-badge" style={{ top: 'auto', bottom: 16, zIndex: 10 }}>
              ✅ {confirmedLayout.walls.length} walls confirmed · Phase 3 ready
            </div>
          )}
        </section>
      </main>
    </div>
  )
}
