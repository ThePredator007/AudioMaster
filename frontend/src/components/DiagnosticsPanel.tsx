import React from 'react'
import { Activity, AlertTriangle, CheckCircle2, Info, Scissors } from 'lucide-react'
import type { AcousticMetrics } from '../types'

const BAND_LABELS: Record<string, string> = {
  sub_20_60: 'Sub 20-60',
  bass_60_250: 'Bass 60-250',
  low_mid_250_500: 'LowMid 250-500',
  mid_500_2k: 'Mid 500-2k',
  upper_mid_2k_4k: 'HiMid 2k-4k',
  presence_4k_8k: 'Pres 4k-8k',
  air_8k_20k: 'Air 8k-20k',
}

interface Props {
  metrics: AcousticMetrics | null
  onCutResonance: (freqHz: number) => void
}

export const DiagnosticsPanel: React.FC<Props> = ({ metrics, onCutResonance }) => {
  if (!metrics) {
    return (
      <div className="p-4 text-center text-xs text-slate-500">
        Click Render &amp; Inspect to compute acoustic telemetry.
      </div>
    )
  }

  const tpDanger = metrics.true_peak_dbtp > -0.2
  const monoDanger = metrics.channels >= 2 && metrics.mono_correlation < 0.35

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-2">
        <MetricCard label="Integrated LUFS" value={`${metrics.integrated_lufs.toFixed(1)}`} unit="LUFS" />
        <MetricCard
          label="True Peak"
          value={`${metrics.true_peak_dbtp.toFixed(2)}`}
          unit="dBTP"
          warn={tpDanger}
        />
        <MetricCard label="Crest Factor" value={`${metrics.crest_factor_db.toFixed(1)}`} unit="dB" />
        <MetricCard
          label="Mono Corr (3D)"
          value={`${metrics.mono_correlation.toFixed(2)}`}
          unit="r"
          warn={monoDanger}
        />
        <MetricCard label="Active Duration" value={`${metrics.active_duration_ms.toFixed(0)}`} unit="ms" />
        <MetricCard label="Centroid" value={`${Math.round(metrics.spectral_centroid_hz)}`} unit="Hz" />
      </div>

      {/* 7-Band Energy Balance */}
      <div className="rounded-lg border border-studio-border bg-studio-card p-3">
        <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-300">
          <Activity className="h-3.5 w-3.5 text-violet-400" />
          <span>7-Band Spectral Energy</span>
        </div>
        <div className="space-y-1.5">
          {Object.entries(metrics.band_energy_db).map(([key, db]) => {
            const pct = Math.max(2, Math.min(100, ((db + 45) / 45) * 100))
            return (
              <div key={key} className="grid grid-cols-[100px_1fr_44px] items-center gap-2 text-[11px]">
                <span className="font-mono text-slate-400">{BAND_LABELS[key] || key}</span>
                <div className="h-2 w-full overflow-hidden rounded-full bg-[#0b101b]">
                  <div
                    className="h-full rounded-full bg-gradient-to-r from-cyan-500 via-violet-500 to-fuchsia-500"
                    style={{ width: `${pct}%` }}
                  />
                </div>
                <span className="text-right font-mono text-slate-300">{db.toFixed(1)}</span>
              </div>
            )
          })}
        </div>
      </div>

      {/* Resonant Peaks with One-Click Notch Fix */}
      {metrics.resonant_peaks.length > 0 && (
        <div className="rounded-lg border border-studio-border bg-studio-card p-3">
          <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-300">
            Detected Resonances
          </div>
          <div className="space-y-1.5">
            {metrics.resonant_peaks.map((pk, idx) => (
              <div
                key={`${pk.freq_hz}_${idx}`}
                className="flex items-center justify-between rounded bg-[#0c1220] px-2 py-1.5 text-xs"
              >
                <span className="font-mono text-rose-300">
                  {Math.round(pk.freq_hz)} Hz <span className="text-slate-400">(+{pk.prominence_db} dB)</span>
                </span>
                <button
                  onClick={() => onCutResonance(pk.freq_hz)}
                  className="inline-flex items-center gap-1 rounded bg-rose-500/20 border border-rose-500/40 px-2 py-0.5 text-[11px] font-medium text-rose-200 hover:bg-rose-500/35"
                >
                  <Scissors className="h-3 w-3" /> Cut Notch
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Auto Diagnostics */}
      <div className="space-y-1.5">
        {metrics.diagnostics.map((d, i) => {
          const clean = d.startsWith('CLEAN')
          const info = d.startsWith('INFO')
          return (
            <div
              key={i}
              className={`flex items-start gap-2 rounded-lg border p-2.5 text-xs ${
                clean
                  ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-200'
                  : info
                    ? 'border-sky-500/30 bg-sky-500/10 text-sky-200'
                    : 'border-amber-500/30 bg-amber-500/10 text-amber-200'
              }`}
            >
              {clean ? (
                <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-400" />
              ) : info ? (
                <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-sky-400" />
              ) : (
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" />
              )}
              <span>{d}</span>
            </div>
          )
        })}
      </div>
    </div>
  )
}

const MetricCard: React.FC<{ label: string; value: string; unit: string; warn?: boolean }> = ({
  label,
  value,
  unit,
  warn,
}) => (
  <div
    className={`rounded-lg border p-2.5 ${
      warn ? 'border-rose-500/50 bg-rose-950/30' : 'border-studio-border bg-studio-card'
    }`}
  >
    <div className="text-[10px] uppercase tracking-wider text-slate-400">{label}</div>
    <div className="mt-0.5 flex items-baseline gap-1">
      <span className={`text-base font-bold font-mono ${warn ? 'text-rose-300' : 'text-slate-100'}`}>
        {value}
      </span>
      <span className="text-[10px] font-mono text-slate-400">{unit}</span>
    </div>
  </div>
)
