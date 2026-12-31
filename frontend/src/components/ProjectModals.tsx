import React, { useEffect, useState } from 'react'
import { FolderOpen, Layers3, X } from 'lucide-react'
import { api } from '../api'
import type { SavedProject, SoundSetItem, StudioPayload } from '../types'

const FIELD = 'w-full rounded bg-[#0b101b] border border-studio-border px-2 py-1 text-slate-100'

const Shell: React.FC<{ title: string; icon: React.ReactNode; wide?: boolean; onClose: () => void; children: React.ReactNode }> = ({
  title,
  icon,
  wide,
  onClose,
  children,
}) => (
  <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
    <div
      className={`flex max-h-full w-full flex-col rounded-xl border border-studio-border bg-studio-panel p-5 text-xs shadow-2xl ${
        wide ? 'max-w-3xl' : 'max-w-lg'
      }`}
    >
      <div className="mb-4 flex items-center justify-between">
        <div className="flex items-center gap-2 text-base font-semibold text-slate-100">
          {icon}
          {title}
        </div>
        <button onClick={onClose} aria-label="Close" className="text-slate-400 hover:text-slate-100">
          <X className="h-4 w-4" />
        </button>
      </div>
      {children}
    </div>
  </div>
)

function useSavedProjects(open: boolean): SavedProject[] | null {
  const [projects, setProjects] = useState<SavedProject[] | null>(null)
  useEffect(() => {
    if (!open) return
    setProjects(null)
    void api.listProjects().then(setProjects)
  }, [open])
  return projects
}

/* -------------------- Open Project -------------------- */

export const OpenProjectModal: React.FC<{
  open: boolean
  onClose: () => void
  onOpened: (res: StudioPayload) => void
}> = ({ open, onClose, onOpened }) => {
  const projects = useSavedProjects(open)
  if (!open) return null

  const load = async (filename: string) => {
    onOpened(await api.openProject(filename))
    onClose()
  }

  return (
    <Shell title="Open Project" icon={<FolderOpen className="h-4 w-4 text-cyan-400" />} onClose={onClose}>
      <button
        onClick={() => void api.createProject('New Game SFX').then((res) => (onOpened(res), onClose()))}
        className="mb-3 rounded-lg border border-studio-border bg-studio-card py-1.5 text-slate-200 hover:border-cyan-500/50"
      >
        New Empty Project
      </button>
      <div className="min-h-0 space-y-1.5 overflow-y-auto">
        {projects === null && <div className="p-4 text-center text-slate-500">Loading projects...</div>}
        {projects?.length === 0 && <div className="p-4 text-center text-slate-500">No saved projects yet.</div>}
        {projects?.map((p) => (
          <button
            key={p.filename}
            onClick={() => void load(p.filename)}
            className="flex w-full items-center justify-between gap-3 rounded-lg border border-studio-border bg-studio-card px-3 py-2 text-left hover:border-cyan-500/50"
          >
            <span className="min-w-0">
              <span className="block truncate font-medium text-slate-100">{p.name}</span>
              <span className="block truncate font-mono text-[10px] text-slate-500">
                {p.autosaved ? 'kept automatically' : p.filename} · {p.layers_count} layers
              </span>
            </span>
            <span className="shrink-0 text-right">
              {p.autosaved && (
                <span className="rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-amber-300">UNSAVED</span>
              )}
              <span className="block text-[10px] text-slate-500">{new Date(p.updated_at).toLocaleString()}</span>
            </span>
          </button>
        ))}
      </div>
    </Shell>
  )
}

/* -------------------- Sound Set Export -------------------- */

export const SoundSetModal: React.FC<{
  open: boolean
  onClose: () => void
}> = ({ open, onClose }) => {
  const projects = useSavedProjects(open)
  const [rows, setRows] = useState<Record<string, SoundSetItem>>({})
  const [target, setTarget] = useState(-16)
  const [assetsDir, setAssetsDir] = useState('')
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<Awaited<ReturnType<typeof api.exportSoundSet>> | null>(null)
  const [error, setError] = useState('')

  if (!open) return null

  const saved = projects?.filter((p) => !p.autosaved)
  const picked = Object.values(rows)
  const edit = (file: string, change: Partial<SoundSetItem>) =>
    setRows((r) => ({ ...r, [file]: { ...r[file], ...change } }))
  const toggle = (p: SavedProject) =>
    setRows((r) => {
      const { [p.filename]: existing, ...rest } = r
      if (existing) return rest
      const ui = /ui|button|hover|click/i.test(p.name)
      return {
        ...r,
        [p.filename]: {
          project: p.filename,
          asset_name: p.name,
          category: ui ? 'UI' : 'SFX',
          profile_name: ui ? 'unity_2d_ui' : 'unity_3d_sfx',
          level_db: 0,
          variation_count: ui ? 1 : 4,
        },
      }
    })

  const run = async () => {
    setBusy(true)
    setError('')
    setResult(null)
    try {
      setResult(await api.exportSoundSet(picked, target, assetsDir.trim() || undefined))
    } catch (e: any) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Shell wide title="Export Sound Set" icon={<Layers3 className="h-4 w-4 text-emerald-400" />} onClose={onClose}>
      <p className="mb-3 text-slate-400">
        Pick the sounds that belong together. Level is relative within the set, so hover at -8 stays 8 dB below a click at 0.
      </p>
      <div className="min-h-0 space-y-1.5 overflow-y-auto">
        {!saved && <div className="p-4 text-center text-slate-500">Loading projects...</div>}
        {saved?.length === 0 && <div className="p-4 text-center text-slate-500">Save some projects first, then export them here.</div>}
        {saved?.map((p) => {
          const row = rows[p.filename]
          return (
            <div key={p.filename} className="rounded-lg border border-studio-border bg-studio-card px-3 py-2">
              <label className="flex items-center gap-2 font-medium text-slate-100">
                <input type="checkbox" checked={Boolean(row)} onChange={() => toggle(p)} />
                <span className="truncate">{p.name}</span>
                <span className="truncate font-mono text-[10px] text-slate-500">{p.filename}</span>
              </label>
              {row && (
                <div className="mt-2 grid grid-cols-[1.4fr_1fr_1.2fr_0.7fr_0.6fr] gap-2 text-[10px] text-slate-400">
                  <label>
                    Asset name
                    <input className={FIELD} value={row.asset_name} onChange={(e) => edit(p.filename, { asset_name: e.target.value })} />
                  </label>
                  <label>
                    Folder
                    <input className={FIELD} value={row.category} onChange={(e) => edit(p.filename, { category: e.target.value })} />
                  </label>
                  <label>
                    Type
                    <select
                      className={FIELD}
                      value={row.profile_name}
                      onChange={(e) => edit(p.filename, { profile_name: e.target.value })}
                    >
                      <option value="unity_3d_sfx">3D sound</option>
                      <option value="unity_2d_ui">UI (2D)</option>
                      <option value="unity_ambience_loop">Ambience loop</option>
                      <option value="unity_voice">Voice</option>
                    </select>
                  </label>
                  <label>
                    Level (dB)
                    <input
                      className={FIELD}
                      type="number"
                      min={-40}
                      max={20}
                      value={row.level_db}
                      onChange={(e) => edit(p.filename, { level_db: Number(e.target.value) })}
                    />
                  </label>
                  <label>
                    Takes
                    <input
                      className={FIELD}
                      type="number"
                      min={1}
                      max={24}
                      value={row.variation_count}
                      onChange={(e) => edit(p.filename, { variation_count: Number(e.target.value) })}
                    />
                  </label>
                </div>
              )}
            </div>
          )
        })}
      </div>

      <div className="mt-3 grid grid-cols-[8rem_1fr] gap-3 text-slate-400">
        <label>
          Loudness (LUFS)
          <input className={`mt-1 ${FIELD}`} type="number" min={-40} max={-8} value={target} onChange={(e) => setTarget(Number(e.target.value))} />
        </label>
        <label>
          Unity Assets folder (optional)
          <input
            className={`mt-1 font-mono ${FIELD}`}
            value={assetsDir}
            onChange={(e) => setAssetsDir(e.target.value)}
            placeholder="C:\MyUnityGame\Assets"
          />
        </label>
      </div>
      <button
        disabled={busy || picked.length === 0}
        onClick={() => void run()}
        className="mt-4 rounded-lg bg-emerald-500 py-2 font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
      >
        {busy ? 'Exporting...' : `Export ${picked.length} sound${picked.length === 1 ? '' : 's'}`}
      </button>
      {error && <div className="mt-3 rounded-lg border border-rose-500/40 bg-rose-500/10 p-2 text-rose-200">{error}</div>}
      {result && (
        <div className="mt-3 rounded-lg border border-emerald-500/30 bg-emerald-950/20 p-3">
          <div className="font-semibold text-emerald-300">
            Exported {result.count} files at {result.set_level_lufs} LUFS
          </div>
          {result.lowered_for && (
            <div className="mt-1 text-slate-300">
              The whole set was lowered to keep the balance: "{result.lowered_for}" is too spiky to go louder cleanly.
            </div>
          )}
          <div className="mt-1 break-all font-mono text-[11px] text-slate-400">
            {[...new Set(result.sounds.map((s) => s.output_directory))].join('\n')}
          </div>
        </div>
      )}
    </Shell>
  )
}
