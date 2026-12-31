import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Activity,
  Bot,
  Camera,
  Copy,
  Download,
  FolderOpen,
  FolderSearch,
  Layers,
  Layers3,
  Play,
  Plus,
  Radio,
  Redo2,
  RefreshCw,
  Repeat,
  Save,
  Scissors,
  Shuffle,
  Sliders,
  Sparkles,
  Target,
  Square,
  Trash2,
  Undo2,
  Upload,
  Volume2,
  Waves,
} from 'lucide-react'
import { api } from './api'
import { StudioAudioPlayer } from './audioPlayer'
import { DiagnosticsPanel } from './components/DiagnosticsPanel'
import { FxRack } from './components/FxRack'
import { LibraryBrowser } from './components/LibraryBrowser'
import { AddSynthModal, UnityExportModal, VariationsModal } from './components/Modals'
import { OpenProjectModal, SoundSetModal } from './components/ProjectModals'
import type { Layer, MasterStyle, RenderInfo, StudioPayload, TemplateInfo } from './types'

const ROLE_COLORS: Record<string, string> = {
  transient: 'bg-amber-500/20 text-amber-300 border-amber-500/40',
  body: 'bg-cyan-500/20 text-cyan-300 border-cyan-500/40',
  tail: 'bg-violet-500/20 text-violet-300 border-violet-500/40',
  sweetener: 'bg-pink-500/20 text-pink-300 border-pink-500/40',
  ambience: 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40',
  ui: 'bg-sky-500/20 text-sky-300 border-sky-500/40',
  custom: 'bg-slate-600/30 text-slate-300 border-slate-500/40',
}

export default function App() {
  const [studio, setStudio] = useState<StudioPayload | null>(null)
  const [templates, setTemplates] = useState<TemplateInfo[]>([])
  const [renderInfo, setRenderInfo] = useState<RenderInfo | null>(null)
  const [selectedTarget, setSelectedTarget] = useState<string>('master')
  const [inspectorTab, setInspectorTab] = useState<'edit' | 'library' | 'ears' | 'ai'>('edit')
  const [viewMode, setViewMode] = useState<'waveform' | 'spectrogram'>('waveform')
  const [regionSel, setRegionSel] = useState<[number, number] | null>(null)
  const dragStartPctRef = useRef<number | null>(null)
  const [wsConnected, setWsConnected] = useState(false)
  const [isPlaying, setIsPlaying] = useState(false)
  const [playProgress, setPlayProgress] = useState(0)
  const [loopPlayback, setLoopPlayback] = useState(false)
  const [rendering, setRendering] = useState(false)
  const [toast, setToast] = useState<string | null>(null)

  const [synthModalOpen, setSynthModalOpen] = useState(false)
  const [varsModalOpen, setVarsModalOpen] = useState(false)
  const [exportModalOpen, setExportModalOpen] = useState(false)
  const [openModalOpen, setOpenModalOpen] = useState(false)
  const [setModalOpen, setSetModalOpen] = useState(false)
  const [alignMs, setAlignMs] = useState('')

  const playerRef = useRef<StudioAudioPlayer | null>(null)
  const fileInputRef = useRef<HTMLInputElement | null>(null)
  const renderTimerRef = useRef<number | null>(null)

  if (!playerRef.current) {
    playerRef.current = new StudioAudioPlayer()
  }

  const showToast = useCallback((msg: string) => {
    setToast(msg)
    window.setTimeout(() => setToast((cur) => (cur === msg ? null : cur)), 3200)
  }, [])

  // The backend rejects invalid edits with a reason; show it instead of failing silently
  useEffect(() => {
    const onRejected = (e: PromiseRejectionEvent) => showToast(e.reason?.message || 'Request failed')
    window.addEventListener('unhandledrejection', onRejected)
    return () => window.removeEventListener('unhandledrejection', onRejected)
  }, [showToast])

  const triggerRender = useCallback(async (target = 'master') => {
    setRendering(true)
    try {
      const info = await api.renderInspect(target)
      setRenderInfo(info)
      return info
    } catch (e: any) {
      showToast(`Render error: ${e.message}`)
      return null
    } finally {
      setRendering(false)
    }
  }, [showToast])

  const scheduleAutoRender = useCallback(() => {
    if (renderTimerRef.current) window.clearTimeout(renderTimerRef.current)
    renderTimerRef.current = window.setTimeout(() => {
      void triggerRender('master')
    }, 280)
  }, [triggerRender])

  // Initial load + Live WebSocket sync (receives real-time AI MCP edits!)
  useEffect(() => {
    void (async () => {
      try {
        const [st, tpls] = await Promise.all([api.getState(), api.getTemplates()])
        setStudio(st)
        setTemplates(tpls)
        if (st.last_render) {
          setRenderInfo(st.last_render)
        } else {
          void triggerRender('master')
        }
      } catch (e: any) {
        showToast(`Backend connection failed: ${e.message}`)
      }
    })()

    let ws: WebSocket | null = null
    let closed = false

    const connect = () => {
      if (closed) return
      const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
      ws = new WebSocket(`${proto}://${window.location.host}/ws`)
      ws.onopen = () => setWsConnected(true)
      ws.onclose = () => {
        setWsConnected(false)
        if (!closed) window.setTimeout(connect, 2000)
      }
      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data)
          if (msg.type === 'initial_state' || msg.type === 'project_updated') {
            setStudio({
              project: msg.project,
              can_undo: msg.can_undo,
              can_redo: msg.can_redo,
              activity: msg.activity,
              last_render: msg.last_render,
            })
            if (msg.type === 'project_updated') {
              if (msg.entry?.actor === 'ai') {
                showToast(`AI: ${msg.entry.action} — ${msg.entry.details}`)
              }
              scheduleAutoRender()
            }
          } else if (msg.type === 'render_ready' && msg.render) {
            setRenderInfo(msg.render)
          }
        } catch {
          // ignore
        }
      }
    }

    connect()
    return () => {
      closed = true
      ws?.close()
      playerRef.current?.stop()
    }
  }, [scheduleAutoRender, showToast, triggerRender])

  const project = studio?.project ?? null

  const selectedLayer: Layer | null = useMemo(() => {
    if (!project || selectedTarget === 'master') return null
    return project.layers.find((l) => l.id === selectedTarget) ?? null
  }, [project, selectedTarget])

  const totalTimelineMs = useMemo(() => {
    if (!project) return 1000
    let maxMs = renderInfo?.metrics.duration_ms || 500
    for (const l of project.layers) {
      const wf = renderInfo?.layer_waveforms[l.id]
      const dur = wf ? wf.duration_ms : l.source.kind === 'synth' ? l.source.duration_ms : 400
      maxMs = Math.max(maxMs, l.offset_ms + dur)
    }
    return Math.max(150, maxMs)
  }, [project, renderInfo])

  const handlePlay = useCallback(async () => {
    if (isPlaying) {
      playerRef.current?.stop()
      return
    }
    const info = renderInfo || (await triggerRender('master'))
    if (!info) return
    await playerRef.current?.playUrl(info.audio_url, loopPlayback, (p, playing) => {
      setPlayProgress(p)
      setIsPlaying(playing)
    })
  }, [isPlaying, renderInfo, triggerRender, loopPlayback])

  // DAW Keyboard Shortcuts: Space (Play/Stop), Ctrl+Z (Undo), Ctrl+Y (Redo), L (Loop)
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return
      if (e.code === 'Space') {
        e.preventDefault()
        void handlePlay()
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z' && !e.shiftKey) {
        e.preventDefault()
        void api.undo().then(setStudio)
      } else if ((e.ctrlKey || e.metaKey) && (e.key.toLowerCase() === 'y' || (e.shiftKey && e.key.toLowerCase() === 'z'))) {
        e.preventDefault()
        void api.redo().then(setStudio)
      } else if (e.key.toLowerCase() === 'l' && !e.ctrlKey && !e.metaKey) {
        setLoopPlayback((v) => !v)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [handlePlay])

  const handleFileDrop = async (files: FileList | null) => {
    if (!files || files.length === 0) return
    for (const f of Array.from(files)) {
      try {
        const res = await api.uploadSample(f)
        setStudio(res)
        showToast(`Imported sample: ${f.name}`)
      } catch (e: any) {
        showToast(`Import failed: ${e.message}`)
      }
    }
  }

  if (!project) {
    return (
      <div className="flex h-screen items-center justify-center bg-studio-bg text-slate-300">
        <div className="flex items-center gap-3 text-sm">
          <RefreshCw className="h-4 w-4 animate-spin text-cyan-400" />
          Connecting to AudioMaster Studio Engine...
        </div>
      </div>
    )
  }

  return (
    <div
      className="flex h-screen flex-col overflow-hidden bg-studio-bg text-slate-100"
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault()
        void handleFileDrop(e.dataTransfer.files)
      }}
    >
      {/* Top Transport & Command Bar */}
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-studio-border bg-studio-panel px-4 py-2.5">
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-cyan-400 to-violet-500 text-slate-950 font-black">
              AM
            </div>
            <div>
              <div className="text-sm font-bold leading-tight tracking-tight">AudioMaster</div>
              <div className="text-[10px] text-slate-400">AI-First Game SFX Studio</div>
            </div>
          </div>

          <div className="h-6 w-px bg-studio-border" />

          {/* Transport Controls */}
          <div className="flex items-center gap-1.5">
            <button
              onClick={() => void handlePlay()}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                isPlaying
                  ? 'bg-rose-500 text-white hover:bg-rose-400'
                  : 'bg-cyan-500 text-slate-950 hover:bg-cyan-400'
              }`}
            >
              {isPlaying ? <Square className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
              {isPlaying ? 'Stop' : 'Play'}
            </button>
            <button
              onClick={() => setLoopPlayback((v) => !v)}
              title="Loop Playback"
              className={`rounded-lg border p-1.5 transition ${
                loopPlayback
                  ? 'border-cyan-400/50 bg-cyan-500/20 text-cyan-300'
                  : 'border-studio-border bg-studio-card text-slate-400 hover:text-slate-200'
              }`}
            >
              <Repeat className="h-3.5 w-3.5" />
            </button>
            <button
              onClick={() => void triggerRender('master')}
              disabled={rendering}
              className="inline-flex items-center gap-1.5 rounded-lg border border-studio-border bg-studio-card px-2.5 py-1.5 text-xs text-slate-200 hover:border-cyan-500/50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${rendering ? 'animate-spin text-cyan-400' : ''}`} />
              Inspect
            </button>
          </div>

          <div className="h-6 w-px bg-studio-border" />

          {/* Undo / Redo / Save */}
          <div className="flex items-center gap-1">
            <button
              disabled={!studio?.can_undo}
              onClick={() => void api.undo().then(setStudio)}
              className="rounded-lg border border-studio-border bg-studio-card p-1.5 text-slate-300 hover:border-slate-500 disabled:opacity-35"
              title="Undo"
            >
              <Undo2 className="h-3.5 w-3.5" />
            </button>
            <button
              disabled={!studio?.can_redo}
              onClick={() => void api.redo().then(setStudio)}
              className="rounded-lg border border-studio-border bg-studio-card p-1.5 text-slate-300 hover:border-slate-500 disabled:opacity-35"
              title="Redo"
            >
              <Redo2 className="h-3.5 w-3.5" />
            </button>
            <button
              onClick={() => setOpenModalOpen(true)}
              className="rounded-lg border border-studio-border bg-studio-card p-1.5 text-slate-300 hover:border-slate-500"
              title="Open Project"
            >
              <FolderOpen className="h-3.5 w-3.5" />
            </button>
            <button
              onClick={() =>
                void api.saveProject().then((r) => showToast(`Saved ${r.filename}`))
              }
              className="rounded-lg border border-studio-border bg-studio-card p-1.5 text-slate-300 hover:border-slate-500"
              title="Save .amproj.json"
            >
              <Save className="h-3.5 w-3.5" />
            </button>
            <button
              onClick={() => {
                const snapName = `snap_${Object.keys(project.snapshots).length + 1}`
                void api.saveSnapshot(snapName, 'Manual snapshot').then((res) => {
                  setStudio(res)
                  showToast(`Saved A/B snapshot: ${snapName}`)
                })
              }}
              className="inline-flex items-center gap-1 rounded-lg border border-studio-border bg-studio-card px-2 py-1.5 text-xs text-slate-300 hover:border-slate-500"
              title="Save A/B Snapshot"
            >
              <Camera className="h-3.5 w-3.5" /> A/B
            </button>
          </div>
        </div>

        {/* Right Actions: Templates, Variations, Unity Export, Live MCP indicator */}
        <div className="flex items-center gap-2">
          <select
            defaultValue=""
            onChange={(e) => {
              if (!e.target.value) return
              void api.loadTemplate(e.target.value).then((res) => {
                setStudio(res)
                setSelectedTarget('master')
                showToast(`Loaded template: ${res.project.name}`)
              })
              e.target.value = ''
            }}
            className="rounded-lg border border-studio-border bg-studio-card px-2.5 py-1.5 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
          >
            <option value="">Load SFX Template...</option>
            {templates.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name} ({t.layers}L)
              </option>
            ))}
          </select>

          <button
            onClick={() => setVarsModalOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-violet-500/40 bg-violet-500/15 px-2.5 py-1.5 text-xs font-medium text-violet-200 hover:bg-violet-500/25"
          >
            <Shuffle className="h-3.5 w-3.5" /> Variations
          </button>

          <button
            onClick={() => setExportModalOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-emerald-400"
          >
            <Download className="h-3.5 w-3.5" /> Unity Export
          </button>

          <button
            onClick={() => setSetModalOpen(true)}
            title="Export several saved projects with matching loudness"
            className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-2.5 py-1.5 text-xs font-medium text-emerald-200 hover:bg-emerald-500/25"
          >
            <Layers3 className="h-3.5 w-3.5" /> Sound Set
          </button>

          <div
            className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium ${
              wsConnected
                ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
                : 'border-rose-500/40 bg-rose-500/10 text-rose-300'
            }`}
            title="Live WebSocket Sync for Claude / Antigravity MCP edits"
          >
            <Radio className="h-3 w-3" />
            {wsConnected ? 'MCP Live' : 'Offline'}
          </div>
        </div>
      </header>

      {/* Main Split Workspace */}
      <div className="flex flex-1 overflow-hidden">
        {/* Left + Center: Master Visualizer + Multi-Layer Timeline */}
        <div className="flex flex-1 flex-col overflow-hidden">
          {/* Master Preview & AI Ears Visual Strip */}
          <div className="border-b border-studio-border bg-[#0c111d] p-3">
            <div className="mb-2 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <span className="text-sm font-semibold text-slate-100">{project.name}</span>
                <span className="rounded bg-studio-card px-1.5 py-0.5 font-mono text-[10px] text-slate-400">
                  {project.sample_rate / 1000}kHz · {project.channels === 1 ? 'MONO' : 'STEREO'}
                </span>
                {renderInfo && (
                  <span className="font-mono text-[11px] text-cyan-300">
                    {renderInfo.metrics.duration_ms.toFixed(0)} ms · {renderInfo.metrics.integrated_lufs.toFixed(1)} LUFS · TP{' '}
                    {renderInfo.metrics.true_peak_dbtp.toFixed(1)} dBTP
                  </span>
                )}
              </div>

              <div className="flex items-center gap-1 rounded-lg border border-studio-border bg-studio-panel p-0.5 text-xs">
                <button
                  onClick={() => setViewMode('waveform')}
                  className={`inline-flex items-center gap-1 rounded px-2 py-1 ${
                    viewMode === 'waveform' ? 'bg-cyan-500/20 text-cyan-300' : 'text-slate-400'
                  }`}
                >
                  <Waves className="h-3.5 w-3.5" /> Waveform
                </button>
                <button
                  onClick={() => setViewMode('spectrogram')}
                  className={`inline-flex items-center gap-1 rounded px-2 py-1 ${
                    viewMode === 'spectrogram' ? 'bg-violet-500/20 text-violet-300' : 'text-slate-400'
                  }`}
                >
                  <Activity className="h-3.5 w-3.5" /> AI Ears Spectrogram
                </button>
              </div>
            </div>

            {viewMode === 'waveform' ? (
              <div className="space-y-1.5">
                <div
                  className="relative flex h-24 cursor-crosshair select-none items-center gap-[2px] overflow-hidden rounded-lg border border-studio-border bg-[#080c14] px-2"
                  title="Drag horizontally to select a micro-region for zoomed AI Ears inspection"
                  onMouseDown={(e) => {
                    const rect = e.currentTarget.getBoundingClientRect()
                    const pct = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width))
                    dragStartPctRef.current = pct
                    setRegionSel(null)
                  }}
                  onMouseMove={(e) => {
                    if (dragStartPctRef.current === null) return
                    const rect = e.currentTarget.getBoundingClientRect()
                    const pct = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width))
                    const a = Math.min(dragStartPctRef.current, pct)
                    const b = Math.max(dragStartPctRef.current, pct)
                    if (b - a > 0.015) setRegionSel([a, b])
                  }}
                  onMouseUp={() => {
                    dragStartPctRef.current = null
                  }}
                  onMouseLeave={() => {
                    dragStartPctRef.current = null
                  }}
                >
                  {(renderInfo?.master_peaks || Array(120).fill(0.05)).map((p, idx) => (
                    <div
                      key={idx}
                      className="pointer-events-none flex-1 rounded-full bg-gradient-to-t from-cyan-500 via-sky-400 to-violet-400 opacity-85"
                      style={{ height: `${Math.max(4, Math.min(96, p * 95))}%` }}
                    />
                  ))}
                  {regionSel && (
                    <div
                      className="pointer-events-none absolute top-0 bottom-0 border-x border-violet-400 bg-violet-500/20"
                      style={{ left: `${regionSel[0] * 100}%`, width: `${(regionSel[1] - regionSel[0]) * 100}%` }}
                    />
                  )}
                  {isPlaying && (
                    <div
                      className="pointer-events-none absolute top-0 bottom-0 w-0.5 bg-amber-400 shadow-[0_0_8px_#fbbf24]"
                      style={{ left: `${playProgress * 100}%` }}
                    />
                  )}
                </div>
                {regionSel && renderInfo && (
                  <div className="flex items-center justify-between text-[11px] text-violet-300">
                    <span className="font-mono">
                      Region: {(regionSel[0] * renderInfo.metrics.duration_ms).toFixed(1)} ms –{' '}
                      {(regionSel[1] * renderInfo.metrics.duration_ms).toFixed(1)} ms
                    </span>
                    <div className="flex items-center gap-2">
                      <button
                        onClick={() => {
                          const s = regionSel[0] * renderInfo.metrics.duration_ms
                          const e = regionSel[1] * renderInfo.metrics.duration_ms
                          void api.renderInspect('master', s, e).then((ri) => {
                            setRenderInfo(ri)
                            setViewMode('spectrogram')
                            showToast(`Inspected micro-region ${s.toFixed(0)}–${e.toFixed(0)} ms`)
                          })
                        }}
                        className="rounded bg-violet-500/25 border border-violet-400/50 px-2 py-0.5 text-[11px] font-medium hover:bg-violet-500/40"
                      >
                        Inspect Micro-Region
                      </button>
                      <button
                        onClick={() => {
                          setRegionSel(null)
                          void triggerRender('master')
                        }}
                        className="text-slate-400 hover:text-slate-200"
                      >
                        Reset
                      </button>
                    </div>
                  </div>
                )}
              </div>
            ) : (
              <div className="max-h-72 overflow-y-auto rounded-lg border border-studio-border bg-[#080c14] p-1">
                {renderInfo?.spectrogram_url ? (
                  <img
                    src={renderInfo.spectrogram_url}
                    alt="AI Ears 3-panel Spectrogram"
                    className="w-full rounded object-contain"
                  />
                ) : (
                  <div className="p-8 text-center text-xs text-slate-500">No spectrogram rendered yet.</div>
                )}
              </div>
            )}
          </div>

          {/* Layer Toolbar */}
          <div className="flex items-center justify-between border-b border-studio-border bg-studio-panel px-4 py-2">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-300">
              <Layers className="h-3.5 w-3.5 text-cyan-400" />
              <span>Multi-Layer SFX Timeline ({project.layers.length} layers)</span>
              <button
                onClick={() => setSelectedTarget('master')}
                className={`ml-2 rounded px-2 py-0.5 text-[11px] font-medium normal-case ${
                  selectedTarget === 'master'
                    ? 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/40'
                    : 'bg-studio-card text-slate-400 hover:text-slate-200'
                }`}
              >
                Master Bus ({project.master_bus.fx_chain.length} FX)
              </button>
            </div>

            <div className="flex items-center gap-2">
              <input
                ref={fileInputRef}
                type="file"
                accept=".wav,.mp3,.ogg,.flac,.m4a"
                multiple
                className="hidden"
                onChange={(e) => void handleFileDrop(e.target.files)}
              />
              <button
                onClick={() => fileInputRef.current?.click()}
                className="inline-flex items-center gap-1 rounded-lg border border-studio-border bg-studio-card px-2.5 py-1 text-xs text-slate-200 hover:border-cyan-500/40"
              >
                <Upload className="h-3.5 w-3.5" /> Import WAV/MP3
              </button>
              <button
                onClick={() => setSynthModalOpen(true)}
                className="inline-flex items-center gap-1 rounded-lg bg-cyan-500/20 border border-cyan-500/40 px-2.5 py-1 text-xs font-medium text-cyan-200 hover:bg-cyan-500/30"
              >
                <Plus className="h-3.5 w-3.5" /> Add Synth Layer
              </button>
            </div>
          </div>

          {/* Layer Rows */}
          <div className="flex-1 space-y-2 overflow-y-auto p-3">
            {project.layers.length === 0 ? (
              <div className="flex h-48 flex-col items-center justify-center rounded-xl border border-dashed border-studio-border text-xs text-slate-500">
                Drop a WAV/MP3 here, load an SFX template, or add a procedural synth layer.
              </div>
            ) : (
              project.layers.map((layer) => {
                const selected = selectedTarget === layer.id
                const wf = renderInfo?.layer_waveforms[layer.id]
                const durMs = wf ? wf.duration_ms : layer.source.kind === 'synth' ? layer.source.duration_ms : 300
                const leftPct = Math.min(92, (layer.offset_ms / totalTimelineMs) * 100)
                const widthPct = Math.max(4, Math.min(100 - leftPct, (durMs / totalTimelineMs) * 100))

                return (
                  <div
                    key={layer.id}
                    onClick={() => setSelectedTarget(layer.id)}
                    className={`grid grid-cols-[270px_1fr] gap-3 rounded-xl border p-2.5 cursor-pointer transition ${
                      selected
                        ? 'border-cyan-400/70 bg-studio-card shadow-[0_0_0_1px_rgba(34,211,238,0.2)]'
                        : 'border-studio-border bg-studio-panel hover:border-slate-600'
                    }`}
                  >
                    {/* Left Track Controls */}
                    <div className="space-y-2">
                      <div className="flex items-center justify-between gap-1">
                        <div className="flex items-center gap-1.5 min-w-0">
                          <span
                            className={`rounded border px-1.5 py-0.5 text-[9px] font-bold uppercase ${
                              ROLE_COLORS[layer.role] || ROLE_COLORS.custom
                            }`}
                          >
                            {layer.role}
                          </span>
                          <span className="truncate text-xs font-semibold text-slate-100">{layer.name}</span>
                        </div>
                        <div className="flex items-center gap-1">
                          <button
                            onClick={(e) => {
                              e.stopPropagation()
                              void api.updateLayer(layer.id, { solo: !layer.solo }).then(setStudio)
                            }}
                            className={`h-5 w-5 rounded text-[10px] font-bold ${
                              layer.solo ? 'bg-amber-400 text-slate-950' : 'bg-slate-800 text-slate-400'
                            }`}
                            title="Solo"
                          >
                            S
                          </button>
                          <button
                            onClick={(e) => {
                              e.stopPropagation()
                              void api.updateLayer(layer.id, { mute: !layer.mute }).then(setStudio)
                            }}
                            className={`h-5 w-5 rounded text-[10px] font-bold ${
                              layer.mute ? 'bg-rose-500 text-white' : 'bg-slate-800 text-slate-400'
                            }`}
                            title="Mute"
                          >
                            M
                          </button>
                          <button
                            onClick={(e) => {
                              e.stopPropagation()
                              void api.duplicateLayer(layer.id, 20).then(setStudio)
                            }}
                            className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-100"
                            title="Duplicate"
                          >
                            <Copy className="h-3 w-3" />
                          </button>
                          <button
                            onClick={(e) => {
                              e.stopPropagation()
                              void api.deleteLayer(layer.id).then((res) => {
                                setStudio(res)
                                if (selectedTarget === layer.id) setSelectedTarget('master')
                              })
                            }}
                            className="rounded p-1 text-slate-500 hover:bg-rose-500/20 hover:text-rose-300"
                            title="Delete Layer"
                          >
                            <Trash2 className="h-3 w-3" />
                          </button>
                        </div>
                      </div>

                      <div className="grid grid-cols-2 gap-2 text-[10px]">
                        <label className="flex items-center gap-1.5 text-slate-400">
                          <Volume2 className="h-3 w-3 shrink-0" />
                          <input
                            type="range"
                            min={-36}
                            max={12}
                            step={0.5}
                            value={layer.gain_db}
                            onClick={(e) => e.stopPropagation()}
                            onChange={(e) =>
                              void api.updateLayer(layer.id, { gain_db: Number(e.target.value) }).then(setStudio)
                            }
                            className="w-full"
                          />
                          <span className="w-8 text-right font-mono text-slate-300">{layer.gain_db.toFixed(0)}dB</span>
                        </label>
                        <label className="flex items-center gap-1 text-slate-400">
                          <span>Off</span>
                          <input
                            type="number"
                            min={0}
                            step={5}
                            key={String(layer.offset_ms)}
                            defaultValue={layer.offset_ms}
                            onClick={(e) => e.stopPropagation()}
                            onBlur={(e) =>
                              void api.updateLayer(layer.id, { offset_ms: Math.max(0, Number(e.target.value)) }).then(setStudio)
                            }
                            className="w-full rounded bg-[#0a0f1a] border border-studio-border px-1.5 py-0.5 font-mono text-slate-200"
                          />
                          <span>ms</span>
                        </label>
                      </div>
                    </div>

                    {/* Right Timeline Waveform Bar */}
                    <div className="relative h-14 overflow-hidden rounded-lg border border-studio-border/70 bg-[#080c14]">
                      <div
                        className={`absolute top-1.5 bottom-1.5 flex items-center gap-[1px] overflow-hidden rounded border px-1 ${
                          layer.mute
                            ? 'border-slate-700 bg-slate-800/30 opacity-40'
                            : 'border-cyan-500/40 bg-cyan-500/15'
                        }`}
                        style={{ left: `${leftPct}%`, width: `${widthPct}%` }}
                      >
                        {(wf?.peaks || Array(40).fill(0.35)).slice(0, 64).map((pk, idx) => (
                          <div
                            key={idx}
                            className="flex-1 rounded-full bg-cyan-300/80"
                            style={{ height: `${Math.max(8, Math.min(92, pk * 92))}%` }}
                          />
                        ))}
                      </div>
                      <div className="pointer-events-none absolute right-2 bottom-1 font-mono text-[10px] text-slate-500">
                        {layer.source.kind === 'synth' ? `synth:${layer.source.engine}` : 'sample'} · {layer.fx_chain.length} FX
                      </div>
                    </div>
                  </div>
                )
              })
            )}
          </div>
        </div>

        {/* Right Inspector Sidebar */}
        <aside className="flex w-[400px] shrink-0 flex-col border-l border-studio-border bg-studio-panel">
          <div className="grid grid-cols-4 border-b border-studio-border text-[11px] font-medium">
            <button
              onClick={() => setInspectorTab('edit')}
              className={`flex items-center justify-center gap-1 py-2.5 ${
                inspectorTab === 'edit'
                  ? 'border-b-2 border-cyan-400 text-cyan-300 bg-studio-card/50'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <Sliders className="h-3.5 w-3.5" /> Edit
            </button>
            <button
              onClick={() => setInspectorTab('library')}
              className={`flex items-center justify-center gap-1 py-2.5 ${
                inspectorTab === 'library'
                  ? 'border-b-2 border-amber-400 text-amber-300 bg-studio-card/50'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <FolderSearch className="h-3.5 w-3.5" /> Library
            </button>
            <button
              onClick={() => setInspectorTab('ears')}
              className={`flex items-center justify-center gap-1 py-2.5 ${
                inspectorTab === 'ears'
                  ? 'border-b-2 border-violet-400 text-violet-300 bg-studio-card/50'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <Activity className="h-3.5 w-3.5" /> AI Ears
            </button>
            <button
              onClick={() => setInspectorTab('ai')}
              className={`flex items-center justify-center gap-1 py-2.5 ${
                inspectorTab === 'ai'
                  ? 'border-b-2 border-emerald-400 text-emerald-300 bg-studio-card/50'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <Bot className="h-3.5 w-3.5" /> Log
            </button>
          </div>

          <div className="flex-1 overflow-y-auto p-3.5 space-y-4">
            {inspectorTab === 'edit' && (
              <>
                {selectedLayer ? (
                  <div className="space-y-3 rounded-lg border border-studio-border bg-studio-card p-3 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-slate-100">{selectedLayer.name}</span>
                      <span className="font-mono text-[10px] text-slate-500">{selectedLayer.id}</span>
                    </div>

                    <div className="grid grid-cols-2 gap-2">
                      <label className="block">
                        <span className="text-[11px] text-slate-400">Pan ({selectedLayer.pan.toFixed(2)})</span>
                        <input
                          type="range"
                          min={-1}
                          max={1}
                          step={0.05}
                          value={selectedLayer.pan}
                          onChange={(e) =>
                            void api.updateLayer(selectedLayer.id, { pan: Number(e.target.value) }).then(setStudio)
                          }
                          className="mt-1 w-full"
                        />
                      </label>
                      <label className="flex items-center gap-2 pt-4 text-slate-300">
                        <input
                          type="checkbox"
                          checked={selectedLayer.phase_invert}
                          onChange={(e) =>
                            void api.updateLayer(selectedLayer.id, { phase_invert: e.target.checked }).then(setStudio)
                          }
                        />
                        Phase Invert (Ø)
                      </label>
                    </div>

                    <form
                      className="flex items-end gap-2"
                      onSubmit={(e) => {
                        e.preventDefault()
                        if (alignMs === '') return
                        void api.alignHit(selectedLayer.id, Number(alignMs), 'loudest').then((res) => {
                          setStudio(res)
                          showToast(`Hit lands at ${alignMs} ms (layer starts at ${res.offset_ms.toFixed(0)} ms)`)
                        })
                      }}
                    >
                      <label className="flex-1">
                        <span className="text-[10px] text-slate-400">Loudest hit lands at (ms)</span>
                        <input
                          type="number"
                          min={0}
                          value={alignMs}
                          onChange={(e) => setAlignMs(e.target.value)}
                          placeholder="e.g. 1200"
                          className="w-full rounded bg-[#0a0f1a] border border-studio-border px-2 py-1 font-mono"
                        />
                      </label>
                      <button className="inline-flex items-center gap-1 rounded bg-cyan-500/15 border border-cyan-500/40 px-2 py-1 text-[11px] text-cyan-200 hover:bg-cyan-500/25">
                        <Target className="h-3 w-3" /> Align
                      </button>
                    </form>

                    {selectedLayer.source.kind === 'synth' ? (
                      <div className="space-y-2 border-t border-studio-border pt-2">
                        <div className="text-[11px] font-semibold text-cyan-300">
                          Synth: {selectedLayer.source.engine} (Seed {selectedLayer.source.seed})
                        </div>
                        <div className="grid grid-cols-2 gap-2">
                          <label className="block">
                            <span className="text-[10px] text-slate-400">duration_ms</span>
                            <input
                              type="number"
                              key={String(selectedLayer.source.duration_ms)}
                              defaultValue={selectedLayer.source.duration_ms}
                              onBlur={(e) =>
                                void api
                                  .updateLayer(selectedLayer.id, {
                                    source: { duration_ms: Number(e.target.value) },
                                  })
                                  .then(setStudio)
                              }
                              className="w-full rounded bg-[#0a0f1a] border border-studio-border px-2 py-1 font-mono"
                            />
                          </label>
                          <label className="block">
                            <span className="text-[10px] text-slate-400">seed</span>
                            <input
                              type="number"
                              key={String(selectedLayer.source.seed)}
                              defaultValue={selectedLayer.source.seed}
                              onBlur={(e) =>
                                void api
                                  .updateLayer(selectedLayer.id, { source: { seed: Number(e.target.value) } })
                                  .then(setStudio)
                              }
                              className="w-full rounded bg-[#0a0f1a] border border-studio-border px-2 py-1 font-mono"
                            />
                          </label>
                          {Object.entries(selectedLayer.source.params).map(([pk, pv]) => (
                            <label key={pk} className="block">
                              <span className="text-[10px] font-mono text-slate-400">{pk}</span>
                              <input
                                type={typeof pv === 'number' ? 'number' : 'text'}
                                step="any"
                                key={String(pv)}
                                defaultValue={String(pv)}
                                onBlur={(e) => {
                                  if (e.target.value === String(pv)) return
                                  const val = Array.isArray(pv)
                                    ? e.target.value.split(',').map(Number)
                                    : typeof pv === 'number'
                                      ? Number(e.target.value)
                                      : e.target.value
                                  void api
                                    .updateLayer(selectedLayer.id, { source: { params: { [pk]: val } } })
                                    .then(setStudio)
                                }}
                                className="w-full rounded bg-[#0a0f1a] border border-studio-border px-2 py-1 font-mono"
                              />
                            </label>
                          ))}
                        </div>
                      </div>
                    ) : (
                      <div className="space-y-2 border-t border-studio-border pt-2">
                        <div className="text-[11px] font-semibold text-cyan-300">Sample Trim &amp; Speed</div>
                        <div className="grid grid-cols-2 gap-2">
                          <label className="block">
                            <span className="text-[10px] text-slate-400">trim_start_ms</span>
                            <input
                              type="number"
                              key={String(selectedLayer.source.trim_start_ms)}
                              defaultValue={selectedLayer.source.trim_start_ms}
                              onBlur={(e) =>
                                void api
                                  .updateLayer(selectedLayer.id, {
                                    source: { trim_start_ms: Number(e.target.value) },
                                  })
                                  .then(setStudio)
                              }
                              className="w-full rounded bg-[#0a0f1a] border border-studio-border px-2 py-1 font-mono"
                            />
                          </label>
                          <label className="block">
                            <span className="text-[10px] text-slate-400">playback_rate</span>
                            <input
                              type="number"
                              step={0.05}
                              key={String(selectedLayer.source.playback_rate)}
                              defaultValue={selectedLayer.source.playback_rate}
                              onBlur={(e) =>
                                void api
                                  .updateLayer(selectedLayer.id, {
                                    source: { playback_rate: Number(e.target.value) },
                                  })
                                  .then(setStudio)
                              }
                              className="w-full rounded bg-[#0a0f1a] border border-studio-border px-2 py-1 font-mono"
                            />
                          </label>
                        </div>
                        <label className="flex items-center gap-2 text-slate-300">
                          <input
                            type="checkbox"
                            checked={selectedLayer.source.reverse}
                            onChange={(e) =>
                              void api
                                .updateLayer(selectedLayer.id, { source: { reverse: e.target.checked } })
                                .then(setStudio)
                            }
                          />
                          Reverse Audio
                        </label>
                        {Boolean(selectedLayer.source.takes?.length) && (
                          <div className="flex items-center justify-between text-violet-200">
                            <span>Variations use {selectedLayer.source.takes!.length} other real recordings</span>
                            <button
                              onClick={() =>
                                void api.updateLayer(selectedLayer.id, { source: { takes: [] } }).then(setStudio)
                              }
                              className="rounded px-1.5 py-0.5 text-[11px] text-slate-400 hover:text-slate-100"
                            >
                              Turn off
                            </button>
                          </div>
                        )}
                        <div className="flex gap-1.5 pt-1">
                          <button
                            onClick={() =>
                              void api.autoTrimLayer(selectedLayer.id).then((res) => {
                                setStudio(res)
                                showToast('Auto-trimmed dead silence with zero-crossing snap')
                              })
                            }
                            className="inline-flex flex-1 items-center justify-center gap-1 rounded bg-cyan-500/15 border border-cyan-500/40 px-2 py-1 text-[11px] text-cyan-200 hover:bg-cyan-500/25"
                          >
                            <Scissors className="h-3 w-3" /> Auto-Trim
                          </button>
                          <button
                            onClick={() =>
                              void api.sliceLayer(selectedLayer.id).then((res) => {
                                setStudio(res)
                                showToast(`Sliced into ${res.slices_created} onset layers`)
                              })
                            }
                            className="inline-flex flex-1 items-center justify-center gap-1 rounded bg-violet-500/15 border border-violet-500/40 px-2 py-1 text-[11px] text-violet-200 hover:bg-violet-500/25"
                          >
                            <Layers className="h-3 w-3" /> Onset Slice
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="space-y-3 rounded-lg border border-studio-border bg-studio-card p-3 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-slate-100">Master Bus &amp; AI Auto-Master</span>
                      <Sparkles className="h-3.5 w-3.5 text-amber-400" />
                    </div>
                    <div className="grid grid-cols-2 gap-1.5">
                      {(
                        [
                          ['game_sfx_punchy', 'Punchy SFX'],
                          ['game_ui_clean', 'Clean UI'],
                          ['cinematic_heavy', 'Cinematic Heavy'],
                          ['game_ambience_loop', 'Ambience Loop'],
                          ['retro_psx', 'Retro PSX'],
                        ] as Array<[MasterStyle, string]>
                      ).map(([stKey, lbl]) => (
                        <button
                          key={stKey}
                          onClick={() =>
                            void api.autoMaster(stKey).then((res) => {
                              setStudio(res)
                              showToast(`AI Auto-Master (${lbl}): ${res.notes.slice(0, 2).join(' · ')}`)
                            })
                          }
                          className="rounded border border-amber-500/35 bg-amber-500/10 px-2 py-1 text-[11px] font-medium text-amber-200 hover:bg-amber-500/25"
                        >
                          {lbl}
                        </button>
                      ))}
                    </div>
                    <div className="grid grid-cols-2 gap-2">
                      <label className="block">
                        <span className="text-[11px] text-slate-400">Ceiling (dBTP)</span>
                        <input
                          type="number"
                          step={0.1}
                          key={String(project.master_bus.ceiling_dbtp)}
                          defaultValue={project.master_bus.ceiling_dbtp}
                          onBlur={(e) =>
                            void api.updateMaster({ ceiling_dbtp: Number(e.target.value) }).then(setStudio)
                          }
                          className="mt-1 w-full rounded bg-[#0a0f1a] border border-studio-border px-2 py-1 font-mono"
                        />
                      </label>
                      <label className="block">
                        <span className="text-[11px] text-slate-400">Channels</span>
                        <select
                          value={project.channels}
                          onChange={(e) =>
                            void api.updateMaster({ channels: Number(e.target.value) }).then(setStudio)
                          }
                          className="mt-1 w-full rounded bg-[#0a0f1a] border border-studio-border px-2 py-1"
                        >
                          <option value={2}>Stereo (UI/Ambience)</option>
                          <option value={1}>Mono (Unity 3D SFX)</option>
                        </select>
                      </label>
                    </div>
                    <div className="flex items-center justify-between border-t border-studio-border pt-2">
                      <label className="flex items-center gap-2 text-slate-300">
                        <input
                          type="checkbox"
                          checked={project.loop_config.enabled}
                          onChange={(e) =>
                            void api
                              .configureLoop(e.target.checked, project.loop_config.crossfade_ms)
                              .then(setStudio)
                          }
                        />
                        Seamless Loop Crossfade
                      </label>
                      <input
                        type="number"
                        key={String(project.loop_config.crossfade_ms)}
                        defaultValue={project.loop_config.crossfade_ms}
                        onBlur={(e) =>
                          void api
                            .configureLoop(project.loop_config.enabled, Number(e.target.value))
                            .then(setStudio)
                        }
                        className="w-20 rounded bg-[#0a0f1a] border border-studio-border px-2 py-1 font-mono text-right"
                      />
                    </div>
                  </div>
                )}

                <FxRack
                  target={selectedLayer ? selectedLayer.id : 'master'}
                  targetLabel={selectedLayer ? selectedLayer.name : 'Master Bus'}
                  chain={selectedLayer ? selectedLayer.fx_chain : project.master_bus.fx_chain}
                  onAdd={(t, fxType, params) => void api.addFx(t, fxType, params).then(setStudio)}
                  onUpdate={(id, t, patch) => void api.updateFx(id, t, patch).then(setStudio)}
                  onDelete={(id, t) => void api.deleteFx(id, t).then(setStudio)}
                />
              </>
            )}

            {inspectorTab === 'library' && (
              <LibraryBrowser
                onAuditionUrl={(url) => void playerRef.current?.playUrl(url, false)}
                onAddLayer={(path, name) =>
                  void api.addSampleByPath(path, name).then((res) => {
                    setStudio(res)
                    showToast(`Added library layer: ${name}`)
                  })
                }
                onMatchEq={(path, name) =>
                  void api.matchReferenceEq(path, selectedLayer ? selectedLayer.id : 'master', 0.65).then((res) => {
                    setStudio(res)
                    showToast(`Matched EQ to reference: ${name}`)
                  })
                }
              />
            )}

            {inspectorTab === 'ears' && (
              <DiagnosticsPanel
                metrics={renderInfo?.metrics || null}
                onCutResonance={(freqHz) => {
                  void api
                    .addFx('master', 'parametric_eq', {
                      type: 'notch',
                      freq_hz: Math.round(freqHz),
                      gain_db: -6.0,
                      q: 6.0,
                    })
                    .then((res) => {
                      setStudio(res)
                      showToast(`Added surgical Notch EQ at ${Math.round(freqHz)} Hz`)
                    })
                }}
              />
            )}

            {inspectorTab === 'ai' && (
              <div className="space-y-2">
                {Object.keys(project.snapshots).length > 0 && (
                  <div className="mb-3 rounded-lg border border-studio-border bg-studio-card p-2.5">
                    <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                      A/B Snapshots
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {Object.keys(project.snapshots).map((sname) => (
                        <button
                          key={sname}
                          onClick={() =>
                            void api.restoreSnapshot(sname).then((res) => {
                              setStudio(res)
                              showToast(`Restored snapshot: ${sname}`)
                            })
                          }
                          className="rounded border border-cyan-500/40 bg-cyan-500/15 px-2 py-0.5 text-[11px] font-mono text-cyan-200 hover:bg-cyan-500/25"
                        >
                          {sname}
                        </button>
                      ))}
                    </div>
                  </div>
                )}

                {(studio?.activity || []).map((act) => (
                  <div
                    key={act.id}
                    className="rounded-lg border border-studio-border bg-studio-card p-2.5 text-xs"
                  >
                    <div className="flex items-center justify-between">
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] font-bold uppercase ${
                          act.actor === 'ai'
                            ? 'bg-emerald-500/20 text-emerald-300'
                            : act.actor === 'system'
                            ? 'bg-slate-700 text-slate-300'
                            : 'bg-cyan-500/20 text-cyan-300'
                        }`}
                      >
                        {act.actor}
                      </span>
                      <span className="font-mono text-[10px] text-slate-500">
                        {new Date(act.timestamp).toLocaleTimeString()}
                      </span>
                    </div>
                    <div className="mt-1 font-medium text-slate-100">{act.action}</div>
                    {act.details && <div className="text-[11px] text-slate-400">{act.details}</div>}
                  </div>
                ))}
              </div>
            )}
          </div>
        </aside>
      </div>

      {/* Modals */}
      <AddSynthModal
        open={synthModalOpen}
        onClose={() => setSynthModalOpen(false)}
        onCreate={(payload) => void api.addSynthLayer(payload).then(setStudio)}
      />

      <VariationsModal
        open={varsModalOpen}
        onClose={() => setVarsModalOpen(false)}
        onGenerate={async (c, i, s) => {
          const res = await api.generateVariations(c, i, s)
          return res.variations
        }}
        onPlayUrl={(url) => void playerRef.current?.playUrl(url, false)}
      />

      <UnityExportModal
        open={exportModalOpen}
        projectName={project.name}
        onClose={() => setExportModalOpen(false)}
        onExport={(payload) => api.exportUnity(payload)}
        onInstallHelper={(dir) => api.installUnityHelper(dir)}
      />

      <OpenProjectModal
        open={openModalOpen}
        onClose={() => setOpenModalOpen(false)}
        onOpened={(res) => {
          setStudio(res)
          setSelectedTarget('master')
          showToast(`Opened: ${res.project.name}`)
        }}
      />

      <SoundSetModal open={setModalOpen} onClose={() => setSetModalOpen(false)} />

      {/* Toast */}
      {toast && (
        <div className="fixed bottom-4 left-1/2 z-50 -translate-x-1/2 rounded-full border border-cyan-400/40 bg-slate-900/95 px-4 py-2 text-xs font-medium text-cyan-200 shadow-xl">
          {toast}
        </div>
      )}
    </div>
  )
}
