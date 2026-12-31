import React, { useEffect, useState } from 'react'
import { Download, Play, Shuffle, Sparkles, X } from 'lucide-react'
import type { LayerRole, SynthEngineType, VariationItem } from '../types'

/* -------------------- Add Synth Layer Modal -------------------- */

export const AddSynthModal: React.FC<{
  open: boolean
  onClose: () => void
  onCreate: (payload: {
    name: string
    engine: SynthEngineType
    role: LayerRole
    duration_ms: number
    offset_ms: number
    params: Record<string, any>
  }) => void
}> = ({ open, onClose, onCreate }) => {
  const [name, setName] = useState('Sub Punch')
  const [engine, setEngine] = useState<SynthEngineType>('sub_impact')
  const [role, setRole] = useState<LayerRole>('transient')
  const [durationMs, setDurationMs] = useState(320)
  const [offsetMs, setOffsetMs] = useState(0)

  if (!open) return null

  const defaultParamsByEngine: Record<SynthEngineType, Record<string, any>> = {
    sub_impact: { start_hz: 165, end_hz: 38, decay_ms: 190, click_level: 0.4, drive: 2.0 },
    osc: { waveform: 'saw', start_hz: 880, end_hz: 220, voices: 2, detune_cents: 8, attack_ms: 3, decay_ms: 200 },
    fm: { carrier_hz: 1200, carrier_end_hz: 700, mod_ratio: 2.756, mod_index: 6.0, mod_decay_ms: 150 },
    noise: { color: 'pink', filter_type: 'bandpass', cutoff_start_hz: 800, cutoff_end_hz: 3200, q: 1.8, attack_ms: 20, decay_ms: 220 },
    modal: { base_hz: 420, material: 'metal', decay_ms: 280, brightness: 0.9 },
    karplus: { freq_hz: 330, damping: 0.995 },
    granular_impact: { grain_count: 35, min_freq_hz: 500, max_freq_hz: 5500, grain_ms: 14, spread_ms: 95, tonality: 0.12, stereo_width: 0.25 },
    drone_pad: { root_hz: 55, harmonics: [1.0, 1.5, 2.0, 3.01], lfo_hz: 0.35, lfo_depth: 0.45, noise_mix: 0.2 },
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm">
      <div className="w-full max-w-md rounded-xl border border-studio-border bg-studio-panel p-5 shadow-2xl">
        <div className="mb-4 flex items-center justify-between">
          <div className="flex items-center gap-2 font-semibold text-slate-100">
            <Sparkles className="h-4 w-4 text-cyan-400" />
            Add Procedural Synth Layer
          </div>
          <button onClick={onClose} className="text-slate-400 hover:text-slate-100">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-3 text-xs">
          <label className="block">
            <span className="text-slate-400">Layer Name</span>
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="mt-1 w-full rounded bg-[#0b101b] border border-studio-border px-2.5 py-1.5 text-slate-100"
            />
          </label>
          <div className="grid grid-cols-2 gap-3">
            <label className="block">
              <span className="text-slate-400">Synth Engine</span>
              <select
                value={engine}
                onChange={(e) => setEngine(e.target.value as SynthEngineType)}
                className="mt-1 w-full rounded bg-[#0b101b] border border-studio-border px-2.5 py-1.5 text-slate-100"
              >
                <option value="sub_impact">Sub Impact (Punch/Kick)</option>
                <option value="osc">Oscillator (UI/Laser/Tone)</option>
                <option value="fm">FM Metallic (Clang/Bell)</option>
                <option value="noise">Noise Sculptor (Whoosh/Wind)</option>
                <option value="modal">Modal Physical (Wood/Metal/Glass)</option>
                <option value="karplus">Karplus Pluck (Magic/String)</option>
                <option value="granular_impact">Granular Foley (Gravel/Glass/Debris)</option>
                <option value="drone_pad">Drone Pad (Horror/Sci-Fi Ambience)</option>
              </select>
            </label>
            <label className="block">
              <span className="text-slate-400">Role</span>
              <select
                value={role}
                onChange={(e) => setRole(e.target.value as LayerRole)}
                className="mt-1 w-full rounded bg-[#0b101b] border border-studio-border px-2.5 py-1.5 text-slate-100"
              >
                <option value="transient">Transient</option>
                <option value="body">Body</option>
                <option value="tail">Tail</option>
                <option value="sweetener">Sweetener</option>
                <option value="ambience">Ambience</option>
                <option value="ui">UI</option>
              </select>
            </label>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <label className="block">
              <span className="text-slate-400">Duration (ms)</span>
              <input
                type="number"
                value={durationMs}
                onChange={(e) => setDurationMs(Number(e.target.value))}
                className="mt-1 w-full rounded bg-[#0b101b] border border-studio-border px-2.5 py-1.5 font-mono text-slate-100"
              />
            </label>
            <label className="block">
              <span className="text-slate-400">Timeline Offset (ms)</span>
              <input
                type="number"
                value={offsetMs}
                onChange={(e) => setOffsetMs(Number(e.target.value))}
                className="mt-1 w-full rounded bg-[#0b101b] border border-studio-border px-2.5 py-1.5 font-mono text-slate-100"
              />
            </label>
          </div>
        </div>

        <div className="mt-5 flex justify-end gap-2">
          <button
            onClick={onClose}
            className="rounded-lg border border-studio-border px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
          >
            Cancel
          </button>
          <button
            onClick={() => {
              onCreate({
                name,
                engine,
                role,
                duration_ms: durationMs,
                offset_ms: offsetMs,
                params: defaultParamsByEngine[engine],
              })
              onClose()
            }}
            className="rounded-lg bg-cyan-500 px-3.5 py-1.5 text-xs font-semibold text-slate-950 hover:bg-cyan-400"
          >
            Add Synth Layer
          </button>
        </div>
      </div>
    </div>
  )
}

/* -------------------- Variations Modal -------------------- */

export const VariationsModal: React.FC<{
  open: boolean
  onClose: () => void
  onGenerate: (count: number, intensity: 'subtle' | 'medium' | 'wild', seed: number) => Promise<VariationItem[]>
  onPlayUrl: (url: string) => void
}> = ({ open, onClose, onGenerate, onPlayUrl }) => {
  const [count, setCount] = useState(5)
  const [intensity, setIntensity] = useState<'subtle' | 'medium' | 'wild'>('medium')
  const [seed, setSeed] = useState(2026)
  const [busy, setBusy] = useState(false)
  const [items, setItems] = useState<VariationItem[]>([])

  if (!open) return null

  const run = async () => {
    setBusy(true)
    try {
      const res = await onGenerate(count, intensity, seed)
      setItems(res)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm">
      <div className="w-full max-w-xl rounded-xl border border-studio-border bg-studio-panel p-5 shadow-2xl">
        <div className="mb-4 flex items-center justify-between">
          <div className="flex items-center gap-2 font-semibold text-slate-100">
            <Shuffle className="h-4 w-4 text-violet-400" />
            Game SFX Variation Generator
          </div>
          <button onClick={onClose} className="text-slate-400 hover:text-slate-100">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="grid grid-cols-3 gap-3 text-xs">
          <label className="block">
            <span className="text-slate-400">Variations (1–12)</span>
            <input
              type="number"
              min={1}
              max={12}
              value={count}
              onChange={(e) => setCount(Number(e.target.value))}
              className="mt-1 w-full rounded bg-[#0b101b] border border-studio-border px-2.5 py-1.5 font-mono text-slate-100"
            />
          </label>
          <label className="block">
            <span className="text-slate-400">Intensity</span>
            <select
              value={intensity}
              onChange={(e) => setIntensity(e.target.value as any)}
              className="mt-1 w-full rounded bg-[#0b101b] border border-studio-border px-2.5 py-1.5 text-slate-100"
            >
              <option value="subtle">Subtle (Footsteps/UI)</option>
              <option value="medium">Medium (Combat/Impacts)</option>
              <option value="wild">Wild (Creatures/Debris)</option>
            </select>
          </label>
          <label className="block">
            <span className="text-slate-400">Base Seed</span>
            <input
              type="number"
              value={seed}
              onChange={(e) => setSeed(Number(e.target.value))}
              className="mt-1 w-full rounded bg-[#0b101b] border border-studio-border px-2.5 py-1.5 font-mono text-slate-100"
            />
          </label>
        </div>

        <button
          disabled={busy}
          onClick={run}
          className="mt-3 w-full rounded-lg bg-violet-500 py-2 text-xs font-semibold text-white hover:bg-violet-400 disabled:opacity-50"
        >
          {busy ? 'Rendering Variations...' : `Generate ${count} Organic Variations`}
        </button>

        {items.length > 0 && (
          <div className="mt-4 max-h-64 space-y-1.5 overflow-y-auto pr-1">
            {items.map((it) => (
              <div
                key={it.index}
                className="flex items-center justify-between rounded-lg border border-studio-border bg-studio-card px-3 py-2 text-xs"
              >
                <div className="flex items-center gap-2.5">
                  <button
                    onClick={() => onPlayUrl(it.audio_url)}
                    className="rounded-full bg-cyan-500/20 p-1.5 text-cyan-300 hover:bg-cyan-500/35"
                  >
                    <Play className="h-3.5 w-3.5" />
                  </button>
                  <div>
                    <div className="font-mono font-medium text-slate-100">{it.filename}</div>
                    <div className="text-[11px] font-mono text-slate-400">
                      {it.duration_ms.toFixed(0)}ms · {it.integrated_lufs.toFixed(1)} LUFS · TP {it.true_peak_dbtp.toFixed(1)} dBTP
                    </div>
                  </div>
                </div>
                <span className="text-[10px] font-mono text-slate-500">seed {it.seed}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

/* -------------------- Unity Export Modal -------------------- */

export const UnityExportModal: React.FC<{
  open: boolean
  projectName: string
  onClose: () => void
  onExport: (payload: {
    profile_name: string
    category: string
    asset_name: string
    variation_count: number
    variation_intensity: 'subtle' | 'medium' | 'wild'
    format_override?: string
    bit_depth: 16 | 24
    unity_project_assets_dir?: string
    level_offset_db: number
  }) => Promise<any>
  onInstallHelper: (assetsDir: string) => Promise<{ installed_to: string }>
}> = ({ open, projectName, onClose, onExport, onInstallHelper }) => {
  const [profile, setProfile] = useState('unity_3d_sfx')
  const [category, setCategory] = useState('Combat')
  const [assetName, setAssetName] = useState(projectName)
  const [varCount, setVarCount] = useState(4)
  const [intensity, setIntensity] = useState<'subtle' | 'medium' | 'wild'>('medium')
  const [bitDepth, setBitDepth] = useState<16 | 24>(16)
  const [unityAssetsDir, setUnityAssetsDir] = useState('')
  const [levelOffset, setLevelOffset] = useState(0)
  const [helperPath, setHelperPath] = useState('')
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<any>(null)

  // The dialog stays mounted, so follow the open project instead of keeping the first one's name
  useEffect(() => {
    setAssetName(projectName)
    setResult(null)
  }, [projectName])

  if (!open) return null

  const runExport = async () => {
    setBusy(true)
    try {
      const res = await onExport({
        profile_name: profile,
        category,
        asset_name: assetName || projectName,
        variation_count: varCount,
        variation_intensity: intensity,
        bit_depth: bitDepth,
        unity_project_assets_dir: unityAssetsDir.trim() || undefined,
        level_offset_db: levelOffset,
      })
      setResult(res)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm">
      <div className="w-full max-w-lg rounded-xl border border-studio-border bg-studio-panel p-5 shadow-2xl">
        <div className="mb-4 flex items-center justify-between">
          <div className="flex items-center gap-2 font-semibold text-slate-100">
            <Download className="h-4 w-4 text-emerald-400" />
            Export Game-Ready Pack for Unity
          </div>
          <button onClick={onClose} className="text-slate-400 hover:text-slate-100">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-3 text-xs">
          <label className="block">
            <span className="text-slate-400">Unity Audio Profile</span>
            <select
              value={profile}
              onChange={(e) => setProfile(e.target.value)}
              className="mt-1 w-full rounded bg-[#0b101b] border border-studio-border px-2.5 py-1.5 text-slate-100"
            >
              <option value="unity_3d_sfx">Unity 3D Spatial SFX (Mono, 48kHz, WAV, Trimmed, -1 dBTP)</option>
              <option value="unity_2d_ui">Unity 2D UI SFX (Stereo, 48kHz, WAV, -14 LUFS)</option>
              <option value="unity_ambience_loop">Unity Seamless Ambience Loop (Stereo, 48kHz, OGG, -20 LUFS)</option>
              <option value="unity_voice">Unity Voice/Dialogue (Mono, 48kHz, WAV, 80Hz HP, -16 LUFS)</option>
            </select>
          </label>

          <div className="grid grid-cols-2 gap-3">
            <label className="block">
              <span className="text-slate-400">Category Folder</span>
              <input
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                placeholder="Combat / Footsteps / UI"
                className="mt-1 w-full rounded bg-[#0b101b] border border-studio-border px-2.5 py-1.5 text-slate-100"
              />
            </label>
            <label className="block">
              <span className="text-slate-400">Asset Name</span>
              <input
                value={assetName}
                onChange={(e) => setAssetName(e.target.value)}
                className="mt-1 w-full rounded bg-[#0b101b] border border-studio-border px-2.5 py-1.5 text-slate-100"
              />
            </label>
          </div>

          <div className="grid grid-cols-4 gap-3">
            <label className="block">
              <span className="text-slate-400">Quieter by (dB)</span>
              <input
                type="number"
                min={-60}
                max={0}
                value={levelOffset}
                onChange={(e) => setLevelOffset(Number(e.target.value))}
                className="mt-1 w-full rounded bg-[#0b101b] border border-studio-border px-2.5 py-1.5 font-mono text-slate-100"
              />
            </label>
            <label className="block">
              <span className="text-slate-400">Take Count</span>
              <input
                type="number"
                min={1}
                max={16}
                value={varCount}
                onChange={(e) => setVarCount(Number(e.target.value))}
                className="mt-1 w-full rounded bg-[#0b101b] border border-studio-border px-2.5 py-1.5 font-mono text-slate-100"
              />
            </label>
            <label className="block">
              <span className="text-slate-400">Variation Spread</span>
              <select
                value={intensity}
                onChange={(e) => setIntensity(e.target.value as any)}
                className="mt-1 w-full rounded bg-[#0b101b] border border-studio-border px-2.5 py-1.5 text-slate-100"
              >
                <option value="subtle">Subtle</option>
                <option value="medium">Medium</option>
                <option value="wild">Wild</option>
              </select>
            </label>
            <label className="block">
              <span className="text-slate-400">WAV Bit Depth</span>
              <select
                value={bitDepth}
                onChange={(e) => setBitDepth(Number(e.target.value) as 16 | 24)}
                className="mt-1 w-full rounded bg-[#0b101b] border border-studio-border px-2.5 py-1.5 font-mono text-slate-100"
              >
                <option value={16}>16-bit PCM</option>
                <option value={24}>24-bit PCM</option>
              </select>
            </label>
          </div>

          <label className="block">
            <span className="text-slate-400">Optional Unity Assets/ Path (leave blank for workspace exports/)</span>
            <input
              value={unityAssetsDir}
              onChange={(e) => setUnityAssetsDir(e.target.value)}
              placeholder="C:\MyUnityGame\Assets"
              className="mt-1 w-full rounded bg-[#0b101b] border border-studio-border px-2.5 py-1.5 font-mono text-slate-100"
            />
          </label>
          {unityAssetsDir.trim() && (
            <div className="flex items-center justify-between gap-3 text-slate-400">
              <span>{helperPath ? `Installed to ${helperPath}` : 'Adds import settings and a no-repeat SfxPlayer component.'}</span>
              <button
                onClick={() => void onInstallHelper(unityAssetsDir.trim()).then((r) => setHelperPath(r.installed_to))}
                className="shrink-0 rounded border border-studio-border bg-studio-card px-2.5 py-1 text-slate-200 hover:border-emerald-500/50"
              >
                Install Unity helper
              </button>
            </div>
          )}
        </div>

        <button
          disabled={busy}
          onClick={runExport}
          className="mt-4 w-full rounded-lg bg-emerald-500 py-2 text-xs font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
        >
          {busy ? 'Exporting Pack...' : 'Export Unity Audio Pack'}
        </button>

        {result && (
          <div className="mt-3 rounded-lg border border-emerald-500/30 bg-emerald-950/20 p-3 text-xs">
            <div className="font-semibold text-emerald-300">
              Exported {result.count} file(s) + Unity manifest!
            </div>
            <div className="mt-1 break-all font-mono text-[11px] text-slate-300">
              {result.output_directory}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
