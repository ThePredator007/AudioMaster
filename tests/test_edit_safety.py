"""Edits, undo, parameter checking, error messages, and API access rules."""

from __future__ import annotations

import os
from pathlib import Path
import time

from fastapi.testclient import TestClient
from mcp.server.mcpserver.exceptions import ToolError
import numpy as np
import pytest
from starlette.websockets import WebSocketDisconnect

from backend.api.server import create_app
from backend.engine.dsp import FX_REGISTRY
from backend.engine.mastering import build_auto_master_chain
from backend.engine.param_specs import (
    FX_PARAM_SPECS,
    SYNTH_PARAM_SPECS,
    validate_fx_params,
    validate_synth_params,
)
from backend.engine.synth import SYNTH_ENGINES
from backend.engine.templates import TEMPLATE_BUILDERS, build_template
from backend.models.project import SynthSource
from backend.services import AudioMasterService
from backend.state import store as store_module
from backend.state.store import ProjectStore
from mcp_server.server import StudioBridge, create_mcp_server

LOCAL = "http://127.0.0.1:8765"


@pytest.fixture
def svc(tmp_path: Path) -> AudioMasterService:
    service = AudioMasterService(ProjectStore(tmp_path / "store"))
    service.load_template("sword_slash")
    return service


class _Recorder(dict):
    """Remembers which parameters an engine reads, and with what default."""

    def __init__(self, *args: object) -> None:
        super().__init__(*args)
        self.read: dict[str, object] = {}

    def get(self, key, default=None):  # noqa: ANN001, ANN201
        self.read.setdefault(key, default)
        return super().get(key, default)


def test_param_specs_match_what_the_engines_actually_read() -> None:
    sr = 48000
    audio = np.random.default_rng(0).normal(0, 0.1, (2, 4800)).astype(np.float32)
    assert set(FX_PARAM_SPECS) == set(FX_REGISTRY)
    assert set(SYNTH_PARAM_SPECS) == set(SYNTH_ENGINES)

    def check(name: str, spec: dict, rec: _Recorder) -> None:
        assert set(rec.read) <= set(spec), f"{name} reads undocumented {set(rec.read) - set(spec)}"
        for key, default in rec.read.items():
            if isinstance(default, (int, float, str)) and spec[key].default is not None:
                assert spec[key].default == default, f"{name}.{key}"

    for name, fn in FX_REGISTRY.items():
        seen = _Recorder()
        for preset in ({}, {"mode": "bitcrush"}, {"mode": "lufs"}):
            rec = _Recorder(preset)
            fn(audio, sr, rec)
            seen.read.update(rec.read)
        check(name, FX_PARAM_SPECS[name], seen)
        assert set(FX_PARAM_SPECS[name]) <= set(seen.read), f"{name} documents a parameter nobody reads"
    for name, fn in SYNTH_ENGINES.items():
        seen = _Recorder()
        for preset in ({}, {"color": "crackle"}):
            rec = _Recorder(preset)
            fn(4800, sr, rec, np.random.default_rng(1))
            seen.read.update(rec.read)
        check(name, SYNTH_PARAM_SPECS[name], seen)
        assert set(SYNTH_PARAM_SPECS[name]) <= set(seen.read), f"{name} documents a parameter nobody reads"


def test_built_in_templates_and_auto_master_pass_validation() -> None:
    for tpl in TEMPLATE_BUILDERS:
        proj = build_template(tpl)
        for node in [*proj.master_bus.fx_chain, *(n for lyr in proj.layers for n in lyr.fx_chain)]:
            validate_fx_params(node.type, node.params)
        for lyr in proj.layers:
            assert isinstance(lyr.source, SynthSource)
            validate_synth_params(lyr.source.engine, lyr.source.params)
    for style in ("game_sfx_punchy", "game_ui_clean", "game_ambience_loop", "cinematic_heavy", "retro_psx"):
        for node in build_auto_master_chain(build_template("impact_punch"), style)[0]:
            validate_fx_params(node.type, node.params)


@pytest.mark.parametrize(
    ("fx_type", "params", "expected"),
    [
        ("parametric_eq", {"frequency": 1000}, "did you mean 'freq_hz'"),
        ("parametric_eq", {"bands": [{"type": "bell", "gain": 3}]}, "did you mean 'gain_db'"),
        ("parametric_eq", {"gain_db": 500}, "between -48 and 48"),
        ("reverb", {"decay": 3}, "Valid: room_size"),
        ("distortion", {"mode": "fuzz"}, "one of soft_clip"),
        ("limiter", {"ceiling_dbtp": float("nan")}, "finite number"),
    ],
)
def test_bad_fx_params_are_rejected_with_a_hint(svc: AudioMasterService, fx_type, params, expected) -> None:  # noqa: ANN001
    before = svc.store.project.core_state_dict()
    with pytest.raises(ValueError, match=expected):
        svc.add_fx("master", fx_type, params)
    assert svc.store.project.core_state_dict() == before


def test_rejected_edit_changes_nothing_and_keeps_undo_and_redo(svc: AudioMasterService) -> None:
    lid = svc.store.project.layers[0].id
    svc.update_layer(lid, {"gain_db": -7.0})
    svc.update_layer(lid, {"gain_db": -9.0})
    svc.undo()
    before = svc.store.project.core_state_dict()

    for bad in (
        {"gain_db": -3.0, "role": "banana"},  # first field is valid: must be rolled back too
        {"gain_db": 500},
        {"gain": -6},
        {"envelope": {"fade_ms": 5}},
        {"source": {"params": {"freq": 200}}},
        {"source": {"reverse": True}},
    ):
        with pytest.raises(ValueError):
            svc.update_layer(lid, bad)
    with pytest.raises(KeyError):
        svc.remove_layer("nope")

    after = svc.store.project.core_state_dict()
    before.pop("updated_at"), after.pop("updated_at")
    assert after == before
    assert svc.redo()["redone"]
    assert svc.store.project.layers[0].gain_db == -9.0
    assert svc.undo()["undone"] and svc.undo()["undone"]
    assert not svc.undo()["undone"], "failed edits must not add undo steps"


def test_valid_edits_still_work(svc: AudioMasterService) -> None:
    lid = svc.store.project.layers[0].id
    svc.update_layer(
        lid,
        {"gain_db": -4, "envelope": {"fade_out_ms": 30}, "source": {"seed": 5, "params": {"cutoff_end_hz": "2000"}}},
    )
    lyr = svc.store.project.layers[0]
    assert (lyr.gain_db, lyr.envelope.fade_out_ms, lyr.source.seed) == (-4, 30, 5)
    assert lyr.source.params["cutoff_end_hz"] == 2000.0


async def test_mcp_errors_tell_the_agent_what_went_wrong(svc: AudioMasterService, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUDIOMASTER_MCP_FORCE_LOCAL", "1")
    mcp = create_mcp_server(local_service=svc)
    with pytest.raises(ToolError, match="Layer 'nope' not found"):
        await mcp.call_tool("layer_remove", {"layer_id": "nope"})
    with pytest.raises(ToolError, match="did you mean 'freq_hz'"):
        await mcp.call_tool("fx_add", {"fx_type": "parametric_eq", "params": {"frequency": 900}})
    docs = {t.name: t.description or "" for t in await mcp.list_tools()}
    assert "room_size=0.45 [0..1]" in docs["fx_add"]
    assert "material=metal|wood|glass|stone" not in docs["fx_add"] and "metal|wood|glass|stone" in docs["layer_add_synth"]


def test_api_explains_errors_and_only_serves_the_local_studio(tmp_path: Path) -> None:
    app = create_app(data_dir=tmp_path)
    with TestClient(app, base_url=LOCAL) as client:
        r = client.post("/api/layers/synth", json={"name": "x", "engine": "modal", "params": {"freq": 200}})
        assert r.status_code == 400 and "base_hz" in r.json()["detail"]
        r = client.patch("/api/master", json={"ceiling_dbtp": 5})
        assert r.status_code == 400 and "ceiling_dbtp" in r.json()["detail"]

        # No Origin (MCP, scripts), the Studio itself, and the Vite dev server are allowed
        for origin in (None, LOCAL, "http://localhost:5173"):
            headers = {"Origin": origin} if origin else {}
            assert client.get("/api/health", headers=headers).status_code == 200
        for origin in ("https://evil.example", "null", "http://127.0.0.1:9999"):
            assert client.post("/api/project/undo", json={}, headers={"Origin": origin}).status_code == 403
        assert client.get("/api/state", headers={"Host": "rebound.evil.example"}).status_code == 403

        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("ws://127.0.0.1:8765/ws", headers={"Origin": "https://evil.example"}):
                pass
        with client.websocket_connect("ws://127.0.0.1:8765/ws", headers={"Origin": LOCAL}) as ws:
            assert ws.receive_json()["type"] == "initial_state"


def test_library_search_sends_special_characters_intact(svc: AudioMasterService, monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    seen: list[httpx.URL] = []

    def fake_request(self, method, url, json=None, params=None):  # noqa: ANN001, ANN202
        req = httpx.Request(method, url, params=params)
        seen.append(req.url)
        return httpx.Response(200, json={}, request=req)

    monkeypatch.setattr(httpx.Client, "request", fake_request)
    StudioBridge(LOCAL).call_http("GET", "/api/library/search", params={"q": "sword & shield #2", "limit": 3, "category": None})
    assert dict(seen[0].params) == {"q": "sword & shield #2", "limit": "3"}


def test_library_search_ignores_lone_symbols(svc: AudioMasterService, tmp_path: Path) -> None:
    lib = tmp_path / "lib" / "WEAPONS"
    lib.mkdir(parents=True)
    (lib / "Sword_Shield_Hit.wav").write_bytes(b"")
    (lib / "Sword_Swing.wav").write_bytes(b"")
    svc.library.add_root(tmp_path / "lib")
    hits = [i["filename"] for i in svc.library_search("sword & shield")["items"]]
    assert "Sword_Shield_Hit.wav" in hits and "Sword_Swing.wav" not in hits


def test_prune_removes_only_old_generated_renders(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(store_module, "MAX_RENDERS", 2)
    store = ProjectStore(tmp_path)
    old = time.time() - 7200
    names = [f"proj_0000000{i}_master_abcde{i}.wav" for i in range(5)] + ["my_own_recording.wav"]
    for i, name in enumerate(names):
        path = store.renders_dir / name
        path.write_bytes(b"x")
        os.utime(path, (old + i, old + i))
    fresh = store.renders_dir / "ab_123456_a.wav"
    fresh.write_bytes(b"x")

    assert store.prune_renders() == 4
    assert {p.name for p in store.renders_dir.iterdir()} == {fresh.name, names[4], "my_own_recording.wav"}
