"""AudioMaster FastAPI + WebSocket Studio Backend Server."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import ipaddress
import os
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit
import uuid

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.datastructures import Headers
import uvicorn

from backend.errors import friendly_error
from backend.engine.exporter import UnityProfileName
from backend.engine.mastering import MasterStyle
from backend.models.project import EffectType, LayerRole, SynthEngineType
from backend.services import ActorType, AudioMasterService
from backend.state.store import ProjectStore

load_dotenv()


# ---- Request Schemas ----

class ProjectCreateReq(BaseModel):
    name: str = "New Game SFX"
    description: str = ""
    sample_rate: int = 48000
    channels: Literal[1, 2] = 2
    actor: ActorType = "user"


class TemplateLoadReq(BaseModel):
    template_id: str
    actor: ActorType = "user"


class ProjectSaveReq(BaseModel):
    filename: str | None = None
    actor: ActorType = "user"


class ProjectOpenReq(BaseModel):
    path_or_name: str
    actor: ActorType = "user"


class ActorReq(BaseModel):
    actor: ActorType = "user"


class SnapshotSaveReq(BaseModel):
    name: str
    note: str = ""
    actor: ActorType = "user"


class SnapshotRestoreReq(BaseModel):
    name: str
    actor: ActorType = "user"


class AddSampleLayerReq(BaseModel):
    asset_path: str
    name: str | None = None
    role: LayerRole = "body"
    offset_ms: float = 0.0
    gain_db: float = 0.0
    pan: float = 0.0
    trim_start_ms: float = 0.0
    trim_end_ms: float | None = None
    zero_crossing_snap: bool = True
    reverse: bool = False
    playback_rate: float = 1.0
    copy_to_workspace: bool = False
    actor: ActorType = "user"


class AddSynthLayerReq(BaseModel):
    name: str
    engine: SynthEngineType = "osc"
    role: LayerRole = "body"
    duration_ms: float = 400.0
    offset_ms: float = 0.0
    gain_db: float = 0.0
    pan: float = 0.0
    seed: int = 42
    params: dict[str, Any] = Field(default_factory=dict)
    actor: ActorType = "user"


class AddExternalAILayerReq(BaseModel):
    prompt: str
    name: str | None = None
    role: LayerRole = "body"
    provider: str = "elevenlabs"
    duration_seconds: float | None = None
    offset_ms: float = 0.0
    gain_db: float = 0.0
    actor: ActorType = "user"


class UpdateLayerReq(BaseModel):
    updates: dict[str, Any]
    actor: ActorType = "user"


class TrimLayerReq(BaseModel):
    trim_start_ms: float = 0.0
    trim_end_ms: float | None = None
    zero_crossing_snap: bool = True
    reverse: bool | None = None
    playback_rate: float | None = None
    fade_in_ms: float | None = None
    fade_out_ms: float | None = None
    actor: ActorType = "user"


class AutomationReq(BaseModel):
    volume_db: list[dict[str, Any]] | None = None
    pitch_semitones: list[dict[str, Any]] | None = None
    filter_cutoff_hz: list[dict[str, Any]] | None = None
    filter_q: float | None = None
    filter_type: Literal["lowpass", "highpass", "bandpass"] | None = None
    actor: ActorType = "user"


class DuplicateLayerReq(BaseModel):
    offset_delta_ms: float = 0.0
    actor: ActorType = "user"


class AddFxReq(BaseModel):
    target: str = "master"
    fx_type: EffectType
    params: dict[str, Any] = Field(default_factory=dict)
    name: str | None = None
    index: int | None = None
    actor: ActorType = "user"


class UpdateFxReq(BaseModel):
    target: str = "master"
    params: dict[str, Any] | None = None
    enabled: bool | None = None
    name: str | None = None
    actor: ActorType = "user"


class ReorderFxReq(BaseModel):
    target: str = "master"
    ordered_fx_ids: list[str]
    actor: ActorType = "user"


class MasterUpdateReq(BaseModel):
    gain_db: float | None = None
    target_lufs: float | None = None
    clear_target_lufs: bool = False
    ceiling_dbtp: float | None = None
    channels: Literal[1, 2] | None = None
    sample_rate: int | None = None
    name: str | None = None
    actor: ActorType = "user"


class LoopConfigReq(BaseModel):
    enabled: bool
    crossfade_ms: float = 150.0
    target_duration_ms: float | None = None
    actor: ActorType = "user"


class RenderInspectReq(BaseModel):
    target: str = "master"
    start_ms: float | None = None
    end_ms: float | None = None
    actor: ActorType = "user"


class CompareABReq(BaseModel):
    snapshot_a: str
    snapshot_b: str = "current"
    actor: ActorType = "user"


class VariationsReq(BaseModel):
    count: int = 5
    intensity: Literal["subtle", "medium", "wild"] = "medium"
    base_seed: int = 2026
    overrides: dict[str, Any] | None = None
    actor: ActorType = "user"


class ExportUnityReq(BaseModel):
    profile_name: UnityProfileName = "unity_3d_sfx"
    category: str = "Combat"
    asset_name: str | None = None
    variation_count: int = 1
    variation_intensity: Literal["subtle", "medium", "wild"] = "medium"
    variation_seed: int = 2026
    format_override: Literal["wav", "ogg", "mp3", "flac"] | None = None
    bit_depth: Literal[16, 24] = 16
    unity_project_assets_dir: str | None = None
    target_lufs: float | None = None
    level_offset_db: float = 0.0
    actor: ActorType = "user"


class ExportSoundSetReq(BaseModel):
    sounds: list[dict[str, Any]]
    target_lufs: float = -16.0
    variation_intensity: Literal["subtle", "medium", "wild"] = "subtle"
    unity_project_assets_dir: str | None = None
    actor: ActorType = "user"


class UnityHelperReq(BaseModel):
    unity_project_assets_dir: str
    actor: ActorType = "user"


class AlignHitReq(BaseModel):
    at_ms: float
    hit: str | int = "loudest"
    actor: ActorType = "user"


class OnsetReq(BaseModel):
    threshold_db: float = -28.0
    min_gap_ms: float = 80.0
    max_slices: int = 8
    actor: ActorType = "user"


class AutoTrimReq(BaseModel):
    threshold_db: float = -52.0
    head_pad_ms: float = 1.5
    tail_pad_ms: float = 30.0
    actor: ActorType = "user"


class AutoMasterReq(BaseModel):
    style: MasterStyle = "game_sfx_punchy"
    replace_existing_master_fx: bool = True
    actor: ActorType = "user"


class MatchRefEqReq(BaseModel):
    reference_path: str
    target: str = "master"
    strength: float = 0.65
    actor: ActorType = "user"


class BatchProcessReq(BaseModel):
    input_dir: str
    output_dir: str
    unity_profile: UnityProfileName = "unity_3d_sfx"
    use_current_master_fx: bool = True
    max_files: int = 100
    actor: ActorType = "user"


class LibraryRootReq(BaseModel):
    folder: str
    label: str | None = None
    scan: bool = True


class LibraryScanReq(BaseModel):
    target_root: str | None = None


class LibraryInspectReq(BaseModel):
    sample_path: str


class ConnectionManager:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self.clients.discard(ws)

    async def broadcast(self, message: dict[str, Any]) -> None:
        dead = []
        for ws in list(self.clients):
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)


DEV_UI_ORIGINS = {"http://localhost:5173", "http://127.0.0.1:5173"}


class LocalOnlyMiddleware:
    """Refuses requests that a website open in the user's browser makes to this local server.

    Browsers always send Origin on cross-site writes and WebSockets, so it must be the Studio itself.
    The Host check stops DNS rebinding, where a site points its own domain at 127.0.0.1.
    Clients that are not browsers (MCP, scripts) send no Origin and are unaffected.
    """

    def __init__(self, app: Any) -> None:
        self.app = app
        extra = os.environ.get("AUDIOMASTER_ALLOWED_HOSTS", "")
        self.hosts = {"localhost", os.environ.get("AUDIOMASTER_HOST", "").lower()}
        self.hosts |= {h.strip().lower() for h in extra.split(",") if h.strip()}

    def _allowed(self, headers: Headers) -> bool:
        host = headers.get("host", "").lower()
        name = urlsplit(f"//{host}").hostname or ""
        try:
            ipaddress.ip_address(name)  # an IP literal cannot be rebound
        except ValueError:
            if name not in self.hosts:
                return False
        origin = headers.get("origin")
        return origin is None or origin in DEV_UI_ORIGINS or urlsplit(origin).netloc.lower() == host

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] in ("http", "websocket") and not self._allowed(Headers(scope=scope)):
            if scope["type"] == "websocket":
                await receive()
                await send({"type": "websocket.close", "code": 1008})
                return
            await JSONResponse({"detail": "Only the local AudioMaster Studio may use this API"}, 403)(scope, receive, send)
            return
        await self.app(scope, receive, send)


def create_app(data_dir: str | Path | None = None) -> FastAPI:
    store = ProjectStore(data_dir=data_dir)
    service = AudioMasterService(store=store)
    ws_manager = ConnectionManager()

    # Continue where the user left off; otherwise load a starter template so the UI feels alive immediately
    if not store.project.layers and not store.restore_last_autosave():
        service.load_template("sword_slash", actor="system")

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        loop = asyncio.get_running_loop()

        def on_store_event(event: dict[str, Any]) -> None:
            try:
                asyncio.run_coroutine_threadsafe(ws_manager.broadcast(event), loop)
            except Exception:
                pass

        unsub = store.subscribe(on_store_event)
        try:
            yield
        finally:
            unsub()

    app = FastAPI(title="AudioMaster Studio API", version="0.1.0", lifespan=lifespan)
    app.state.service = service
    app.state.store = store

    # The API reads and writes local files, so only the Studio UI and local tools may use it
    app.add_middleware(LocalOnlyMiddleware)

    # Serve rendered WAVs, spectrograms, exports, and uploaded assets
    app.mount("/files/renders", StaticFiles(directory=str(store.renders_dir)), name="renders")
    app.mount("/files/exports", StaticFiles(directory=str(store.exports_dir)), name="exports")
    app.mount("/files/assets", StaticFiles(directory=str(store.assets_dir)), name="assets")

    def _handle_err(e: Exception) -> HTTPException:
        status = 404 if isinstance(e, (KeyError, FileNotFoundError)) else 400 if isinstance(e, ValueError) else 500
        return HTTPException(status_code=status, detail=friendly_error(e))

    # Endpoints without their own try/except still answer with a reason, not a bare 500
    @app.exception_handler(KeyError)
    @app.exception_handler(FileNotFoundError)
    @app.exception_handler(ValueError)
    async def _explain_error(_req: Request, exc: Exception) -> JSONResponse:
        err = _handle_err(exc)
        return JSONResponse({"detail": err.detail}, status_code=err.status_code)

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "project": store.project.name, "layers": len(store.project.layers)}

    @app.get("/api/state")
    def get_state() -> dict[str, Any]:
        return service.get_state()

    @app.get("/api/templates")
    def get_templates() -> list[dict[str, str]]:
        return service.list_templates()

    @app.get("/api/unity-profiles")
    def get_unity_profiles() -> dict[str, Any]:
        return service.list_unity_profiles()

    @app.get("/api/projects")
    def get_projects() -> list[dict[str, Any]]:
        return service.list_projects()

    @app.post("/api/project/create")
    def create_project(req: ProjectCreateReq) -> dict[str, Any]:
        return service.create_project(**req.model_dump())

    @app.post("/api/project/template")
    def load_template(req: TemplateLoadReq) -> dict[str, Any]:
        try:
            return service.load_template(req.template_id, actor=req.actor)
        except Exception as e:
            raise _handle_err(e)

    @app.post("/api/project/save")
    def save_project(req: ProjectSaveReq) -> dict[str, Any]:
        return service.save_project(req.filename, actor=req.actor)

    @app.post("/api/project/open")
    def open_project(req: ProjectOpenReq) -> dict[str, Any]:
        try:
            return service.open_project(req.path_or_name, actor=req.actor)
        except Exception as e:
            raise _handle_err(e)

    @app.post("/api/project/undo")
    def undo(req: ActorReq) -> dict[str, Any]:
        return service.undo(actor=req.actor)

    @app.post("/api/project/redo")
    def redo(req: ActorReq) -> dict[str, Any]:
        return service.redo(actor=req.actor)

    @app.post("/api/snapshots/save")
    def save_snapshot(req: SnapshotSaveReq) -> dict[str, Any]:
        return service.save_snapshot(req.name, note=req.note, actor=req.actor)

    @app.post("/api/snapshots/restore")
    def restore_snapshot(req: SnapshotRestoreReq) -> dict[str, Any]:
        try:
            return service.restore_snapshot(req.name, actor=req.actor)
        except Exception as e:
            raise _handle_err(e)

    @app.post("/api/assets/upload")
    async def upload_asset(file: UploadFile = File(...)) -> dict[str, Any]:
        suffix = Path(file.filename or "audio.wav").suffix or ".wav"
        stem = Path(file.filename or "sample").stem
        safe_stem = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in stem)
        dest = store.assets_dir / f"{safe_stem}_{uuid.uuid4().hex[:6]}{suffix}"
        content = await file.read()
        dest.write_bytes(content)
        res = service.add_sample_layer(
            asset_path=str(dest.resolve()),
            name=stem,
            copy_to_workspace=False,
            actor="user",
        )
        return res

    @app.post("/api/layers/sample")
    def add_sample_layer(req: AddSampleLayerReq) -> dict[str, Any]:
        try:
            return service.add_sample_layer(**req.model_dump())
        except Exception as e:
            raise _handle_err(e)

    @app.post("/api/layers/synth")
    def add_synth_layer(req: AddSynthLayerReq) -> dict[str, Any]:
        return service.add_synth_layer(**req.model_dump())

    @app.post("/api/layers/external-ai")
    async def add_external_ai_layer(req: AddExternalAILayerReq) -> dict[str, Any]:
        try:
            return await service.add_external_ai_layer(**req.model_dump())
        except Exception as e:
            raise _handle_err(e)

    @app.patch("/api/layers/{layer_id}")
    def update_layer(layer_id: str, req: UpdateLayerReq) -> dict[str, Any]:
        try:
            return service.update_layer(layer_id, req.updates, actor=req.actor)
        except Exception as e:
            raise _handle_err(e)

    @app.post("/api/layers/{layer_id}/trim")
    def trim_layer(layer_id: str, req: TrimLayerReq) -> dict[str, Any]:
        try:
            return service.trim_sample_layer(layer_id, **req.model_dump())
        except Exception as e:
            raise _handle_err(e)

    @app.post("/api/layers/{layer_id}/automation")
    def set_automation(layer_id: str, req: AutomationReq) -> dict[str, Any]:
        try:
            return service.set_layer_automation(layer_id, **req.model_dump())
        except Exception as e:
            raise _handle_err(e)

    @app.post("/api/layers/{layer_id}/duplicate")
    def duplicate_layer(layer_id: str, req: DuplicateLayerReq) -> dict[str, Any]:
        try:
            return service.duplicate_layer(layer_id, offset_delta_ms=req.offset_delta_ms, actor=req.actor)
        except Exception as e:
            raise _handle_err(e)

    @app.delete("/api/layers/{layer_id}")
    def delete_layer(layer_id: str, actor: ActorType = "user") -> dict[str, Any]:
        try:
            return service.remove_layer(layer_id, actor=actor)
        except Exception as e:
            raise _handle_err(e)

    @app.post("/api/fx")
    def add_fx(req: AddFxReq) -> dict[str, Any]:
        try:
            return service.add_fx(**req.model_dump())
        except Exception as e:
            raise _handle_err(e)

    @app.patch("/api/fx/{fx_id}")
    def update_fx(fx_id: str, req: UpdateFxReq) -> dict[str, Any]:
        try:
            return service.update_fx(
                target=req.target,
                fx_id=fx_id,
                params=req.params,
                enabled=req.enabled,
                name=req.name,
                actor=req.actor,
            )
        except Exception as e:
            raise _handle_err(e)

    @app.delete("/api/fx/{fx_id}")
    def remove_fx(fx_id: str, target: str = "master", actor: ActorType = "user") -> dict[str, Any]:
        try:
            return service.remove_fx(target=target, fx_id=fx_id, actor=actor)
        except Exception as e:
            raise _handle_err(e)

    @app.post("/api/fx/reorder")
    def reorder_fx(req: ReorderFxReq) -> dict[str, Any]:
        try:
            return service.reorder_fx(req.target, req.ordered_fx_ids, actor=req.actor)
        except Exception as e:
            raise _handle_err(e)

    @app.patch("/api/master")
    def update_master(req: MasterUpdateReq) -> dict[str, Any]:
        return service.update_master(**req.model_dump())

    @app.post("/api/loop")
    def configure_loop(req: LoopConfigReq) -> dict[str, Any]:
        return service.configure_loop(**req.model_dump())

    @app.post("/api/render/inspect")
    def render_inspect(req: RenderInspectReq) -> dict[str, Any]:
        try:
            return service.render_and_inspect(
                target=req.target,
                start_ms=req.start_ms,
                end_ms=req.end_ms,
                actor=req.actor,
            )
        except Exception as e:
            raise _handle_err(e)

    @app.post("/api/render/compare-ab")
    def compare_ab(req: CompareABReq) -> dict[str, Any]:
        try:
            return service.compare_snapshots_ab(req.snapshot_a, req.snapshot_b, actor=req.actor)
        except Exception as e:
            raise _handle_err(e)

    @app.post("/api/variations")
    def variations(req: VariationsReq) -> dict[str, Any]:
        return service.generate_variations(
            count=req.count,
            intensity=req.intensity,
            base_seed=req.base_seed,
            overrides=req.overrides,
            actor=req.actor,
        )

    @app.post("/api/export/unity")
    def export_unity(req: ExportUnityReq) -> dict[str, Any]:
        try:
            return service.export_unity(**req.model_dump())
        except Exception as e:
            raise _handle_err(e)

    @app.post("/api/export/sound-set")
    def export_sound_set(req: ExportSoundSetReq) -> dict[str, Any]:
        return service.export_sound_set(**req.model_dump())

    @app.post("/api/unity/install-helper")
    def install_unity_helper(req: UnityHelperReq) -> dict[str, Any]:
        return service.install_unity_helper(**req.model_dump())

    # ---- Precision Foley & AI Mastering ----

    @app.post("/api/layers/{layer_id}/align-hit")
    def align_hit(layer_id: str, req: AlignHitReq) -> dict[str, Any]:
        return service.align_layer_hit(layer_id, **req.model_dump())

    @app.post("/api/layers/{layer_id}/onsets")
    def detect_onsets(layer_id: str, req: OnsetReq) -> dict[str, Any]:
        try:
            return service.detect_layer_onsets(layer_id, threshold_db=req.threshold_db, min_gap_ms=req.min_gap_ms)
        except Exception as e:
            raise _handle_err(e)

    @app.post("/api/layers/{layer_id}/auto-trim")
    def auto_trim_layer(layer_id: str, req: AutoTrimReq) -> dict[str, Any]:
        try:
            return service.auto_trim_layer_silence(layer_id, **req.model_dump())
        except Exception as e:
            raise _handle_err(e)

    @app.post("/api/layers/{layer_id}/slice")
    def slice_layer(layer_id: str, req: OnsetReq) -> dict[str, Any]:
        try:
            return service.slice_layer_by_onsets(
                layer_id,
                threshold_db=req.threshold_db,
                min_gap_ms=req.min_gap_ms,
                max_slices=req.max_slices,
                actor=req.actor,
            )
        except Exception as e:
            raise _handle_err(e)

    @app.post("/api/master/auto")
    def auto_master(req: AutoMasterReq) -> dict[str, Any]:
        return service.auto_master(**req.model_dump())

    @app.post("/api/master/match-eq")
    def match_ref_eq(req: MatchRefEqReq) -> dict[str, Any]:
        try:
            return service.match_reference_eq(**req.model_dump())
        except Exception as e:
            raise _handle_err(e)

    @app.post("/api/batch/process")
    def batch_process(req: BatchProcessReq) -> dict[str, Any]:
        try:
            return service.batch_process(**req.model_dump())
        except Exception as e:
            raise _handle_err(e)

    # ---- Local SFX Library Browser ----

    @app.get("/api/library/roots")
    def lib_roots() -> list[dict[str, Any]]:
        return service.library_roots()

    @app.post("/api/library/roots")
    def lib_add_root(req: LibraryRootReq) -> dict[str, Any]:
        try:
            return service.library_add_root(**req.model_dump())
        except Exception as e:
            raise _handle_err(e)

    @app.post("/api/library/scan")
    def lib_scan(req: LibraryScanReq) -> dict[str, Any]:
        return service.library_scan(target_root=req.target_root)

    @app.get("/api/library/categories")
    def lib_categories() -> list[dict[str, Any]]:
        return service.library_categories()

    @app.get("/api/library/search")
    def lib_search(
        q: str = "",
        category: str | None = None,
        is_loop: bool | None = None,
        channels: int | None = None,
        min_duration_ms: float | None = None,
        max_duration_ms: float | None = None,
        limit: int = 40,
        offset: int = 0,
        group_takes: bool = False,
    ) -> dict[str, Any]:
        return service.library_search(
            query=q,
            category=category,
            is_loop=is_loop,
            channels=channels,
            min_duration_ms=min_duration_ms,
            max_duration_ms=max_duration_ms,
            limit=limit,
            offset=offset,
            group_takes=group_takes,
        )

    @app.post("/api/library/inspect")
    def lib_inspect(req: LibraryInspectReq) -> dict[str, Any]:
        try:
            return service.library_inspect_sample(req.sample_path)
        except Exception as e:
            raise _handle_err(e)

    @app.get("/api/library/preview")
    def lib_preview(path: str) -> FileResponse:
        from backend.engine.library import AUDIO_EXTENSIONS

        p = Path(path).resolve()
        if not p.exists() or not p.is_file():
            raise HTTPException(status_code=404, detail="Sample not found")
        if p.suffix.lower() not in AUDIO_EXTENSIONS:
            raise HTTPException(status_code=403, detail="Only audio files can be previewed")
        allowed_roots = [Path(r["path"]).resolve() for r in service.library_roots()] + [store.assets_dir.resolve()]
        if not any(p.is_relative_to(root) for root in allowed_roots):
            raise HTTPException(status_code=403, detail="Access outside registered SFX library roots is denied")
        return FileResponse(str(p))

    @app.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket) -> None:
        await ws_manager.connect(ws)
        try:
            await ws.send_json({"type": "initial_state", **service.get_state()})
            while True:
                # Keepalive / optional ping
                _ = await ws.receive_text()
        except WebSocketDisconnect:
            ws_manager.disconnect(ws)
        except Exception:
            ws_manager.disconnect(ws)

    # Mount built React frontend if dist exists
    frontend_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if frontend_dist.exists():
        app.mount("/assets", StaticFiles(directory=str(frontend_dist / "assets")), name="ui_assets")

        @app.get("/")
        def serve_index() -> FileResponse:
            return FileResponse(str(frontend_dist / "index.html"))

    return app


def main() -> None:
    host = os.environ.get("AUDIOMASTER_HOST", "127.0.0.1")
    port = int(os.environ.get("AUDIOMASTER_PORT", "8765"))
    app = create_app()
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    main()
