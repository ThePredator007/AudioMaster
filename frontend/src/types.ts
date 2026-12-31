export type LayerRole = 'transient' | 'body' | 'tail' | 'sweetener' | 'ambience' | 'ui' | 'custom'

export type SynthEngineType =
  | 'osc'
  | 'fm'
  | 'noise'
  | 'sub_impact'
  | 'modal'
  | 'karplus'
  | 'granular_impact'
  | 'drone_pad'

export type EffectType =
  | 'parametric_eq'
  | 'transient_shaper'
  | 'compressor'
  | 'multiband_comp'
  | 'limiter'
  | 'gate'
  | 'distortion'
  | 'exciter'
  | 'sub_enhancer'
  | 'bitcrusher_lofi'
  | 'pitch_shift'
  | 'formant_shift'
  | 'time_stretch'
  | 'reverb'
  | 'convolution'
  | 'delay'
  | 'chorus'
  | 'phaser'
  | 'ring_mod'
  | 'auto_pan'
  | 'spectral_denoise'
  | 'dc_remove'
  | 'stereo_width'
  | 'stereo_haas'
  | 'normalize'

export type MasterStyle =
  | 'game_sfx_punchy'
  | 'game_ui_clean'
  | 'game_ambience_loop'
  | 'cinematic_heavy'
  | 'retro_psx'

export interface LibraryCategory {
  category: string
  count: number
  loops: number
}

export interface LibrarySampleItem {
  path: string
  filename: string
  category: string
  subcategory: string
  is_loop: boolean
  rr_group: string
  rr_index: number
  duration_ms: number | null
  sample_rate: number | null
  channels: number | null
  file_size: number
  takes: number
}

export interface EffectNode {
  id: string
  type: EffectType
  name?: string | null
  enabled: boolean
  params: Record<string, any>
}

export interface LayerEnvelope {
  fade_in_ms: number
  fade_in_curve: 'linear' | 'exp' | 'log' | 'scurve'
  fade_out_ms: number
  fade_out_curve: 'linear' | 'exp' | 'log' | 'scurve'
}

export interface SampleSource {
  kind: 'sample' | 'external_ai'
  asset_path: string
  trim_start_ms: number
  trim_end_ms: number | null
  zero_crossing_snap: boolean
  reverse: boolean
  playback_rate: number
  takes?: string[]
  provider?: string
  prompt?: string
}

export interface SynthSource {
  kind: 'synth'
  engine: SynthEngineType
  duration_ms: number
  seed: number
  params: Record<string, any>
}

export interface Layer {
  id: string
  name: string
  role: LayerRole
  source: SampleSource | SynthSource
  offset_ms: number
  gain_db: number
  pan: number
  mute: boolean
  solo: boolean
  phase_invert: boolean
  envelope: LayerEnvelope
  fx_chain: EffectNode[]
}

export interface LoopConfig {
  enabled: boolean
  crossfade_ms: number
  target_duration_ms: number | null
}

export interface MasterBus {
  gain_db: number
  fx_chain: EffectNode[]
  target_lufs: number | null
  ceiling_dbtp: number
}

export interface ProjectSnapshot {
  name: string
  created_at: string
  note: string
}

export interface Project {
  id: string
  name: string
  description: string
  sample_rate: number
  channels: 1 | 2
  layers: Layer[]
  master_bus: MasterBus
  loop_config: LoopConfig
  snapshots: Record<string, ProjectSnapshot>
  updated_at: string
}

export interface ActivityEntry {
  id: string
  timestamp: string
  actor: 'user' | 'ai' | 'system'
  action: string
  details: string
}

export interface AcousticMetrics {
  sample_rate: number
  channels: number
  duration_ms: number
  active_duration_ms: number
  leading_silence_ms: number
  trailing_silence_ms: number
  peak_dbfs: number
  true_peak_dbtp: number
  rms_dbfs: number
  integrated_lufs: number
  short_term_max_lufs: number
  crest_factor_db: number
  dc_offset: number
  clip_sample_count: number
  clip_timestamps_ms: number[]
  mono_correlation: number
  spectral_centroid_hz: number
  spectral_rolloff_hz: number
  spectral_flatness: number
  band_energy_db: Record<string, number>
  resonant_peaks: Array<{ freq_hz: number; prominence_db: number; harsh: boolean }>
  loop_seam?: {
    amplitude_jump: number
    slope_mismatch: number
    edge_rms_diff_db: number
  } | null
  diagnostics: string[]
}

export interface RenderInfo {
  render_id: string
  target: string
  region_ms: [number, number] | null
  audio_path: string
  audio_url: string
  spectrogram_path: string
  spectrogram_url: string
  master_peaks: number[]
  layer_waveforms: Record<
    string,
    {
      duration_ms: number
      offset_ms: number
      peaks: number[]
    }
  >
  metrics: AcousticMetrics
}

export interface StudioPayload {
  project: Project
  can_undo: boolean
  can_redo: boolean
  activity: ActivityEntry[]
  last_render: RenderInfo | null
}

export interface SavedProject {
  filename: string
  autosaved: boolean
  id: string
  name: string
  layers_count: number
  updated_at: string
}

export interface SoundSetItem {
  project: string
  asset_name: string
  category: string
  profile_name: string
  level_db: number
  variation_count: number
}

export interface TemplateInfo {
  id: string
  name: string
  description: string
  layers: string
}

export interface VariationItem {
  index: number
  seed: number
  filename: string
  path: string
  audio_url: string
  duration_ms: number
  integrated_lufs: number
  true_peak_dbtp: number
  crest_factor_db: number
}
