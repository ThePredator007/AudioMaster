"""End-to-end closed-loop tests for Variations, Unity Export, FastAPI API, and MCP Server tools."""

from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi.testclient import TestClient
import soundfile as sf

from backend.api.server import create_app
from backend.services import AudioMasterService
from backend.state.store import ProjectStore
from mcp_server.server import create_mcp_server


def test_closed_loop_variations_and_unity_3d_export(tmp_path: Path) -> None:
    store = ProjectStore(data_dir=tmp_path)
    svc = AudioMasterService(store=store)

    svc.load_template("footstep_stone", actor="ai")
    svc.save_snapshot("v0_raw", note="Before surgical polish", actor="ai")

    # AI inspects initial render
    insp0 = svc.render_and_inspect(target="master", actor="ai")
    assert Path(insp0["audio_path"]).exists()
    assert Path(insp0["spectrogram_path"]).exists()

    # AI adds Transient Shaper + Parametric EQ & checks A/B diff
    svc.add_fx("master", "transient_shaper", {"attack_db": 4.0, "sustain_db": -2.0}, actor="ai")
    svc.add_fx("master", "parametric_eq", {"type": "high_shelf", "freq_hz": 4500, "gain_db": 2.0, "q": 0.7}, actor="ai")
    ab = svc.compare_snapshots_ab("v0_raw", "current", actor="ai")
    assert Path(ab["comparison_png"]).exists()
    assert "integrated_lufs" in ab["deltas_b_minus_a"]

    # Generate 4 organic variations
    vars_res = svc.generate_variations(count=4, intensity="medium", base_seed=77, actor="ai")
    assert vars_res["count"] == 4
    durations = [v["duration_ms"] for v in vars_res["variations"]]
    assert all(d > 50.0 for d in durations)

    # Export for Unity 3D SFX (must be Mono, 48kHz, 16-bit WAV, <= -0.95 dBTP)
    unity_assets = tmp_path / "MyUnityProject" / "Assets"
    exp = svc.export_unity(
        profile_name="unity_3d_sfx",
        category="Footsteps",
        asset_name="stone_boot",
        variation_count=3,
        bit_depth=16,
        unity_project_assets_dir=str(unity_assets),
        actor="ai",
    )
    assert exp["count"] == 3
    assert Path(exp["manifest_path"]).exists()
    for f in exp["files"]:
        p = Path(f["path"])
        assert p.exists()
        info = sf.info(str(p))
        assert info.samplerate == 48000
        assert info.channels == 1
        assert info.subtype == "PCM_16"
        assert f["true_peak_dbtp"] <= -0.9


def test_fastapi_endpoints_roundtrip(tmp_path: Path) -> None:
    app = create_app(data_dir=tmp_path)
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        r = client.get("/api/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

        r_tpl = client.post("/api/project/template", json={"template_id": "laser_zap", "actor": "user"})
        assert r_tpl.status_code == 200
        proj = r_tpl.json()["project"]
        assert proj["name"] == "Sci-Fi Laser Zap"

        r_insp = client.post("/api/render/inspect", json={"target": "master", "actor": "user"})
        assert r_insp.status_code == 200
        insp = r_insp.json()
        assert insp["metrics"]["duration_ms"] > 100

        # Static file serving for audio & spectrogram PNG
        assert client.get(insp["audio_url"]).status_code == 200
        assert client.get(insp["spectrogram_url"]).status_code == 200


async def test_mcp_server_tool_execution(tmp_path: Path) -> None:
    os.environ["AUDIOMASTER_MCP_FORCE_LOCAL"] = "1"
    try:
        store = ProjectStore(data_dir=tmp_path)
        svc = AudioMasterService(store=store)
        mcp = create_mcp_server(local_service=svc)

        tools = await mcp.list_tools()
        tool_names = {t.name for t in tools}
        assert "template_load" in tool_names
        assert "audio_render_and_inspect" in tool_names
        assert "fx_add" in tool_names
        assert "export_unity" in tool_names
        assert len(tool_names) >= 24

        await mcp.call_tool("template_load", {"template_id": "sword_slash"})
        await mcp.call_tool("snapshot_save", {"name": "base"})
        res = await mcp.call_tool(
            "audio_render_and_inspect",
            {"target": "master", "include_spectrogram_image": True, "include_inline_audio": True},
        )
        # Verify multimodal content blocks: JSON text + Spectrogram PNG + Audio WAV
        blocks = res.content if hasattr(res, "content") else (res[0] if isinstance(res, tuple) else res)
        types_returned = [b.type for b in blocks]
        assert "text" in types_returned
        assert "image" in types_returned
        assert "audio" in types_returned

        meta = json.loads(blocks[0].text)
        assert Path(meta["audio_path"]).exists()
        assert meta["metrics"]["true_peak_dbtp"] <= -0.9
    finally:
        os.environ.pop("AUDIOMASTER_MCP_FORCE_LOCAL", None)
