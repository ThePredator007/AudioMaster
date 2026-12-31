"""AudioMaster MCP Server (Claude Desktop, Claude Code & Antigravity compatible).

Supports live synchronization with a running AudioMaster Studio Backend (via HTTP) so the user
watches every AI audio edit happen live in the Web Studio UI, with automatic fallback to an
embedded local AudioMasterService if the backend isn't running.
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote

from dotenv import load_dotenv
import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
import mcp.types as types

from backend.engine.exporter import UnityProfileName
from backend.engine.mastering import MasterStyle
from backend.engine.param_specs import FX_PARAM_SPECS, SYNTH_PARAM_SPECS, describe_specs
from backend.models.project import EffectType, LayerRole, SynthEngineType
from backend.errors import friendly_error
from backend.services import AudioMasterService

load_dotenv()

FX_ADD_DESCRIPTION = (
    "Add a surgical DSP effect to 'master' or a specific layer_id. Unknown parameter names and out-of-range "
    "values are rejected. Parameters per fx_type (default [range]):\n" + describe_specs(FX_PARAM_SPECS)
)
SYNTH_DESCRIPTION = (
    "Add a procedural game SFX synth layer. Unknown parameter names and out-of-range values are rejected. "
    "Parameters per engine (default [range]; *_end_hz defaults to the start value):\n"
    + describe_specs(SYNTH_PARAM_SPECS)
)

API_BASE_URL = os.environ.get("AUDIOMASTER_API_URL", "http://127.0.0.1:8765").rstrip("/")


def _seg(value: str) -> str:
    """Encode an id for use as one URL path segment."""
    return quote(value, safe="")


class StudioBridge:
    """Routes MCP actions to the live Studio Backend when running, else uses local engine."""

    def __init__(self, api_url: str | None = None, local_service: AudioMasterService | None = None) -> None:
        self.api_url = (api_url or API_BASE_URL).rstrip("/")
        self._local_service = local_service

    @property
    def local(self) -> AudioMasterService:
        if self._local_service is None:
            self._local_service = AudioMasterService()
        return self._local_service

    def _live_backend_available(self) -> bool:
        if self._local_service is not None and os.environ.get("AUDIOMASTER_MCP_FORCE_LOCAL") == "1":
            return False
        try:
            with httpx.Client(timeout=0.45) as client:
                r = client.get(f"{self.api_url}/api/health")
                return r.status_code == 200
        except Exception:
            return False

    def call_http(
        self,
        method: str,
        path: str,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        query = {k: v for k, v in (params or {}).items() if v is not None} or None
        with httpx.Client(timeout=90.0) as client:
            resp = client.request(method, f"{self.api_url}{path}", json=json_body, params=query)
            if resp.status_code >= 400:
                detail = resp.text
                try:
                    detail = resp.json().get("detail", detail)
                except Exception:
                    pass
                raise RuntimeError(f"AudioMaster API error ({resp.status_code}): {detail}")
            return resp.json()

    def dispatch(
        self,
        method: str,
        path: str,
        json_body: dict[str, Any] | None,
        local_fn: Any,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        try:
            if self._live_backend_available():
                return self.call_http(method, path, json_body, params)
            return local_fn()
        except Exception as exc:
            # ToolError text reaches the model; any other exception is reported without its reason
            raise ToolError(friendly_error(exc)) from exc


def create_mcp_server(local_service: AudioMasterService | None = None) -> MCPServer:
    bridge = StudioBridge(local_service=local_service)

    mcp = MCPServer(
        name="AudioMaster",
        title="AudioMaster — AI-First Game SFX & Mastering Studio",
        instructions=(
            "AudioMaster lets you design, layer, surgically edit, listen to, visually inspect, and master "
            "game sound effects (SFX) down to millisecond and single-Hz precision.\n\n"
            "RECOMMENDED CLOSED-LOOP WORKFLOW:\n"
            "1. Start from a template (`template_load`), existing project, procedural synth (`layer_add_synth`), "
            "or local WAV/MP3 (`layer_add_sample`).\n"
            "2. Save an initial A/B baseline (`snapshot_save(name='v0_raw')`).\n"
            "3. Call `audio_render_and_inspect` to get:\n"
            "   - `audio_path` (WAV file — if your host supports reading/listening to audio files, listen to it directly!)\n"
            "   - Diagnostic 3-panel Spectrogram + Waveform + Attack-Zoom PNG (also returned inline as an image)\n"
            "   - Exact DSP telemetry (LUFS, True Peak, Crest Factor, 7-band balance, resonant peaks, clipping, mono correlation).\n"
            "4. Make surgical adjustments: `fx_add` (parametric_eq, transient_shaper, compressor, distortion, reverb, etc.), "
            "`layer_update` (ms offset, gain, pan), `layer_set_automation` (pitch/filter/volume curves), `sample_trim`.\n"
            "5. Re-inspect (`audio_render_and_inspect`) or A/B compare (`audio_compare_ab`) until diagnostics are clean and sound feels right.\n"
            "6. Produce game-ready alt-takes (`variations_generate`) and export directly for Unity (`export_unity`)."
        ),
    )

    def _json_str(data: Any) -> str:
        return json.dumps(data, indent=2, ensure_ascii=False)

    # ---------------- Project & Lifecycle Tools ----------------

    @mcp.tool()
    def project_create(
        name: str = "New Game SFX",
        description: str = "",
        sample_rate: int = 48000,
        channels: Literal[1, 2] = 2,
    ) -> str:
        """Create a new empty non-destructive AudioMaster SFX project."""
        body = {"name": name, "description": description, "sample_rate": sample_rate, "channels": channels, "actor": "ai"}
        res = bridge.dispatch("POST", "/api/project/create", body, lambda: bridge.local.create_project(**body))
        return _json_str(res["project"])

    @mcp.tool()
    def template_list() -> str:
        """List all built-in editable multi-layer game SFX templates."""
        res = bridge.dispatch("GET", "/api/templates", None, lambda: bridge.local.list_templates())
        return _json_str(res)

    @mcp.tool()
    def template_load(template_id: str) -> str:
        """Load an editable multi-layer Game SFX template (e.g. 'sword_slash', 'impact_punch', 'gunshot', 'footstep_stone', 'ui_click', 'explosion', 'laser_zap', 'magic_cast', 'ambient_wind_loop')."""
        body = {"template_id": template_id, "actor": "ai"}
        res = bridge.dispatch("POST", "/api/project/template", body, lambda: bridge.local.load_template(**body))
        return _json_str(res["project"])

    @mcp.tool()
    def project_get_state() -> str:
        """Return the complete current project graph (layers, sources, offsets, automation, FX chains, master bus, snapshots)."""
        res = bridge.dispatch("GET", "/api/state", None, lambda: bridge.local.get_state())
        return _json_str(res["project"])

    @mcp.tool()
    def project_save(filename: str | None = None) -> str:
        """Save the active project to a non-destructive .amproj.json file."""
        body = {"filename": filename, "actor": "ai"}
        res = bridge.dispatch("POST", "/api/project/save", body, lambda: bridge.local.save_project(**body))
        return _json_str(res)

    @mcp.tool()
    def project_open(path_or_name: str) -> str:
        """Open a previously saved .amproj.json project."""
        body = {"path_or_name": path_or_name, "actor": "ai"}
        res = bridge.dispatch("POST", "/api/project/open", body, lambda: bridge.local.open_project(**body))
        return _json_str(res["project"])

    @mcp.tool()
    def project_list() -> str:
        """List saved .amproj.json projects, plus unsaved work kept automatically ("autosaved": true); open either with project_open."""
        res = bridge.dispatch("GET", "/api/projects", None, lambda: bridge.local.list_projects())
        return _json_str(res)

    @mcp.tool()
    def project_undo() -> str:
        """Undo the last edit on the active project."""
        res = bridge.dispatch("POST", "/api/project/undo", {"actor": "ai"}, lambda: bridge.local.undo(actor="ai"))
        return _json_str({"undone": res["undone"], "can_undo": res["can_undo"], "can_redo": res["can_redo"]})

    @mcp.tool()
    def project_redo() -> str:
        """Redo a previously undone edit."""
        res = bridge.dispatch("POST", "/api/project/redo", {"actor": "ai"}, lambda: bridge.local.redo(actor="ai"))
        return _json_str({"redone": res["redone"], "can_undo": res["can_undo"], "can_redo": res["can_redo"]})

    @mcp.tool()
    def snapshot_save(name: str, note: str = "") -> str:
        """Save a named A/B snapshot of the current project state for comparison or rollback."""
        body = {"name": name, "note": note, "actor": "ai"}
        res = bridge.dispatch("POST", "/api/snapshots/save", body, lambda: bridge.local.save_snapshot(**body))
        return _json_str({"snapshot": res["snapshot"], "created_at": res["created_at"]})

    @mcp.tool()
    def snapshot_restore(name: str) -> str:
        """Restore a named A/B snapshot into the active project (undoable)."""
        body = {"name": name, "actor": "ai"}
        res = bridge.dispatch("POST", "/api/snapshots/restore", body, lambda: bridge.local.restore_snapshot(**body))
        return _json_str(res["project"])

    # ---------------- Layer & Source Management ----------------

    @mcp.tool()
    def layer_add_sample(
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
    ) -> str:
        """Import a local WAV/MP3/OGG/FLAC audio file as a non-destructive layer with optional trim & zero-crossing snap."""
        body = {
            "asset_path": asset_path,
            "name": name,
            "role": role,
            "offset_ms": offset_ms,
            "gain_db": gain_db,
            "pan": pan,
            "trim_start_ms": trim_start_ms,
            "trim_end_ms": trim_end_ms,
            "zero_crossing_snap": zero_crossing_snap,
            "reverse": reverse,
            "playback_rate": playback_rate,
            "copy_to_workspace": True,
            "actor": "ai",
        }
        res = bridge.dispatch("POST", "/api/layers/sample", body, lambda: bridge.local.add_sample_layer(**body))
        return _json_str(res["layer"])

    @mcp.tool(description=SYNTH_DESCRIPTION)
    def layer_add_synth(
        name: str,
        engine: SynthEngineType = "osc",
        role: LayerRole = "body",
        duration_ms: float = 400.0,
        offset_ms: float = 0.0,
        gain_db: float = 0.0,
        pan: float = 0.0,
        seed: int = 42,
        params: dict[str, Any] | None = None,
    ) -> str:
        body = {
            "name": name,
            "engine": engine,
            "role": role,
            "duration_ms": duration_ms,
            "offset_ms": offset_ms,
            "gain_db": gain_db,
            "pan": pan,
            "seed": seed,
            "params": params or {},
            "actor": "ai",
        }
        res = bridge.dispatch("POST", "/api/layers/synth", body, lambda: bridge.local.add_synth_layer(**body))
        return _json_str(res["layer"])

    @mcp.tool()
    async def layer_generate_external(
        prompt: str,
        name: str | None = None,
        role: LayerRole = "body",
        provider: str = "elevenlabs",
        duration_seconds: float | None = None,
        offset_ms: float = 0.0,
        gain_db: float = 0.0,
    ) -> str:
        """Optionally generate a raw sound layer via an external AI SFX API (requires ELEVENLABS_API_KEY or AUDIOMASTER_EXTERNAL_SFX_URL in .env)."""
        body = {
            "prompt": prompt,
            "name": name,
            "role": role,
            "provider": provider,
            "duration_seconds": duration_seconds,
            "offset_ms": offset_ms,
            "gain_db": gain_db,
            "actor": "ai",
        }
        try:
            if bridge._live_backend_available():
                res = bridge.call_http("POST", "/api/layers/external-ai", body)
            else:
                res = await bridge.local.add_external_ai_layer(**body)
        except Exception as exc:
            raise ToolError(friendly_error(exc)) from exc
        return _json_str(res["layer"])

    @mcp.tool()
    def layer_update(layer_id: str, updates: dict[str, Any]) -> str:
        """Update layer properties. Unknown or invalid fields are rejected and nothing is changed.
        Fields: name, role, offset_ms, gain_db [-60..24], pan [-1..1], mute, solo, phase_invert,
        envelope {fade_in_ms, fade_out_ms, fade_in_curve, fade_out_curve},
        source (synth: {engine, duration_ms, seed, params}; sample: {trim_start_ms, trim_end_ms, reverse, playback_rate, takes}).
        takes = paths of other recordings of the same sound, used by variations; set automatically for library samples, [] turns it off.
        """
        body = {"updates": updates, "actor": "ai"}
        res = bridge.dispatch(
            "PATCH",
            f"/api/layers/{_seg(layer_id)}",
            body,
            lambda: bridge.local.update_layer(layer_id, updates, actor="ai"),
        )
        return _json_str(res["layer"])

    @mcp.tool()
    def sample_trim(
        layer_id: str,
        trim_start_ms: float = 0.0,
        trim_end_ms: float | None = None,
        zero_crossing_snap: bool = True,
        reverse: bool | None = None,
        playback_rate: float | None = None,
        fade_in_ms: float | None = None,
        fade_out_ms: float | None = None,
    ) -> str:
        """Precision trim, reverse, speed-change, and fade a sample layer with automatic zero-crossing click prevention."""
        body = {
            "trim_start_ms": trim_start_ms,
            "trim_end_ms": trim_end_ms,
            "zero_crossing_snap": zero_crossing_snap,
            "reverse": reverse,
            "playback_rate": playback_rate,
            "fade_in_ms": fade_in_ms,
            "fade_out_ms": fade_out_ms,
            "actor": "ai",
        }
        res = bridge.dispatch(
            "POST",
            f"/api/layers/{_seg(layer_id)}/trim",
            body,
            lambda: bridge.local.trim_sample_layer(layer_id, **body),
        )
        return _json_str(res["layer"])

    @mcp.tool()
    def layer_set_automation(
        layer_id: str,
        volume_db: list[dict[str, Any]] | None = None,
        pitch_semitones: list[dict[str, Any]] | None = None,
        filter_cutoff_hz: list[dict[str, Any]] | None = None,
        filter_q: float | None = None,
        filter_type: Literal["lowpass", "highpass", "bandpass"] | None = None,
    ) -> str:
        """Set keyframe automation curves on a layer. Points format: [{'time_ms': 0, 'value': 0, 'curve': 'exp'}, ...]."""
        body = {
            "volume_db": volume_db,
            "pitch_semitones": pitch_semitones,
            "filter_cutoff_hz": filter_cutoff_hz,
            "filter_q": filter_q,
            "filter_type": filter_type,
            "actor": "ai",
        }
        res = bridge.dispatch(
            "POST",
            f"/api/layers/{_seg(layer_id)}/automation",
            body,
            lambda: bridge.local.set_layer_automation(layer_id, **body),
        )
        return _json_str(res["layer"])

    @mcp.tool()
    def layer_align_hit(layer_id: str, at_ms: float, hit: str = "loudest") -> str:
        """Move a layer so one of its hits lands exactly at at_ms on the timeline, e.g. the animation frame where a magazine clicks in (ms = frame / fps * 1000).
        hit: 'loudest' (default), 'first', or a hit number like '2' (see sample_detect_onsets).
        """
        body = {"at_ms": at_ms, "hit": hit, "actor": "ai"}
        res = bridge.dispatch(
            "POST",
            f"/api/layers/{_seg(layer_id)}/align-hit",
            body,
            lambda: bridge.local.align_layer_hit(layer_id, **body),
        )
        return _json_str({k: res[k] for k in ("hit_in_layer_ms", "offset_ms", "lands_at_ms")})

    @mcp.tool()
    def layer_duplicate(layer_id: str, offset_delta_ms: float = 0.0) -> str:
        """Duplicate an existing layer (with its FX chain), optionally shifted by offset_delta_ms."""
        body = {"offset_delta_ms": offset_delta_ms, "actor": "ai"}
        res = bridge.dispatch(
            "POST",
            f"/api/layers/{_seg(layer_id)}/duplicate",
            body,
            lambda: bridge.local.duplicate_layer(layer_id, offset_delta_ms=offset_delta_ms, actor="ai"),
        )
        return _json_str(res["layer"])

    @mcp.tool()
    def layer_remove(layer_id: str) -> str:
        """Remove a layer from the project."""
        res = bridge.dispatch(
            "DELETE",
            f"/api/layers/{_seg(layer_id)}",
            None,
            lambda: bridge.local.remove_layer(layer_id, actor="ai"),
            params={"actor": "ai"},
        )
        return _json_str({"removed": res["removed"]})

    # ---------------- Surgical DSP & Master Bus ----------------

    @mcp.tool(description=FX_ADD_DESCRIPTION)
    def fx_add(
        fx_type: EffectType,
        target: str = "master",
        params: dict[str, Any] | None = None,
        name: str | None = None,
        index: int | None = None,
    ) -> str:
        body = {"target": target, "fx_type": fx_type, "params": params or {}, "name": name, "index": index, "actor": "ai"}
        res = bridge.dispatch("POST", "/api/fx", body, lambda: bridge.local.add_fx(**body))
        return _json_str(res["fx"])

    @mcp.tool()
    def fx_update(
        fx_id: str,
        target: str = "master",
        params: dict[str, Any] | None = None,
        enabled: bool | None = None,
        name: str | None = None,
    ) -> str:
        """Modify parameters or bypass state of an existing FX node (parameter names and ranges: see fx_add)."""
        body = {"target": target, "params": params, "enabled": enabled, "name": name, "actor": "ai"}
        res = bridge.dispatch(
            "PATCH",
            f"/api/fx/{_seg(fx_id)}",
            body,
            lambda: bridge.local.update_fx(target=target, fx_id=fx_id, params=params, enabled=enabled, name=name, actor="ai"),
        )
        return _json_str(res["fx"])

    @mcp.tool()
    def fx_remove(fx_id: str, target: str = "master") -> str:
        """Remove an FX node from a layer or master bus."""
        res = bridge.dispatch(
            "DELETE",
            f"/api/fx/{_seg(fx_id)}",
            None,
            lambda: bridge.local.remove_fx(target=target, fx_id=fx_id, actor="ai"),
            params={"target": target, "actor": "ai"},
        )
        return _json_str({"removed": res["removed"]})

    @mcp.tool()
    def fx_reorder(ordered_fx_ids: list[str], target: str = "master") -> str:
        """Reorder FX processing chain on a layer or master bus."""
        body = {"target": target, "ordered_fx_ids": ordered_fx_ids, "actor": "ai"}
        res = bridge.dispatch("POST", "/api/fx/reorder", body, lambda: bridge.local.reorder_fx(**body))
        return _json_str({"ok": True, "target": target, "count": len(ordered_fx_ids)})

    @mcp.tool()
    def master_update(
        gain_db: float | None = None,
        target_lufs: float | None = None,
        clear_target_lufs: bool = False,
        ceiling_dbtp: float | None = None,
        channels: Literal[1, 2] | None = None,
        sample_rate: int | None = None,
        name: str | None = None,
    ) -> str:
        """Update Master Bus loudness target, True-Peak ceiling, gain, channel count (1=Mono, 2=Stereo), or sample rate."""
        body = {
            "gain_db": gain_db,
            "target_lufs": target_lufs,
            "clear_target_lufs": clear_target_lufs,
            "ceiling_dbtp": ceiling_dbtp,
            "channels": channels,
            "sample_rate": sample_rate,
            "name": name,
            "actor": "ai",
        }
        res = bridge.dispatch("PATCH", "/api/master", body, lambda: bridge.local.update_master(**body))
        return _json_str(res["project"]["master_bus"])

    @mcp.tool()
    def loop_configure(
        enabled: bool,
        crossfade_ms: float = 150.0,
        target_duration_ms: float | None = None,
    ) -> str:
        """Enable or tune seamless equal-power loop crossfading for ambience, fire, rain, or engine hums."""
        body = {
            "enabled": enabled,
            "crossfade_ms": crossfade_ms,
            "target_duration_ms": target_duration_ms,
            "actor": "ai",
        }
        res = bridge.dispatch("POST", "/api/loop", body, lambda: bridge.local.configure_loop(**body))
        return _json_str(res["project"]["loop_config"])

    # ---------------- AI Ears: Render, Listen, See & A/B Compare ----------------

    @mcp.tool()
    def audio_render_and_inspect(
        target: str = "master",
        start_ms: float | None = None,
        end_ms: float | None = None,
        include_spectrogram_image: bool = True,
        include_inline_audio: bool = False,
    ) -> list[types.TextContent | types.ImageContent | types.AudioContent]:
        """Render the full mix, a solo layer_id, or a millisecond region [start_ms, end_ms] and inspect it!
        Returns:
        - Quantitative DSP telemetry JSON (LUFS, True Peak, Crest Factor, 7-band energy, resonant peaks, mono correlation, diagnostics)
        - Absolute file paths `audio_path` (listen directly with audio-capable tools!) and `spectrogram_path`
        - Inline 3-panel Spectrogram + Waveform + Attack-Zoom PNG (when include_spectrogram_image=True)
        - Optional inline MCP AudioContent WAV (when include_inline_audio=True).
        """
        body = {"target": target, "start_ms": start_ms, "end_ms": end_ms, "actor": "ai"}
        res = bridge.dispatch("POST", "/api/render/inspect", body, lambda: bridge.local.render_and_inspect(**body))

        summary = {
            "render_id": res["render_id"],
            "target": res["target"],
            "region_ms": res["region_ms"],
            "audio_path": res["audio_path"],
            "spectrogram_path": res["spectrogram_path"],
            "metrics": res["metrics"],
        }
        content: list[types.TextContent | types.ImageContent | types.AudioContent] = [
            types.TextContent(type="text", text=_json_str(summary))
        ]

        if include_spectrogram_image and Path(res["spectrogram_path"]).exists():
            png_b64 = base64.b64encode(Path(res["spectrogram_path"]).read_bytes()).decode("ascii")
            content.append(types.ImageContent(type="image", data=png_b64, mime_type="image/png"))

        if include_inline_audio and Path(res["audio_path"]).exists():
            wav_b64 = base64.b64encode(Path(res["audio_path"]).read_bytes()).decode("ascii")
            content.append(types.AudioContent(type="audio", data=wav_b64, mime_type="audio/wav"))

        return content

    @mcp.tool()
    def audio_compare_ab(
        snapshot_a: str,
        snapshot_b: str = "current",
        include_comparison_image: bool = True,
    ) -> list[types.TextContent | types.ImageContent]:
        """Compare two snapshots (or a saved snapshot vs 'current') with numeric DSP deltas and side-by-side spectrograms."""
        body = {"snapshot_a": snapshot_a, "snapshot_b": snapshot_b, "actor": "ai"}
        res = bridge.dispatch("POST", "/api/render/compare-ab", body, lambda: bridge.local.compare_snapshots_ab(**body))
        content: list[types.TextContent | types.ImageContent] = [
            types.TextContent(type="text", text=_json_str(res))
        ]
        if include_comparison_image and Path(res["comparison_png"]).exists():
            png_b64 = base64.b64encode(Path(res["comparison_png"]).read_bytes()).decode("ascii")
            content.append(types.ImageContent(type="image", data=png_b64, mime_type="image/png"))
        return content

    # ---------------- Game Dev Production: Variations & Unity Export ----------------

    @mcp.tool()
    def variations_generate(
        count: int = 5,
        intensity: Literal["subtle", "medium", "wild"] = "medium",
        base_seed: int = 2026,
        overrides: dict[str, Any] | None = None,
    ) -> str:
        """Generate N organic alt-take variations of the active SFX. Library samples that have round-robin recordings use a different real recording each time; pitch, timing, EQ and synth seeds also vary slightly."""
        body = {"count": count, "intensity": intensity, "base_seed": base_seed, "overrides": overrides, "actor": "ai"}
        res = bridge.dispatch("POST", "/api/variations", body, lambda: bridge.local.generate_variations(**body))
        return _json_str(res)

    @mcp.tool()
    def export_unity(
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
    ) -> str:
        """Export game-ready SFX pack for Unity ('unity_3d_sfx', 'unity_2d_ui', 'unity_ambience_loop', 'unity_voice').
        Optionally pass `unity_project_assets_dir` (path to Unity's Assets folder) to write directly into Assets/Audio/SFX/<Category>/.
        Loudness: target_lufs, else the project's own target, else the profile's; short spiky sounds stop earlier rather than being flattened.
        level_offset_db (-60..0) makes this sound quieter than that. For several sounds that belong together use export_sound_set.
        """
        body = {
            "profile_name": profile_name,
            "category": category,
            "asset_name": asset_name,
            "variation_count": variation_count,
            "variation_intensity": variation_intensity,
            "variation_seed": variation_seed,
            "format_override": format_override,
            "bit_depth": bit_depth,
            "unity_project_assets_dir": unity_project_assets_dir,
            "target_lufs": target_lufs,
            "level_offset_db": level_offset_db,
            "actor": "ai",
        }
        res = bridge.dispatch("POST", "/api/export/unity", body, lambda: bridge.local.export_unity(**body))
        return _json_str(res)

    @mcp.tool()
    def export_sound_set(
        sounds: list[dict[str, Any]],
        target_lufs: float = -16.0,
        variation_intensity: Literal["subtle", "medium", "wild"] = "subtle",
        unity_project_assets_dir: str | None = None,
    ) -> str:
        """Export several saved projects together with consistent loudness between them (a UI set, all footsteps, a weapon's sounds).
        sounds: [{"project": "ui_click" (saved file name, or "current"), "asset_name", "category", "profile_name", "level_db", "variation_count"}].
        level_db is relative within the set, e.g. click 0, hover -8, confirm +2. If a spiky sound cannot reach its level, the whole set is lowered so the balance holds.
        """
        body = {
            "sounds": sounds,
            "target_lufs": target_lufs,
            "variation_intensity": variation_intensity,
            "unity_project_assets_dir": unity_project_assets_dir,
            "actor": "ai",
        }
        return _json_str(
            bridge.dispatch("POST", "/api/export/sound-set", body, lambda: bridge.local.export_sound_set(**body))
        )

    @mcp.tool()
    def unity_install_helper(unity_project_assets_dir: str) -> str:
        """Copy AudioMaster's C# scripts into a Unity project (Assets/AudioMaster). Ask the user first: it adds code to their project.
        Exports then import with the right settings, and each pack gets an SfxBank asset that an SfxPlayer component plays without repeats (callable from animation events).
        """
        body = {"unity_project_assets_dir": unity_project_assets_dir, "actor": "ai"}
        return _json_str(
            bridge.dispatch("POST", "/api/unity/install-helper", body, lambda: bridge.local.install_unity_helper(**body))
        )

    # ---------------- Precision Foley & Sample Slicing ----------------

    @mcp.tool()
    def sample_detect_onsets(
        layer_id: str,
        threshold_db: float = -28.0,
        min_gap_ms: float = 80.0,
    ) -> str:
        """Detect individual hit/transient onset timestamps inside a multi-hit sample layer."""
        body = {"threshold_db": threshold_db, "min_gap_ms": min_gap_ms, "actor": "ai"}
        res = bridge.dispatch(
            "POST",
            f"/api/layers/{_seg(layer_id)}/onsets",
            body,
            lambda: bridge.local.detect_layer_onsets(layer_id, threshold_db=threshold_db, min_gap_ms=min_gap_ms),
        )
        return _json_str(res)

    @mcp.tool()
    def sample_auto_trim(
        layer_id: str,
        threshold_db: float = -52.0,
        head_pad_ms: float = 1.5,
        tail_pad_ms: float = 30.0,
    ) -> str:
        """Automatically trim dead leading and trailing silence from a sample layer with zero-crossing snap."""
        body = {"threshold_db": threshold_db, "head_pad_ms": head_pad_ms, "tail_pad_ms": tail_pad_ms, "actor": "ai"}
        res = bridge.dispatch(
            "POST",
            f"/api/layers/{_seg(layer_id)}/auto-trim",
            body,
            lambda: bridge.local.auto_trim_layer_silence(layer_id, **body),
        )
        return _json_str({"trim_start_ms": res["trim_start_ms"], "trim_end_ms": res["trim_end_ms"], "layer": res["layer"]})

    @mcp.tool()
    def sample_slice_to_layers(
        layer_id: str,
        threshold_db: float = -28.0,
        min_gap_ms: float = 80.0,
        max_slices: int = 8,
    ) -> str:
        """Auto-slice a multi-hit recording into separate non-destructive layers aligned to each transient onset."""
        body = {"threshold_db": threshold_db, "min_gap_ms": min_gap_ms, "max_slices": max_slices, "actor": "ai"}
        res = bridge.dispatch(
            "POST",
            f"/api/layers/{_seg(layer_id)}/slice",
            body,
            lambda: bridge.local.slice_layer_by_onsets(layer_id, **body),
        )
        return _json_str({"slices_created": res["slices_created"], "layers": res["layers"]})

    # ---------------- AI Mastering, Reference EQ Match & Batch ----------------

    @mcp.tool()
    def master_auto_polish(
        style: MasterStyle = "game_sfx_punchy",
        replace_existing_master_fx: bool = True,
    ) -> str:
        """Analyze current SFX and automatically apply a surgical, non-destructive Master Bus chain.
        Styles: 'game_sfx_punchy', 'game_ui_clean', 'game_ambience_loop', 'cinematic_heavy', 'retro_psx'.
        """
        body = {"style": style, "replace_existing_master_fx": replace_existing_master_fx, "actor": "ai"}
        res = bridge.dispatch("POST", "/api/master/auto", body, lambda: bridge.local.auto_master(**body))
        return _json_str({"style": res["style"], "target_lufs": res["target_lufs"], "ceiling_dbtp": res["ceiling_dbtp"], "notes": res["notes"]})

    @mcp.tool()
    def master_match_reference_eq(
        reference_path: str,
        target: str = "master",
        strength: float = 0.65,
    ) -> str:
        """Measure spectral balance against any reference WAV file and insert a surgical 8-band Parametric EQ to match its tonal signature."""
        body = {"reference_path": reference_path, "target": target, "strength": strength, "actor": "ai"}
        res = bridge.dispatch("POST", "/api/master/match-eq", body, lambda: bridge.local.match_reference_eq(**body))
        return _json_str({"fx": res["fx"], "report": res["report"]})

    @mcp.tool()
    def batch_process_folder(
        input_dir: str,
        output_dir: str,
        unity_profile: UnityProfileName = "unity_3d_sfx",
        use_current_master_fx: bool = True,
        max_files: int = 100,
    ) -> str:
        """Batch-apply the active project's Master Bus FX chain + Unity profile across an entire folder of WAV/MP3/OGG files."""
        body = {
            "input_dir": input_dir,
            "output_dir": output_dir,
            "unity_profile": unity_profile,
            "use_current_master_fx": use_current_master_fx,
            "max_files": max_files,
            "actor": "ai",
        }
        res = bridge.dispatch("POST", "/api/batch/process", body, lambda: bridge.local.batch_process(**body))
        return _json_str(res)

    # ---------------- Local SFX Library Browser (10,000+ Samples) ----------------

    @mcp.tool()
    def library_add_root(folder: str, label: str | None = None, scan: bool = True) -> str:
        """Register and index a local folder of game SFX samples (WAV/OGG/MP3/FLAC) into AudioMaster's fast SQLite search index."""
        body = {"folder": folder, "label": label, "scan": scan}
        res = bridge.dispatch("POST", "/api/library/roots", body, lambda: bridge.local.library_add_root(**body))
        return _json_str(res)

    @mcp.tool()
    def library_scan(target_root: str | None = None) -> str:
        """Re-scan registered local SFX library folders and refresh duration/sample-rate/channel metadata."""
        body = {"target_root": target_root}
        res = bridge.dispatch("POST", "/api/library/scan", body, lambda: bridge.local.library_scan(**body))
        return _json_str(res)

    @mcp.tool()
    def library_categories() -> str:
        """List all indexed SFX library categories with sample counts and loop counts."""
        res = bridge.dispatch("GET", "/api/library/categories", None, lambda: bridge.local.library_categories())
        return _json_str(res)

    @mcp.tool()
    def library_search(
        query: str = "",
        category: str | None = None,
        is_loop: bool | None = None,
        channels: int | None = None,
        min_duration_ms: float | None = None,
        max_duration_ms: float | None = None,
        limit: int = 25,
        group_takes: bool = True,
    ) -> str:
        """Search the local SFX sample library by keywords (English or common Turkish words), category, loop flag, mono/stereo channels, and duration range.
        Each round-robin family is listed once with its number of recordings in `takes` (group_takes=False lists every file).
        `match` says how the words were matched: all, synonyms, or any.
        """
        params = {
            "q": query,
            "limit": limit,
            "category": category,
            "is_loop": is_loop,
            "channels": channels,
            "min_duration_ms": min_duration_ms,
            "max_duration_ms": max_duration_ms,
            "group_takes": group_takes,
        }
        res = bridge.dispatch(
            "GET",
            "/api/library/search",
            None,
            lambda: bridge.local.library_search(
                query=query,
                category=category,
                is_loop=is_loop,
                channels=channels,
                min_duration_ms=min_duration_ms,
                max_duration_ms=max_duration_ms,
                limit=limit,
                group_takes=group_takes,
            ),
            params=params,
        )
        return _json_str(res)

    @mcp.tool()
    def library_inspect_sample(
        sample_path: str,
        include_spectrogram_image: bool = True,
    ) -> list[types.TextContent | types.ImageContent]:
        """Inspect a raw library WAV file (acoustic telemetry + 3-panel spectrogram PNG + round-robin siblings) before importing it as a layer."""
        body = {"sample_path": sample_path}
        res = bridge.dispatch("POST", "/api/library/inspect", body, lambda: bridge.local.library_inspect_sample(sample_path))
        content: list[types.TextContent | types.ImageContent] = [types.TextContent(type="text", text=_json_str(res))]
        if include_spectrogram_image and Path(res["spectrogram_path"]).exists():
            png_b64 = base64.b64encode(Path(res["spectrogram_path"]).read_bytes()).decode("ascii")
            content.append(types.ImageContent(type="image", data=png_b64, mime_type="image/png"))
        return content

    # ---------------- Built-in Closed-Loop Sound Design MCP Prompts ----------------

    @mcp.prompt()
    def design_game_sfx(description: str, game_genre: str = "Action RPG", unity_profile: str = "unity_3d_sfx") -> str:
        """Guided closed-loop workflow for designing a bespoke multi-layer game SFX from scratch + library samples."""
        return (
            f"Design a studio-grade game sound effect: '{description}' for a {game_genre} game (target export: {unity_profile}).\n"
            "Follow AudioMaster's Closed-Loop Sound Engineering Protocol:\n"
            "1. Create a project (`project_create`) or load a close template (`template_load`), and search the local SFX library (`library_search`) for authentic real-world transient/body/sweetener samples.\n"
            "2. Layer 3–4 complementary roles: Transient (attack punch/click), Body (material character), Sub-Weight (`sub_impact` or `sub_enhancer`), and Tail/Sweetener.\n"
            "3. Save `snapshot_save('v0_rough')` and run `audio_render_and_inspect`. Listen directly to `audio_path` if supported and examine the spectrogram + diagnostics.\n"
            "4. Fix real diagnostic warnings (leading silence, HARSH RESONANCE, mono phase risk, weak crest factor); lines starting with INFO describe the sound and are not faults. Use surgical `parametric_eq`, `transient_shaper`, `layer_update` (ms offset), or `master_auto_polish`.\n"
            "5. Run `audio_compare_ab('v0_rough', 'current')` to verify improvement.\n"
            "6. If the sound must follow an animation, place each hit with `layer_align_hit`.\n"
            "7. Export 4–6 organic variations via `export_unity`, or a family of sounds together via `export_sound_set`."
        )

    @mcp.prompt()
    def polish_existing_sfx(audio_path: str, goal: str = "Make it punchier, cleaner, and Unity 3D ready") -> str:
        """Guided closed-loop workflow for cleaning, sculpting, and mastering an existing audio file."""
        return (
            f"Load `{audio_path}` into a new AudioMaster project (`project_create` + `layer_add_sample`). Goal: {goal}.\n"
            "1. Run `sample_auto_trim` if there is dead leading/trailing silence.\n"
            "2. Save `snapshot_save('v0_original')` and inspect via `audio_render_and_inspect`.\n"
            "3. Listen to the sound and check diagnostics (noise floor, harsh peaks, weak sub, over-compression, mono phase).\n"
            "4. Apply targeted fixes (`spectral_denoise`, `parametric_eq`, `transient_shaper`, `sub_enhancer`, `exciter`, `limiter`).\n"
            "5. Compare via `audio_compare_ab('v0_original', 'current')` and export clean Unity WAVs."
        )

    @mcp.prompt()
    def build_layered_sfx_from_library(concept: str) -> str:
        """Search the local 10,000+ sample library, combine real recordings with procedural sweeteners, and master."""
        return (
            f"Build a custom layered SFX for '{concept}' using the local SFX library.\n"
            "1. Call `library_search` with 2–3 distinct queries for impact, body, and tail components.\n"
            "2. Inspect top candidates with `library_inspect_sample` and pick cohesive layers.\n"
            "3. Add them with `layer_add_sample`, offset secondary layers by 5–45 ms, and add a procedural `sub_impact` or `granular_impact` layer if needed.\n"
            "4. Blend with per-layer EQ (carve room so layers don't mask each other), glue with `multiband_comp` + `limiter`, inspect with `audio_render_and_inspect`, and generate 5 variations."
        )

    return mcp


def main() -> None:
    transport = os.environ.get("AUDIOMASTER_MCP_TRANSPORT", "stdio")
    server = create_mcp_server()
    server.run(transport=transport)  # type: ignore[arg-type]


if __name__ == "__main__":
    main()
