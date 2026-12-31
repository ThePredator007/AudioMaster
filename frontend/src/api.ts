import type {
  EffectType,
  LayerRole,
  LibraryCategory,
  LibrarySampleItem,
  MasterStyle,
  RenderInfo,
  SavedProject,
  SoundSetItem,
  StudioPayload,
  SynthEngineType,
  TemplateInfo,
  VariationItem,
} from './types'

async function req<T>(url: string, options?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...(options?.headers || {}) },
    ...options,
  })
  if (!res.ok) {
    let msg = res.statusText
    try {
      const data = await res.json()
      msg = data.detail || msg
    } catch {
      // ignore
    }
    throw new Error(msg)
  }
  return res.json() as Promise<T>
}

export const api = {
  getState: () => req<StudioPayload>('/api/state'),
  getTemplates: () => req<TemplateInfo[]>('/api/templates'),
  getUnityProfiles: () => req<Record<string, any>>('/api/unity-profiles'),

  loadTemplate: (template_id: string) =>
    req<StudioPayload>('/api/project/template', {
      method: 'POST',
      body: JSON.stringify({ template_id, actor: 'user' }),
    }),

  createProject: (name: string) =>
    req<StudioPayload>('/api/project/create', {
      method: 'POST',
      body: JSON.stringify({ name, actor: 'user' }),
    }),

  saveProject: (filename?: string) =>
    req<{ saved_path: string; filename: string }>('/api/project/save', {
      method: 'POST',
      body: JSON.stringify({ filename, actor: 'user' }),
    }),

  listProjects: () => req<SavedProject[]>('/api/projects'),

  openProject: (path_or_name: string) =>
    req<StudioPayload>('/api/project/open', {
      method: 'POST',
      body: JSON.stringify({ path_or_name, actor: 'user' }),
    }),

  exportSoundSet: (sounds: SoundSetItem[], target_lufs: number, unity_project_assets_dir?: string) =>
    req<{
      set_level_lufs: number
      lowered_for: string | null
      count: number
      sounds: Array<{ project: string; output_directory: string }>
    }>('/api/export/sound-set', {
      method: 'POST',
      body: JSON.stringify({ sounds, target_lufs, unity_project_assets_dir, actor: 'user' }),
    }),

  installUnityHelper: (unity_project_assets_dir: string) =>
    req<{ installed_to: string }>('/api/unity/install-helper', {
      method: 'POST',
      body: JSON.stringify({ unity_project_assets_dir, actor: 'user' }),
    }),

  alignHit: (layerId: string, at_ms: number, hit: 'loudest' | 'first') =>
    req<StudioPayload & { offset_ms: number }>(`/api/layers/${layerId}/align-hit`, {
      method: 'POST',
      body: JSON.stringify({ at_ms, hit, actor: 'user' }),
    }),

  undo: () =>
    req<StudioPayload>('/api/project/undo', {
      method: 'POST',
      body: JSON.stringify({ actor: 'user' }),
    }),

  redo: () =>
    req<StudioPayload>('/api/project/redo', {
      method: 'POST',
      body: JSON.stringify({ actor: 'user' }),
    }),

  saveSnapshot: (name: string, note = '') =>
    req<StudioPayload>('/api/snapshots/save', {
      method: 'POST',
      body: JSON.stringify({ name, note, actor: 'user' }),
    }),

  restoreSnapshot: (name: string) =>
    req<StudioPayload>('/api/snapshots/restore', {
      method: 'POST',
      body: JSON.stringify({ name, actor: 'user' }),
    }),

  addSynthLayer: (payload: {
    name: string
    engine: SynthEngineType
    role: LayerRole
    duration_ms: number
    offset_ms?: number
    params?: Record<string, any>
  }) =>
    req<StudioPayload>('/api/layers/synth', {
      method: 'POST',
      body: JSON.stringify({ ...payload, actor: 'user' }),
    }),

  uploadSample: async (file: File): Promise<StudioPayload> => {
    const fd = new FormData()
    fd.append('file', file)
    const res = await fetch('/api/assets/upload', { method: 'POST', body: fd })
    if (!res.ok) throw new Error('Failed to upload audio sample')
    return res.json()
  },

  updateLayer: (layerId: string, updates: Record<string, any>) =>
    req<StudioPayload>(`/api/layers/${layerId}`, {
      method: 'PATCH',
      body: JSON.stringify({ updates, actor: 'user' }),
    }),

  duplicateLayer: (layerId: string, offset_delta_ms = 25) =>
    req<StudioPayload>(`/api/layers/${layerId}/duplicate`, {
      method: 'POST',
      body: JSON.stringify({ offset_delta_ms, actor: 'user' }),
    }),

  deleteLayer: (layerId: string) =>
    req<StudioPayload>(`/api/layers/${layerId}?actor=user`, { method: 'DELETE' }),

  addFx: (target: string, fx_type: EffectType, params: Record<string, any> = {}) =>
    req<StudioPayload>('/api/fx', {
      method: 'POST',
      body: JSON.stringify({ target, fx_type, params, actor: 'user' }),
    }),

  updateFx: (fxId: string, target: string, patch: { params?: Record<string, any>; enabled?: boolean }) =>
    req<StudioPayload>(`/api/fx/${fxId}`, {
      method: 'PATCH',
      body: JSON.stringify({ target, ...patch, actor: 'user' }),
    }),

  deleteFx: (fxId: string, target: string) =>
    req<StudioPayload>(`/api/fx/${fxId}?target=${encodeURIComponent(target)}&actor=user`, {
      method: 'DELETE',
    }),

  updateMaster: (patch: Record<string, any>) =>
    req<StudioPayload>('/api/master', {
      method: 'PATCH',
      body: JSON.stringify({ ...patch, actor: 'user' }),
    }),

  configureLoop: (enabled: boolean, crossfade_ms = 150) =>
    req<StudioPayload>('/api/loop', {
      method: 'POST',
      body: JSON.stringify({ enabled, crossfade_ms, actor: 'user' }),
    }),

  renderInspect: (target = 'master', start_ms?: number, end_ms?: number) =>
    req<RenderInfo>('/api/render/inspect', {
      method: 'POST',
      body: JSON.stringify({ target, start_ms, end_ms, actor: 'user' }),
    }),

  generateVariations: (count: number, intensity: 'subtle' | 'medium' | 'wild', base_seed: number) =>
    req<{ batch_id: string; count: number; variations: VariationItem[] }>('/api/variations', {
      method: 'POST',
      body: JSON.stringify({ count, intensity, base_seed, actor: 'user' }),
    }),

  exportUnity: (payload: {
    profile_name: string
    category: string
    asset_name?: string
    variation_count: number
    variation_intensity: 'subtle' | 'medium' | 'wild'
    format_override?: string
    bit_depth: 16 | 24
    unity_project_assets_dir?: string
  }) =>
    req<any>('/api/export/unity', {
      method: 'POST',
      body: JSON.stringify({ ...payload, actor: 'user' }),
    }),

  addSampleByPath: (asset_path: string, name?: string, role: LayerRole = 'body') =>
    req<StudioPayload>('/api/layers/sample', {
      method: 'POST',
      body: JSON.stringify({ asset_path, name, role, copy_to_workspace: false, actor: 'user' }),
    }),

  autoTrimLayer: (layerId: string) =>
    req<StudioPayload>(`/api/layers/${layerId}/auto-trim`, {
      method: 'POST',
      body: JSON.stringify({ actor: 'user' }),
    }),

  sliceLayer: (layerId: string) =>
    req<StudioPayload & { slices_created: number }>(`/api/layers/${layerId}/slice`, {
      method: 'POST',
      body: JSON.stringify({ actor: 'user' }),
    }),

  autoMaster: (style: MasterStyle) =>
    req<StudioPayload & { notes: string[] }>('/api/master/auto', {
      method: 'POST',
      body: JSON.stringify({ style, replace_existing_master_fx: true, actor: 'user' }),
    }),

  matchReferenceEq: (reference_path: string, target = 'master', strength = 0.65) =>
    req<StudioPayload & { report: any }>('/api/master/match-eq', {
      method: 'POST',
      body: JSON.stringify({ reference_path, target, strength, actor: 'user' }),
    }),

  libraryCategories: () => req<LibraryCategory[]>('/api/library/categories'),

  librarySearch: (params: {
    q?: string
    category?: string
    is_loop?: boolean
    channels?: number
    max_duration_ms?: number
    limit?: number
  }) => {
    const sp = new URLSearchParams()
    if (params.q) sp.set('q', params.q)
    if (params.category) sp.set('category', params.category)
    if (params.is_loop !== undefined) sp.set('is_loop', String(params.is_loop))
    if (params.channels !== undefined) sp.set('channels', String(params.channels))
    if (params.max_duration_ms !== undefined) sp.set('max_duration_ms', String(params.max_duration_ms))
    sp.set('limit', String(params.limit ?? 50))
    sp.set('group_takes', 'true')
    return req<{ total: number; count: number; items: LibrarySampleItem[] }>(`/api/library/search?${sp.toString()}`)
  },

  libraryScan: () =>
    req<any>('/api/library/scan', {
      method: 'POST',
      body: JSON.stringify({}),
    }),

  libraryAddRoot: (folder: string) =>
    req<any>('/api/library/roots', {
      method: 'POST',
      body: JSON.stringify({ folder, scan: true }),
    }),
}
