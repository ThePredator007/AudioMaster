"""Unified high-level service layer shared by both FastAPI REST API and MCP Server."""

from __future__ import annotations

import copy
from pathlib import Path
import shutil
from typing import Any, Literal
import uuid

from backend.engine.analyzer import analyze_audio, compare_audio_ab, render_diagnostic_png
from backend.engine.editing import detect_onsets_ms, find_active_bounds_ms, find_hit_ms, load_audio_file, save_audio_file
from backend.engine.exporter import UNITY_PROFILES, UnityProfileName, export_for_unity, loudest_clean_lufs
from backend.engine.external_gen import generate_external_sfx
from backend.engine.library import SFXLibraryIndex
from backend.engine.mastering import (
    MasterStyle,
    batch_process_folder,
    build_auto_master_chain,
    compute_reference_eq_match,
)
from backend.engine.param_specs import reject_unknown_keys, validate_fx_params, validate_synth_params
from backend.engine.renderer import compute_waveform_peaks, render_project, render_single_layer
from backend.engine.templates import build_template, list_templates
from backend.engine.variations import generate_variations
from backend.models.project import (
    AutomationPoint,
    EffectNode,
    EffectType,
    ExternalAISource,
    Layer,
    LayerAutomation,
    LayerEnvelope,
    LayerRole,
    LoopConfig,
    Project,
    SampleSource,
    SynthEngineType,
    SynthSource,
    short_id,
)
from backend.state.store import ProjectStore

ActorType = Literal["user", "ai", "system"]

LAYER_FIELDS = ("name", "role", "offset_ms", "gain_db", "pan", "mute", "solo", "phase_invert")
SAMPLE_SOURCE_FIELDS = ("trim_start_ms", "trim_end_ms", "zero_crossing_snap", "reverse", "playback_rate", "takes")
SOUND_SET_FIELDS = ("project", "asset_name", "category", "profile_name", "level_db", "variation_count")
UNITY_HELPER_DIR = Path(__file__).resolve().parent / "unity"
SYNTH_SOURCE_FIELDS = ("engine", "duration_ms", "seed", "params")


class AudioMasterService:
    """High-level AudioMaster operations backing REST, WebSocket, and MCP."""

    def __init__(self, store: ProjectStore | None = None) -> None:
        self.store = store or ProjectStore()
        self.library = SFXLibraryIndex(self.store.data_dir / "sfx_library.sqlite3")

    # ---- Project & Lifecycle ----

    def get_state(self) -> dict[str, Any]:
        return self.store.get_full_payload()

    def create_project(
        self,
        name: str = "New Game SFX",
        description: str = "",
        sample_rate: int = 48000,
        channels: Literal[1, 2] = 2,
        actor: ActorType = "user",
    ) -> dict[str, Any]:
        proj = Project(name=name, description=description, sample_rate=sample_rate, channels=channels)
        self.store.replace_project(proj, action="Project created", details=name, actor=actor)
        return self.store.get_full_payload()

    def load_template(self, template_id: str, actor: ActorType = "user") -> dict[str, Any]:
        proj = build_template(template_id)
        self.store.replace_project(proj, action="Template loaded", details=f"{template_id} ({proj.name})", actor=actor)
        return self.store.get_full_payload()

    def list_templates(self) -> list[dict[str, str]]:
        return list_templates()

    def save_project(self, filename: str | None = None, actor: ActorType = "user") -> dict[str, Any]:
        path = self.store.save_project_file(filename)
        self.store._log_activity("Project saved", path.name, actor=actor)
        return {"saved_path": str(path.resolve()), "filename": path.name}

    def open_project(self, path_or_name: str, actor: ActorType = "user") -> dict[str, Any]:
        self.store.open_project_file(path_or_name, actor=actor)
        return self.store.get_full_payload()

    def list_projects(self) -> list[dict[str, Any]]:
        return self.store.list_saved_projects()

    def undo(self, actor: ActorType = "user") -> dict[str, Any]:
        ok = self.store.undo(actor=actor)
        return {"undone": ok, **self.store.get_full_payload()}

    def redo(self, actor: ActorType = "user") -> dict[str, Any]:
        ok = self.store.redo(actor=actor)
        return {"redone": ok, **self.store.get_full_payload()}

    def save_snapshot(self, name: str, note: str = "", actor: ActorType = "user") -> dict[str, Any]:
        snap = self.store.save_snapshot(name=name, note=note, actor=actor)
        return {"snapshot": snap.name, "created_at": snap.created_at, **self.store.get_full_payload()}

    def restore_snapshot(self, name: str, actor: ActorType = "user") -> dict[str, Any]:
        self.store.restore_snapshot(name=name, actor=actor)
        return self.store.get_full_payload()

    # ---- Layer Management ----

    def import_asset_file(self, src_path: str | Path, copy_to_workspace: bool = True) -> Path:
        p = Path(src_path).resolve()
        if not p.exists():
            raise FileNotFoundError(f"Audio asset not found: {p}")
        if not copy_to_workspace:
            return p
        dest_name = f"{p.stem}_{uuid.uuid4().hex[:6]}{p.suffix}"
        dest = self.store.assets_dir / dest_name
        shutil.copy2(p, dest)
        return dest.resolve()

    def add_sample_layer(
        self,
        asset_path: str,
        name: str | None = None,
        role: LayerRole = "body",
        offset_ms: float = 0.0,
        gain_db: float = 0.0,
        pan: float = 0.0,
        trim_start_ms: float = 0.0,
        trim_end_ms: float | None = None,
        zero_crossing_snap: bool = True,
        reverse: bool = False,
        playback_rate: float = 1.0,
        copy_to_workspace: bool = False,
        actor: ActorType = "user",
    ) -> dict[str, Any]:
        resolved = self.import_asset_file(asset_path, copy_to_workspace=copy_to_workspace)
        original = str(Path(asset_path).resolve())
        takes = [s["path"] for s in self.library.find_round_robin_siblings(original) if s["path"] != original]
        layer = Layer(
            name=name or Path(asset_path).stem,
            role=role,
            offset_ms=offset_ms,
            gain_db=gain_db,
            pan=pan,
            source=SampleSource(
                asset_path=str(resolved),
                trim_start_ms=trim_start_ms,
                trim_end_ms=trim_end_ms,
                zero_crossing_snap=zero_crossing_snap,
                reverse=reverse,
                playback_rate=playback_rate,
                takes=takes,
            ),
        )
        self.store.mutate(
            lambda p: p.layers.append(layer),
            action="Sample layer added",
            details=f"{layer.name} ({resolved.name})",
            actor=actor,
        )
        return {"layer": layer.model_dump(mode="json"), **self.store.get_full_payload()}

    def add_synth_layer(
        self,
        name: str,
        engine: SynthEngineType = "osc",
        role: LayerRole = "body",
        duration_ms: float = 400.0,
        offset_ms: float = 0.0,
        gain_db: float = 0.0,
        pan: float = 0.0,
        seed: int = 42,
        params: dict[str, Any] | None = None,
        actor: ActorType = "user",
    ) -> dict[str, Any]:
        layer = Layer(
            name=name,
            role=role,
            offset_ms=offset_ms,
            gain_db=gain_db,
            pan=pan,
            source=SynthSource(
                engine=engine,
                duration_ms=duration_ms,
                seed=seed,
                params=validate_synth_params(engine, params),
            ),
        )
        self.store.mutate(
            lambda p: p.layers.append(layer),
            action="Synth layer added",
            details=f"{name} ({engine}, {duration_ms}ms)",
            actor=actor,
        )
        return {"layer": layer.model_dump(mode="json"), **self.store.get_full_payload()}

    async def add_external_ai_layer(
        self,
        prompt: str,
        name: str | None = None,
        role: LayerRole = "body",
        provider: str = "elevenlabs",
        duration_seconds: float | None = None,
        offset_ms: float = 0.0,
        gain_db: float = 0.0,
        actor: ActorType = "user",
    ) -> dict[str, Any]:
        out_path = await generate_external_sfx(
            prompt=prompt,
            output_dir=self.store.assets_dir,
            provider=provider,
            duration_seconds=duration_seconds,
        )
        layer = Layer(
            name=name or f"AI: {prompt[:24]}",
            role=role,
            offset_ms=offset_ms,
            gain_db=gain_db,
            source=ExternalAISource(
                provider=provider,
                prompt=prompt,
                asset_path=str(out_path.resolve()),
            ),
        )
        self.store.mutate(
            lambda p: p.layers.append(layer),
            action="External AI layer generated",
            details=f"{provider}: {prompt[:48]}",
            actor=actor,
        )
        return {"layer": layer.model_dump(mode="json"), **self.store.get_full_payload()}

    def update_layer(
        self,
        layer_id: str,
        updates: dict[str, Any],
        actor: ActorType = "user",
    ) -> dict[str, Any]:
        def _apply(proj: Project) -> Layer:
            lyr = next((l for l in proj.layers if l.id == layer_id), None)
            if lyr is None:
                raise KeyError(f"Layer '{layer_id}' not found")
            reject_unknown_keys(updates, (*LAYER_FIELDS, "envelope", "source"), "layer field")
            for k in LAYER_FIELDS:
                if k in updates and updates[k] is not None:
                    setattr(lyr, k, updates[k])
            if "envelope" in updates and isinstance(updates["envelope"], dict):
                reject_unknown_keys(updates["envelope"], LayerEnvelope.model_fields, "envelope field")
                merged = {**lyr.envelope.model_dump(), **updates["envelope"]}
                lyr.envelope = LayerEnvelope.model_validate(merged)
            if "source" in updates and isinstance(updates["source"], dict):
                src_upd = updates["source"]
                is_synth = isinstance(lyr.source, SynthSource)
                reject_unknown_keys(
                    src_upd,
                    SYNTH_SOURCE_FIELDS if is_synth else SAMPLE_SOURCE_FIELDS,
                    "synth source field" if is_synth else "sample source field",
                )
                if is_synth:
                    if "engine" in src_upd:
                        lyr.source.engine = src_upd["engine"]
                    if "duration_ms" in src_upd:
                        lyr.source.duration_ms = src_upd["duration_ms"]
                    if "seed" in src_upd:
                        lyr.source.seed = src_upd["seed"]
                    if "params" in src_upd:
                        new_params = validate_synth_params(lyr.source.engine, src_upd["params"])
                        lyr.source.params = {**lyr.source.params, **new_params}
                else:
                    missing = [t for t in src_upd.get("takes") or [] if not Path(t).is_file()]
                    if missing:
                        raise FileNotFoundError(f"Take not found: {missing[0]}")
                    for sk in SAMPLE_SOURCE_FIELDS:
                        if sk in src_upd:
                            setattr(lyr.source, sk, src_upd[sk])
            return lyr

        lyr = self.store.mutate(
            _apply,
            action="Layer updated",
            details=f"{layer_id}: {', '.join(updates.keys())}",
            actor=actor,
        )
        return {"layer": lyr.model_dump(mode="json"), **self.store.get_full_payload()}

    def trim_sample_layer(
        self,
        layer_id: str,
        trim_start_ms: float = 0.0,
        trim_end_ms: float | None = None,
        zero_crossing_snap: bool = True,
        reverse: bool | None = None,
        playback_rate: float | None = None,
        fade_in_ms: float | None = None,
        fade_out_ms: float | None = None,
        actor: ActorType = "user",
    ) -> dict[str, Any]:
        updates: dict[str, Any] = {
            "source": {
                "trim_start_ms": trim_start_ms,
                "trim_end_ms": trim_end_ms,
                "zero_crossing_snap": zero_crossing_snap,
            }
        }
        if reverse is not None:
            updates["source"]["reverse"] = reverse
        if playback_rate is not None:
            updates["source"]["playback_rate"] = playback_rate
        env_upd: dict[str, Any] = {}
        if fade_in_ms is not None:
            env_upd["fade_in_ms"] = fade_in_ms
        if fade_out_ms is not None:
            env_upd["fade_out_ms"] = fade_out_ms
        if env_upd:
            updates["envelope"] = env_upd
        return self.update_layer(layer_id, updates, actor=actor)

    def align_layer_hit(
        self,
        layer_id: str,
        at_ms: float,
        hit: str | int = "loudest",
        actor: ActorType = "user",
    ) -> dict[str, Any]:
        """Move a layer so that one of its hits lands exactly at at_ms (e.g. an animation frame)."""
        if isinstance(hit, str) and hit not in ("loudest", "first"):
            if not hit.isdigit():
                raise ValueError("hit must be 'loudest', 'first', or a hit number starting at 1")
            hit = int(hit)
        lyr = self.store.find_layer(layer_id)
        hit_ms = find_hit_ms(render_single_layer(lyr, self.store.project.sample_rate).audio, self.store.project.sample_rate, hit)
        offset = round(at_ms - hit_ms, 2)
        if offset < 0:
            raise ValueError(
                f"This hit comes {hit_ms:.0f} ms into the layer, so it cannot land at {at_ms:.0f} ms. "
                f"Cut at least {-offset:.0f} ms from the start (trim_start_ms) or choose a later time."
            )
        res = self.update_layer(layer_id, {"offset_ms": offset}, actor=actor)
        return {"hit_in_layer_ms": hit_ms, "offset_ms": offset, "lands_at_ms": at_ms, **res}

    def set_layer_automation(
        self,
        layer_id: str,
        volume_db: list[dict[str, Any]] | None = None,
        pitch_semitones: list[dict[str, Any]] | None = None,
        filter_cutoff_hz: list[dict[str, Any]] | None = None,
        filter_q: float | None = None,
        filter_type: Literal["lowpass", "highpass", "bandpass"] | None = None,
        actor: ActorType = "user",
    ) -> dict[str, Any]:
        def _apply(proj: Project) -> Layer:
            lyr = next((l for l in proj.layers if l.id == layer_id), None)
            if lyr is None:
                raise KeyError(f"Layer '{layer_id}' not found")
            auto = lyr.automation
            if volume_db is not None:
                auto.volume_db = [AutomationPoint.model_validate(pt) for pt in volume_db]
            if pitch_semitones is not None:
                auto.pitch_semitones = [AutomationPoint.model_validate(pt) for pt in pitch_semitones]
            if filter_cutoff_hz is not None:
                auto.filter_cutoff_hz = [AutomationPoint.model_validate(pt) for pt in filter_cutoff_hz]
            if filter_q is not None:
                auto.filter_q = filter_q
            if filter_type is not None:
                auto.filter_type = filter_type
            lyr.automation = LayerAutomation.model_validate(auto.model_dump())
            return lyr

        lyr = self.store.mutate(_apply, action="Automation updated", details=layer_id, actor=actor)
        return {"layer": lyr.model_dump(mode="json"), **self.store.get_full_payload()}

    def remove_layer(self, layer_id: str, actor: ActorType = "user") -> dict[str, Any]:
        def _apply(proj: Project) -> str:
            idx = next((i for i, l in enumerate(proj.layers) if l.id == layer_id), None)
            if idx is None:
                raise KeyError(f"Layer '{layer_id}' not found")
            removed = proj.layers.pop(idx)
            return removed.name

        name = self.store.mutate(_apply, action="Layer removed", details=layer_id, actor=actor)
        return {"removed": name, **self.store.get_full_payload()}

    def duplicate_layer(self, layer_id: str, offset_delta_ms: float = 0.0, actor: ActorType = "user") -> dict[str, Any]:
        def _apply(proj: Project) -> Layer:
            orig = next((l for l in proj.layers if l.id == layer_id), None)
            if orig is None:
                raise KeyError(f"Layer '{layer_id}' not found")
            dup = copy.deepcopy(orig)
            dup.id = short_id("lyr")
            dup.name = f"{orig.name} Copy"
            dup.offset_ms = max(0.0, orig.offset_ms + offset_delta_ms)
            for fx in dup.fx_chain:
                fx.id = short_id("fx")
            proj.layers.append(dup)
            return dup

        dup = self.store.mutate(_apply, action="Layer duplicated", details=layer_id, actor=actor)
        return {"layer": dup.model_dump(mode="json"), **self.store.get_full_payload()}

    # ---- Surgical DSP & FX Chain ----

    def add_fx(
        self,
        target: str,
        fx_type: EffectType,
        params: dict[str, Any] | None = None,
        name: str | None = None,
        index: int | None = None,
        actor: ActorType = "user",
    ) -> dict[str, Any]:
        node = EffectNode(type=fx_type, name=name or fx_type, params=validate_fx_params(fx_type, params))

        def _apply(proj: Project) -> EffectNode:
            chain = proj.master_bus.fx_chain if target == "master" else next(
                (l.fx_chain for l in proj.layers if l.id == target), None
            )
            if chain is None:
                raise KeyError(f"FX target '{target}' not found")
            if index is None or index >= len(chain):
                chain.append(node)
            else:
                chain.insert(max(0, index), node)
            return node

        self.store.mutate(_apply, action="FX added", details=f"{target} + {fx_type}", actor=actor)
        return {"fx": node.model_dump(mode="json"), **self.store.get_full_payload()}

    def update_fx(
        self,
        target: str,
        fx_id: str,
        params: dict[str, Any] | None = None,
        enabled: bool | None = None,
        name: str | None = None,
        actor: ActorType = "user",
    ) -> dict[str, Any]:
        def _apply(proj: Project) -> EffectNode:
            chain = proj.master_bus.fx_chain if target == "master" else next(
                (l.fx_chain for l in proj.layers if l.id == target), None
            )
            if chain is None:
                raise KeyError(f"FX target '{target}' not found")
            node = next((n for n in chain if n.id == fx_id), None)
            if node is None:
                raise KeyError(f"FX node '{fx_id}' not found on '{target}'")
            if params is not None:
                node.params = {**node.params, **validate_fx_params(node.type, params)}
            if enabled is not None:
                node.enabled = enabled
            if name is not None:
                node.name = name
            return node

        node = self.store.mutate(_apply, action="FX updated", details=f"{target}/{fx_id}", actor=actor)
        return {"fx": node.model_dump(mode="json"), **self.store.get_full_payload()}

    def remove_fx(self, target: str, fx_id: str, actor: ActorType = "user") -> dict[str, Any]:
        def _apply(proj: Project) -> str:
            chain = proj.master_bus.fx_chain if target == "master" else next(
                (l.fx_chain for l in proj.layers if l.id == target), None
            )
            if chain is None:
                raise KeyError(f"FX target '{target}' not found")
            idx = next((i for i, n in enumerate(chain) if n.id == fx_id), None)
            if idx is None:
                raise KeyError(f"FX node '{fx_id}' not found")
            removed = chain.pop(idx)
            return removed.type

        removed_type = self.store.mutate(_apply, action="FX removed", details=f"{target} - {fx_id}", actor=actor)
        return {"removed": removed_type, **self.store.get_full_payload()}

    def reorder_fx(self, target: str, ordered_fx_ids: list[str], actor: ActorType = "user") -> dict[str, Any]:
        def _apply(proj: Project) -> None:
            chain = proj.master_bus.fx_chain if target == "master" else next(
                (l.fx_chain for l in proj.layers if l.id == target), None
            )
            if chain is None:
                raise KeyError(f"FX target '{target}' not found")
            by_id = {n.id: n for n in chain}
            new_chain = [by_id[i] for i in ordered_fx_ids if i in by_id]
            for n in chain:
                if n.id not in ordered_fx_ids:
                    new_chain.append(n)
            chain[:] = new_chain

        self.store.mutate(_apply, action="FX reordered", details=target, actor=actor)
        return self.store.get_full_payload()

    def update_master(
        self,
        gain_db: float | None = None,
        target_lufs: float | None = None,
        clear_target_lufs: bool = False,
        ceiling_dbtp: float | None = None,
        channels: Literal[1, 2] | None = None,
        sample_rate: int | None = None,
        name: str | None = None,
        actor: ActorType = "user",
    ) -> dict[str, Any]:
        def _apply(proj: Project) -> None:
            if gain_db is not None:
                proj.master_bus.gain_db = gain_db
            if clear_target_lufs:
                proj.master_bus.target_lufs = None
            elif target_lufs is not None:
                proj.master_bus.target_lufs = target_lufs
            if ceiling_dbtp is not None:
                proj.master_bus.ceiling_dbtp = ceiling_dbtp
            if channels is not None:
                proj.channels = channels
            if sample_rate is not None:
                proj.sample_rate = sample_rate
            if name is not None:
                proj.name = name

        self.store.mutate(_apply, action="Master updated", details="Master bus settings changed", actor=actor)
        return self.store.get_full_payload()

    def configure_loop(
        self,
        enabled: bool,
        crossfade_ms: float = 150.0,
        target_duration_ms: float | None = None,
        actor: ActorType = "user",
    ) -> dict[str, Any]:
        def _apply(proj: Project) -> None:
            proj.loop_config = LoopConfig(
                enabled=enabled,
                crossfade_ms=crossfade_ms,
                target_duration_ms=target_duration_ms,
            )

        self.store.mutate(
            _apply,
            action="Loop configured",
            details=f"enabled={enabled}, xfade={crossfade_ms}ms",
            actor=actor,
        )
        return self.store.get_full_payload()

    # ---- AI Ears: Render, Listen, See & Compare ----

    def render_and_inspect(
        self,
        target: str = "master",
        start_ms: float | None = None,
        end_ms: float | None = None,
        actor: ActorType = "user",
    ) -> dict[str, Any]:
        proj = self.store.project
        region = (start_ms, end_ms) if (start_ms is not None and end_ms is not None and end_ms > start_ms) else None
        audio, sr, layer_results = render_project(proj, target=target, region_ms=region)
        metrics = analyze_audio(audio, sr, loop_enabled=(target == "master" and proj.loop_config.enabled and region is None))

        tag = f"{proj.id}_{target}_{uuid.uuid4().hex[:6]}"
        wav_path = self.store.renders_dir / f"{tag}.wav"
        png_path = self.store.renders_dir / f"{tag}_inspect.png"
        save_audio_file(wav_path, audio, sr, subtype="PCM_16")
        title = f"{proj.name} [{target}]" + (f" ({start_ms:.0f}-{end_ms:.0f}ms)" if region else "")
        render_diagnostic_png(audio, sr, metrics, png_path, title=title)

        layer_peaks = {
            lid: {
                "duration_ms": round(lr.duration_ms, 2),
                "offset_ms": round((lr.offset_samples / sr) * 1000.0, 2),
                "peaks": lr.waveform_peaks,
            }
            for lid, lr in layer_results.items()
        }

        info = {
            "render_id": tag,
            "target": target,
            "region_ms": list(region) if region else None,
            "audio_path": str(wav_path.resolve()),
            "audio_url": f"/files/renders/{wav_path.name}",
            "spectrogram_path": str(png_path.resolve()),
            "spectrogram_url": f"/files/renders/{png_path.name}",
            "master_peaks": compute_waveform_peaks(audio, 220),
            "layer_waveforms": layer_peaks,
            "metrics": metrics,
        }
        if target == "master" and region is None:
            self.store.set_last_render_info(info)
        self.store.prune_renders()
        if actor == "ai":
            self.store._log_activity(
                "AI inspected audio",
                f"{target} | {metrics['integrated_lufs']} LUFS | TP {metrics['true_peak_dbtp']} dBTP",
                actor="ai",
            )
        return info

    def compare_snapshots_ab(
        self,
        snapshot_a: str,
        snapshot_b: str = "current",
        actor: ActorType = "user",
    ) -> dict[str, Any]:
        proj = self.store.project
        if snapshot_a not in proj.snapshots:
            raise KeyError(f"Snapshot '{snapshot_a}' not found. Available: {list(proj.snapshots.keys())}")
        proj_a = Project.model_validate({**proj.snapshots[snapshot_a].state, "snapshots": {}})
        if snapshot_b == "current":
            proj_b = proj
            label_b = "current"
        else:
            if snapshot_b not in proj.snapshots:
                raise KeyError(f"Snapshot '{snapshot_b}' not found.")
            proj_b = Project.model_validate({**proj.snapshots[snapshot_b].state, "snapshots": {}})
            label_b = snapshot_b

        audio_a, sr, _ = render_project(proj_a, target="master")
        audio_b, _, _ = render_project(proj_b, target="master")

        tag = f"ab_{uuid.uuid4().hex[:6]}"
        out_png = self.store.renders_dir / f"{tag}.png"
        wav_a = self.store.renders_dir / f"{tag}_a.wav"
        wav_b = self.store.renders_dir / f"{tag}_b.wav"
        save_audio_file(wav_a, audio_a, sr, subtype="PCM_16")
        save_audio_file(wav_b, audio_b, sr, subtype="PCM_16")

        res = compare_audio_ab(audio_a, audio_b, sr, snapshot_a, label_b, out_png)
        self.store.prune_renders()
        res["audio_a_path"] = str(wav_a.resolve())
        res["audio_b_path"] = str(wav_b.resolve())
        res["comparison_url"] = f"/files/renders/{out_png.name}"
        if actor == "ai":
            self.store._log_activity("AI A/B compare", f"{snapshot_a} vs {label_b}", actor="ai")
        return res

    # ---- Game Dev Production ----

    def generate_variations(
        self,
        count: int = 5,
        intensity: Literal["subtle", "medium", "wild"] = "medium",
        base_seed: int = 2026,
        overrides: dict[str, Any] | None = None,
        actor: ActorType = "user",
    ) -> dict[str, Any]:
        batch_id = f"vars_{uuid.uuid4().hex[:6]}"
        out_dir = self.store.renders_dir / batch_id
        items = generate_variations(
            self.store.project,
            output_dir=out_dir,
            count=count,
            intensity=intensity,
            base_seed=base_seed,
            overrides=overrides,
        )
        for it in items:
            it["audio_url"] = f"/files/renders/{batch_id}/{it['filename']}"
        self.store.prune_renders()
        self.store._log_activity("Variations generated", f"{count}x ({intensity})", actor=actor)
        return {"batch_id": batch_id, "count": len(items), "variations": items}

    def list_unity_profiles(self) -> dict[str, Any]:
        return UNITY_PROFILES

    def export_unity(
        self,
        profile_name: UnityProfileName = "unity_3d_sfx",
        category: str = "Combat",
        asset_name: str | None = None,
        variation_count: int = 1,
        variation_intensity: Literal["subtle", "medium", "wild"] = "medium",
        variation_seed: int = 2026,
        format_override: Literal["wav", "ogg", "mp3", "flac"] | None = None,
        bit_depth: Literal[16, 24] = 16,
        unity_project_assets_dir: str | None = None,
        target_lufs: float | None = None,
        level_offset_db: float = 0.0,
        actor: ActorType = "user",
    ) -> dict[str, Any]:
        res = export_for_unity(
            project=self.store.project,
            output_root=self.store.exports_dir,
            profile_name=profile_name,
            category=category,
            asset_name=asset_name,
            variation_count=variation_count,
            variation_intensity=variation_intensity,
            variation_seed=variation_seed,
            format_override=format_override,
            bit_depth=bit_depth,
            unity_project_assets_dir=unity_project_assets_dir,
            target_lufs=target_lufs,
            level_offset_db=level_offset_db,
        )
        self.store._log_activity(
            "Exported for Unity",
            f"{profile_name} ({res['count']} files -> {category})",
            actor=actor,
        )
        return res

    def export_sound_set(
        self,
        sounds: list[dict[str, Any]],
        target_lufs: float = -16.0,
        variation_intensity: Literal["subtle", "medium", "wild"] = "subtle",
        unity_project_assets_dir: str | None = None,
        actor: ActorType = "user",
    ) -> dict[str, Any]:
        """Export several saved projects at levels that keep the balance asked for between them.

        level_db is relative to the set: hover -8 and click 0 leaves hover 8 dB quieter. If one sound is
        too spiky to reach its level cleanly, the whole set comes down instead of that sound alone.
        """
        if not sounds:
            raise ValueError("sounds is empty: list at least one saved project")
        plan = []
        for item in sounds:
            reject_unknown_keys(item, SOUND_SET_FIELDS, "sound set field")
            if not item.get("project"):
                raise ValueError("Each sound needs a 'project' (a saved project's file name, or 'current')")
            proj = self.store.project if item["project"] == "current" else self.store.read_project_file(item["project"])
            profile = item.get("profile_name") or "unity_3d_sfx"
            if profile not in UNITY_PROFILES:
                raise ValueError(f"Unknown profile '{profile}'. Available: {', '.join(UNITY_PROFILES)}")
            level = float(item.get("level_db") or 0.0)
            if not -40.0 <= level <= 20.0:
                raise ValueError("level_db must be between -40 and 20")
            limit = loudest_clean_lufs(proj, profile)
            if limit <= -70.0:
                raise ValueError(f"'{proj.name}' is silent, so it cannot be levelled")
            plan.append((item, proj, profile, level, limit))

        # The lowest common level that every sound can reach without being flattened
        base = min(target_lufs, *(limit - level for *_, level, limit in plan))
        held_back = min(plan, key=lambda p: p[4] - p[3])[1].name if base < target_lufs - 0.1 else None
        exports = []
        for item, proj, profile, level, _ in plan:
            res = export_for_unity(
                project=proj,
                output_root=self.store.exports_dir,
                profile_name=profile,
                category=item.get("category") or "SFX",
                asset_name=item.get("asset_name"),
                variation_count=int(item.get("variation_count") or 1),
                variation_intensity=variation_intensity,
                unity_project_assets_dir=unity_project_assets_dir,
                target_lufs=max(-60.0, min(-5.0, base + level)),
            )
            exports.append({"project": proj.name, "level_db": level, **res})
        count = sum(e["count"] for e in exports)
        self.store._log_activity("Sound set exported", f"{len(exports)} sounds, {count} files", actor=actor)
        return {
            "set_level_lufs": round(base, 1),
            "lowered_for": held_back,
            "count": count,
            "sounds": exports,
        }

    def install_unity_helper(self, unity_project_assets_dir: str, actor: ActorType = "user") -> dict[str, Any]:
        """Copy the AudioMaster scripts into a Unity project (Assets/AudioMaster)."""
        assets = Path(unity_project_assets_dir).resolve()
        if assets.name != "Assets" and (assets / "Assets").is_dir():
            assets = assets / "Assets"
        if assets.name != "Assets" or not (assets.parent / "ProjectSettings").is_dir():
            raise ValueError(f"Not a Unity project's Assets folder: {assets}")
        written = []
        for src in sorted(p for p in UNITY_HELPER_DIR.rglob("*") if p.is_file()):
            dest = assets / "AudioMaster" / src.relative_to(UNITY_HELPER_DIR)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
            written.append(str(dest))
        self.store._log_activity("Unity helper installed", str(assets / "AudioMaster"), actor=actor)
        return {"installed_to": str(assets / "AudioMaster"), "files": written}

    # ---- Precision Foley: Onset Detection, Auto-Trim & Auto-Slicing ----

    def detect_layer_onsets(
        self,
        layer_id: str,
        threshold_db: float = -28.0,
        min_gap_ms: float = 80.0,
    ) -> dict[str, Any]:
        lyr = self.store.find_layer(layer_id)
        sr = self.store.project.sample_rate
        if isinstance(lyr.source, (SampleSource, ExternalAISource)):
            audio, _ = load_audio_file(lyr.source.asset_path, target_sr=sr)
        else:
            audio = render_single_layer(lyr, sr).audio
        onsets = detect_onsets_ms(audio, sr, threshold_db=threshold_db, min_gap_ms=min_gap_ms)
        return {"layer_id": layer_id, "count": len(onsets), "onsets": onsets}

    def auto_trim_layer_silence(
        self,
        layer_id: str,
        threshold_db: float = -52.0,
        head_pad_ms: float = 1.5,
        tail_pad_ms: float = 30.0,
        actor: ActorType = "user",
    ) -> dict[str, Any]:
        lyr = self.store.find_layer(layer_id)
        if not isinstance(lyr.source, (SampleSource, ExternalAISource)):
            raise ValueError("auto_trim_layer_silence only applies to sample/external_ai layers")
        sr = self.store.project.sample_rate
        audio, _ = load_audio_file(lyr.source.asset_path, target_sr=sr)
        start_ms, end_ms = find_active_bounds_ms(
            audio,
            sr,
            threshold_db=threshold_db,
            head_pad_ms=head_pad_ms,
            tail_pad_ms=tail_pad_ms,
        )
        res = self.trim_sample_layer(
            layer_id=layer_id,
            trim_start_ms=start_ms,
            trim_end_ms=end_ms,
            zero_crossing_snap=True,
            actor=actor,
        )
        return {"trim_start_ms": start_ms, "trim_end_ms": end_ms, **res}

    def slice_layer_by_onsets(
        self,
        layer_id: str,
        threshold_db: float = -28.0,
        min_gap_ms: float = 80.0,
        max_slices: int = 8,
        actor: ActorType = "user",
    ) -> dict[str, Any]:
        lyr = self.store.find_layer(layer_id)
        if not isinstance(lyr.source, (SampleSource, ExternalAISource)):
            raise ValueError("slice_layer_by_onsets requires a sample/external_ai layer")
        sr = self.store.project.sample_rate
        audio, _ = load_audio_file(lyr.source.asset_path, target_sr=sr)
        onsets = detect_onsets_ms(audio, sr, threshold_db=threshold_db, min_gap_ms=min_gap_ms)[:max_slices]
        if not onsets:
            return {"slices_created": 0, "layers": [], **self.store.get_full_payload()}

        created: list[dict[str, Any]] = []

        def _apply(proj: Project) -> None:
            for idx, on in enumerate(onsets, start=1):
                new_lyr = Layer(
                    name=f"{lyr.name} Slice {idx:02d}",
                    role=lyr.role,
                    offset_ms=0.0,
                    gain_db=lyr.gain_db,
                    pan=lyr.pan,
                    mute=(idx > 1),  # Solo-ready: mute subsequent slices initially so they don't stack
                    source=SampleSource(
                        asset_path=lyr.source.asset_path,
                        trim_start_ms=on["time_ms"],
                        trim_end_ms=on["suggested_end_ms"],
                        zero_crossing_snap=True,
                    ),
                )
                proj.layers.append(new_lyr)
                created.append(new_lyr.model_dump(mode="json"))

        self.store.mutate(
            _apply,
            action="Layer sliced by onsets",
            details=f"{lyr.name} -> {len(onsets)} slices",
            actor=actor,
        )
        return {"slices_created": len(created), "layers": created, **self.store.get_full_payload()}

    # ---- AI Mastering Assistant, Reference EQ Match & Batch Processing ----

    def auto_master(
        self,
        style: MasterStyle = "game_sfx_punchy",
        replace_existing_master_fx: bool = True,
        actor: ActorType = "user",
    ) -> dict[str, Any]:
        proj = self.store.project
        chain, target_lufs, ceiling_dbtp, notes = build_auto_master_chain(proj, style=style)

        def _apply(p: Project) -> None:
            if replace_existing_master_fx:
                p.master_bus.fx_chain = chain
            else:
                p.master_bus.fx_chain.extend(chain)
            p.master_bus.target_lufs = target_lufs
            p.master_bus.ceiling_dbtp = ceiling_dbtp

        self.store.mutate(
            _apply,
            action="AI Auto-Master applied",
            details=f"style={style} ({len(chain)} FX nodes)",
            actor=actor,
        )
        return {
            "style": style,
            "target_lufs": target_lufs,
            "ceiling_dbtp": ceiling_dbtp,
            "notes": notes,
            **self.store.get_full_payload(),
        }

    def match_reference_eq(
        self,
        reference_path: str,
        target: str = "master",
        strength: float = 0.65,
        actor: ActorType = "user",
    ) -> dict[str, Any]:
        proj = self.store.project
        src_audio, sr, _ = render_project(proj, target=target)
        ref_audio, _ = load_audio_file(reference_path, target_sr=sr)
        eq_node, report = compute_reference_eq_match(src_audio, ref_audio, sr, strength=strength)

        def _apply(p: Project) -> None:
            chain = p.master_bus.fx_chain if target == "master" else next(
                (l.fx_chain for l in p.layers if l.id == target), None
            )
            if chain is None:
                raise KeyError(f"Target '{target}' not found")
            chain.insert(0, eq_node)

        self.store.mutate(
            _apply,
            action="Reference Match EQ applied",
            details=f"{Path(reference_path).name} -> {target} (strength={strength})",
            actor=actor,
        )
        return {"fx": eq_node.model_dump(mode="json"), "report": report, **self.store.get_full_payload()}

    def batch_process(
        self,
        input_dir: str,
        output_dir: str,
        unity_profile: UnityProfileName = "unity_3d_sfx",
        use_current_master_fx: bool = True,
        max_files: int = 100,
        actor: ActorType = "user",
    ) -> dict[str, Any]:
        fx_chain = list(self.store.project.master_bus.fx_chain) if use_current_master_fx else []
        res = batch_process_folder(
            input_dir=input_dir,
            output_dir=output_dir,
            fx_chain=fx_chain,
            unity_profile=unity_profile,
            max_files=max_files,
        )
        self.store._log_activity(
            "Batch folder processed",
            f"{res['count']} files ({unity_profile})",
            actor=actor,
        )
        return res

    # ---- Local SFX Library Browser & Acoustic Inspection ----

    def library_roots(self) -> list[dict[str, Any]]:
        return self.library.list_roots()

    def library_add_root(self, folder: str, label: str | None = None, scan: bool = True) -> dict[str, Any]:
        return self.library.add_root(folder=folder, label=label, scan=scan)

    def library_scan(self, target_root: str | None = None) -> dict[str, Any]:
        return self.library.scan_roots(target_root=target_root, read_headers=True)

    def library_categories(self) -> list[dict[str, Any]]:
        return self.library.get_categories()

    def library_search(
        self,
        query: str = "",
        category: str | None = None,
        is_loop: bool | None = None,
        channels: int | None = None,
        min_duration_ms: float | None = None,
        max_duration_ms: float | None = None,
        limit: int = 30,
        offset: int = 0,
        group_takes: bool = False,
    ) -> dict[str, Any]:
        return self.library.search(
            query=query,
            category=category,
            is_loop=is_loop,
            channels=channels,
            min_duration_ms=min_duration_ms,
            max_duration_ms=max_duration_ms,
            limit=limit,
            offset=offset,
            group_takes=group_takes,
        )

    def library_inspect_sample(self, sample_path: str) -> dict[str, Any]:
        """Inspect any raw library WAV (metrics + spectrogram PNG + round-robin siblings) before importing."""
        p = Path(sample_path).resolve()
        audio, sr = load_audio_file(p)
        is_loop = "loop" in p.stem.lower()
        metrics = analyze_audio(audio, sr, loop_enabled=is_loop)
        tag = f"lib_{uuid.uuid4().hex[:8]}"
        png_path = self.store.renders_dir / f"{tag}_inspect.png"
        render_diagnostic_png(audio, sr, metrics, png_path, title=f"Library: {p.name}")
        self.store.prune_renders()
        siblings = self.library.find_round_robin_siblings(str(p))
        return {
            "sample_path": str(p),
            "filename": p.name,
            "spectrogram_path": str(png_path.resolve()),
            "spectrogram_url": f"/files/renders/{png_path.name}",
            "metrics": metrics,
            "round_robin_siblings": siblings,
        }
