import React, { useState } from 'react'
import { Plus, Power, Trash2, Sliders } from 'lucide-react'
import type { EffectNode, EffectType } from '../types'

const FX_DEFAULTS: Record<EffectType, { label: string; params: Record<string, any> }> = {
  parametric_eq: {
    label: 'Parametric EQ',
    params: { type: 'bell', freq_hz: 2500, gain_db: -3.0, q: 2.0 },
  },
  transient_shaper: {
    label: 'Transient Shaper',
    params: { attack_db: 4.0, sustain_db: -2.0 },
  },
  compressor: {
    label: 'Compressor',
    params: { threshold_db: -16.0, ratio: 4.0, attack_ms: 4.0, release_ms: 80.0, makeup_db: 0.0 },
  },
  multiband_comp: {
    label: 'Multiband Comp (3-Band)',
    params: { low_hz: 200.0, high_hz: 2800.0, low_gain_db: 1.5, mid_gain_db: 0.5, high_gain_db: 0.5 },
  },
  limiter: {
    label: 'True-Peak Limiter',
    params: { ceiling_dbtp: -1.0, release_ms: 60.0 },
  },
  gate: {
    label: 'Noise Gate',
    params: { threshold_db: -42.0, ratio: 10.0, attack_ms: 2.0, release_ms: 60.0 },
  },
  distortion: {
    label: 'Distortion / Sat',
    params: { mode: 'tube', drive_db: 10.0, mix: 0.6 },
  },
  exciter: {
    label: 'Harmonic Exciter (Air)',
    params: { freq_hz: 3600.0, drive_db: 9.0, mix: 0.3 },
  },
  sub_enhancer: {
    label: 'Sub-Bass Enhancer',
    params: { freq_hz: 100.0, mix: 0.4, drive: 1.6 },
  },
  bitcrusher_lofi: {
    label: 'PSX / Lo-Fi Bitcrusher',
    params: { bit_depth: 8.0, sample_rate_hz: 11025.0, bandpass_low_hz: 160.0, bandpass_high_hz: 6000.0, noise_floor_db: -55.0, mix: 0.8 },
  },
  pitch_shift: {
    label: 'Pitch Shift',
    params: { semitones: -2.0 },
  },
  formant_shift: {
    label: 'Formant Shift (Creature)',
    params: { semitones: -4.0 },
  },
  time_stretch: {
    label: 'Time Stretch',
    params: { rate: 1.0 },
  },
  reverb: {
    label: 'Algorithmic Reverb',
    params: { room_size: 0.4, damping: 0.5, wet_level: 0.22, dry_level: 0.88, tail_pad_s: 0.6 },
  },
  convolution: {
    label: 'Convolution IR',
    params: { preset: 'small_room', mix: 0.3, pre_delay_ms: 10.0 },
  },
  delay: {
    label: 'Delay / Slapback',
    params: { delay_ms: 90.0, feedback: 0.25, mix: 0.22 },
  },
  chorus: {
    label: 'Chorus',
    params: { rate_hz: 1.5, depth: 0.3, mix: 0.4 },
  },
  phaser: {
    label: 'Phaser',
    params: { rate_hz: 1.2, depth: 0.5, centre_frequency_hz: 1200, mix: 0.45 },
  },
  ring_mod: {
    label: 'Ring Modulator',
    params: { freq_hz: 180.0, mix: 0.5 },
  },
  auto_pan: {
    label: 'Auto-Pan LFO',
    params: { rate_hz: 2.0, depth: 0.65, phase_deg: 0.0 },
  },
  spectral_denoise: {
    label: 'Spectral Denoise',
    params: { reduction_db: 14.0, sensitivity: 1.5 },
  },
  dc_remove: {
    label: 'DC Blocker (18Hz)',
    params: { freq_hz: 18.0 },
  },
  stereo_width: {
    label: 'Stereo Width (M/S)',
    params: { width: 1.2 },
  },
  stereo_haas: {
    label: 'Haas Widener (Bass-Mono)',
    params: { delay_ms: 12.0, mix: 0.55, mono_below_hz: 160.0 },
  },
  normalize: {
    label: 'Normalize',
    params: { mode: 'peak', target_db: -1.0 },
  },
}

interface Props {
  target: string
  targetLabel: string
  chain: EffectNode[]
  onAdd: (target: string, fxType: EffectType, params: Record<string, any>) => void
  onUpdate: (fxId: string, target: string, patch: { params?: Record<string, any>; enabled?: boolean }) => void
  onDelete: (fxId: string, target: string) => void
}

export const FxRack: React.FC<Props> = ({ target, targetLabel, chain, onAdd, onUpdate, onDelete }) => {
  const [newType, setNewType] = useState<EffectType>('parametric_eq')

  const handleParamChange = (node: EffectNode, key: string, rawVal: string) => {
    const existing = node.params[key]
    let parsed: any = rawVal
    if (typeof existing === 'number') {
      const n = parseFloat(rawVal)
      if (!Number.isNaN(n)) parsed = n
    }
    onUpdate(node.id, target, { params: { [key]: parsed } })
  }

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-300">
          <Sliders className="h-3.5 w-3.5 shrink-0 text-cyan-400" />
          <span className="truncate" title={targetLabel}>{targetLabel} FX Chain</span>
        </div>
        <div className="flex shrink-0 items-center gap-1.5">
          <select
            value={newType}
            onChange={(e) => setNewType(e.target.value as EffectType)}
            className="rounded bg-[#0d1320] border border-studio-border px-2 py-1 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
          >
            {(Object.keys(FX_DEFAULTS) as EffectType[]).map((k) => (
              <option key={k} value={k}>
                {FX_DEFAULTS[k].label}
              </option>
            ))}
          </select>
          <button
            onClick={() => onAdd(target, newType, FX_DEFAULTS[newType].params)}
            className="inline-flex items-center gap-1 rounded bg-cyan-500/20 border border-cyan-500/40 px-2 py-1 text-xs font-medium text-cyan-300 hover:bg-cyan-500/30"
          >
            <Plus className="h-3.5 w-3.5" /> Add
          </button>
        </div>
      </div>

      {chain.length === 0 ? (
        <div className="rounded-lg border border-dashed border-studio-border p-4 text-center text-xs text-slate-500">
          No effects on {targetLabel}. Add EQ, Transient Shaper, Reverb, or Limiter above.
        </div>
      ) : (
        <div className="space-y-2">
          {chain.map((node) => (
            <div
              key={node.id}
              className={`rounded-lg border p-2.5 transition ${
                node.enabled
                  ? 'border-studio-border bg-studio-card'
                  : 'border-slate-800 bg-slate-900/40 opacity-55'
              }`}
            >
              <div className="flex items-center justify-between mb-2">
                <div className="flex items-center gap-2">
                  <button
                    onClick={() => onUpdate(node.id, target, { enabled: !node.enabled })}
                    title={node.enabled ? 'Bypass effect' : 'Enable effect'}
                    className={`rounded p-1 ${
                      node.enabled ? 'bg-emerald-500/20 text-emerald-300' : 'bg-slate-800 text-slate-500'
                    }`}
                  >
                    <Power className="h-3.5 w-3.5" />
                  </button>
                  <span className="text-xs font-semibold text-slate-100">
                    {FX_DEFAULTS[node.type]?.label || node.type}
                  </span>
                  <span className="text-[10px] font-mono text-slate-500">{node.id}</span>
                </div>
                <button
                  onClick={() => onDelete(node.id, target)}
                  className="rounded p-1 text-slate-500 hover:bg-rose-500/20 hover:text-rose-300"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>

              <div className="grid grid-cols-2 gap-2">
                {Object.entries(node.params).map(([k, v]) => {
                  if (Array.isArray(v)) {
                    return (
                      <div key={k} className="col-span-2 text-[11px] font-mono text-slate-400 bg-[#0b101b] rounded p-1.5 overflow-x-auto">
                        {k}: {JSON.stringify(v)}
                      </div>
                    )
                  }
                  return (
                    <label key={k} className="flex flex-col gap-0.5 text-[11px] text-slate-400">
                      <span className="truncate font-mono">{k}</span>
                      <input
                        type={typeof v === 'number' ? 'number' : 'text'}
                        step={typeof v === 'number' ? (Math.abs(v) < 2 ? '0.05' : '0.5') : undefined}
                        key={String(v)}
                        defaultValue={String(v)}
                        onBlur={(e) => handleParamChange(node, k, e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') handleParamChange(node, k, (e.target as HTMLInputElement).value)
                        }}
                        className="rounded bg-[#0b101b] border border-studio-border px-2 py-1 text-xs font-mono text-slate-100 focus:border-cyan-500 focus:outline-none"
                      />
                    </label>
                  )
                })}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
