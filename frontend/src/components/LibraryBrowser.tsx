import React, { useCallback, useEffect, useState } from 'react'
import { FolderPlus, Play, Plus, RefreshCw, Search, Wand2 } from 'lucide-react'
import { api } from '../api'
import type { LibraryCategory, LibrarySampleItem } from '../types'

interface Props {
  onAuditionUrl: (url: string) => void
  onAddLayer: (samplePath: string, name: string) => void
  onMatchEq: (samplePath: string, name: string) => void
}

export const LibraryBrowser: React.FC<Props> = ({ onAuditionUrl, onAddLayer, onMatchEq }) => {
  const [categories, setCategories] = useState<LibraryCategory[]>([])
  const [items, setItems] = useState<LibrarySampleItem[]>([])
  const [total, setTotal] = useState(0)
  const [query, setQuery] = useState('')
  const [category, setCategory] = useState('')
  const [loopsOnly, setLoopsOnly] = useState(false)
  const [monoOnly, setMonoOnly] = useState(false)
  const [loading, setLoading] = useState(false)
  const [scanning, setScanning] = useState(false)
  const [newFolder, setNewFolder] = useState('')
  const [showAddFolder, setShowAddFolder] = useState(false)

  const loadCategories = useCallback(async () => {
    try {
      const cats = await api.libraryCategories()
      setCategories(cats)
    } catch {
      // ignore
    }
  }, [])

  const runSearch = useCallback(async () => {
    setLoading(true)
    try {
      const res = await api.librarySearch({
        q: query.trim() || undefined,
        category: category || undefined,
        is_loop: loopsOnly ? true : undefined,
        channels: monoOnly ? 1 : undefined,
        limit: 45,
      })
      setItems(res.items)
      setTotal(res.total)
    } finally {
      setLoading(false)
    }
  }, [query, category, loopsOnly, monoOnly])

  useEffect(() => {
    void loadCategories()
  }, [loadCategories])

  useEffect(() => {
    const t = window.setTimeout(() => void runSearch(), 180)
    return () => window.clearTimeout(t)
  }, [runSearch])

  const handleScan = async () => {
    setScanning(true)
    try {
      await api.libraryScan()
      await loadCategories()
      await runSearch()
    } finally {
      setScanning(false)
    }
  }

  const handleAddFolder = async () => {
    if (!newFolder.trim()) return
    setScanning(true)
    try {
      await api.libraryAddRoot(newFolder.trim())
      setNewFolder('')
      setShowAddFolder(false)
      await loadCategories()
      await runSearch()
    } finally {
      setScanning(false)
    }
  }

  return (
    <div className="space-y-3 text-xs">
      <div className="flex items-center justify-between gap-1.5">
        <span className="font-semibold text-slate-200">
          SFX Library <span className="font-mono text-cyan-400">({total.toLocaleString()})</span>
        </span>
        <div className="flex items-center gap-1">
          <button
            onClick={() => setShowAddFolder((v) => !v)}
            title="Add Local SFX Folder"
            className="rounded border border-studio-border bg-studio-card p-1 text-slate-300 hover:border-cyan-500/40"
          >
            <FolderPlus className="h-3.5 w-3.5" />
          </button>
          <button
            disabled={scanning}
            onClick={() => void handleScan()}
            title="Rescan Library Index"
            className="rounded border border-studio-border bg-studio-card p-1 text-slate-300 hover:border-cyan-500/40"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${scanning ? 'animate-spin text-cyan-400' : ''}`} />
          </button>
        </div>
      </div>

      {showAddFolder && (
        <div className="flex gap-1.5">
          <input
            value={newFolder}
            onChange={(e) => setNewFolder(e.target.value)}
            placeholder="C:\Path\To\SFX_Pack"
            className="flex-1 rounded bg-[#0a0f1a] border border-studio-border px-2 py-1 font-mono text-[11px]"
          />
          <button
            onClick={() => void handleAddFolder()}
            className="rounded bg-cyan-500 px-2.5 py-1 font-semibold text-slate-950"
          >
            Index
          </button>
        </div>
      )}

      {/* Search & Filters */}
      <div className="space-y-2">
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-500" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search sword, footstep grass, kılıç, çimen..."
            className="w-full rounded-lg border border-studio-border bg-[#0a0f1a] pl-8 pr-2.5 py-1.5 text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
          />
        </div>

        <select
          value={category}
          onChange={(e) => setCategory(e.target.value)}
          className="w-full rounded-lg border border-studio-border bg-[#0a0f1a] px-2.5 py-1.5 text-xs text-slate-200"
        >
          <option value="">All Categories ({categories.length})</option>
          {categories.map((c) => (
            <option key={c.category} value={c.category}>
              {c.category} ({c.count})
            </option>
          ))}
        </select>

        <div className="flex items-center gap-2">
          <button
            onClick={() => setLoopsOnly((v) => !v)}
            className={`rounded-full border px-2.5 py-0.5 text-[11px] ${
              loopsOnly
                ? 'border-emerald-400/60 bg-emerald-500/20 text-emerald-200'
                : 'border-studio-border bg-studio-card text-slate-400'
            }`}
          >
            Loops Only
          </button>
          <button
            onClick={() => setMonoOnly((v) => !v)}
            className={`rounded-full border px-2.5 py-0.5 text-[11px] ${
              monoOnly
                ? 'border-cyan-400/60 bg-cyan-500/20 text-cyan-200'
                : 'border-studio-border bg-studio-card text-slate-400'
            }`}
          >
            Mono (3D)
          </button>
        </div>
      </div>

      {/* Results */}
      <div className="space-y-1.5">
        {loading && items.length === 0 ? (
          <div className="p-4 text-center text-slate-500">Searching library...</div>
        ) : items.length === 0 ? (
          <div className="rounded-lg border border-dashed border-studio-border p-4 text-center text-slate-500">
            No matching SFX found. Try clearing filters or adding a local folder.
          </div>
        ) : (
          items.map((it) => {
            const previewUrl = `/api/library/preview?path=${encodeURIComponent(it.path)}`
            const cleanName = it.filename.replace(/\.[^.]+$/, '')
            return (
              <div
                key={it.path}
                className="rounded-lg border border-studio-border bg-studio-card p-2 hover:border-cyan-500/40"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="truncate font-mono text-[11px] font-medium text-slate-100" title={it.filename}>
                      {it.filename}
                    </div>
                    <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[10px] text-slate-400">
                      <span className="rounded bg-[#0a0f1a] px-1.5 py-0.5 text-cyan-300/90">{it.category}</span>
                      {it.duration_ms != null && <span className="font-mono">{Math.round(it.duration_ms)}ms</span>}
                      {it.channels != null && <span>{it.channels === 1 ? 'Mono' : 'Stereo'}</span>}
                      {it.is_loop && <span className="text-emerald-400 font-semibold">LOOP</span>}
                      {it.takes > 1 && (
                        <span className="text-violet-300" title="Real recordings of this sound; variations use a different one each time">
                          {it.takes} takes
                        </span>
                      )}
                    </div>
                  </div>
                  <div className="flex shrink-0 items-center gap-1">
                    <button
                      onClick={() => onAuditionUrl(previewUrl)}
                      title="Audition Sample"
                      className="rounded bg-cyan-500/20 p-1.5 text-cyan-300 hover:bg-cyan-500/35"
                    >
                      <Play className="h-3 w-3" />
                    </button>
                    <button
                      onClick={() => onAddLayer(it.path, cleanName)}
                      title="Add to Timeline as Layer"
                      className="rounded bg-emerald-500/20 p-1.5 text-emerald-300 hover:bg-emerald-500/35"
                    >
                      <Plus className="h-3 w-3" />
                    </button>
                    <button
                      onClick={() => onMatchEq(it.path, cleanName)}
                      title="Match Current Project EQ to This Reference"
                      className="rounded bg-violet-500/20 p-1.5 text-violet-300 hover:bg-violet-500/35"
                    >
                      <Wand2 className="h-3 w-3" />
                    </button>
                  </div>
                </div>
              </div>
            )
          })
        )}
      </div>
    </div>
  )
}
