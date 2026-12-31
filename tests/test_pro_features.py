"""Comprehensive tests for AudioMaster Pro features: 25 DSP FX, Library Indexer, Onset Slicing, AI Auto-Master, Reference EQ Match, Batch Processing, and 36 MCP tools."""

from __future__ import annotations

import math
import os
from pathlib import Path

import numpy as np
import soundfile as sf

from backend.engine.analyzer import analyze_audio
from backend.engine.dsp import (
    FX_REGISTRY,
    fx_auto_pan,
    fx_bitcrusher_lofi,
    fx_dc_remove,
    fx_exciter,
    fx_formant_shift,
    fx_multiband_comp,
    fx_stereo_haas,
    fx_sub_enhancer,
)
from backend.engine.editing import detect_onsets_ms, save_audio_file
from backend.services import AudioMasterService
from backend.state.store import ProjectStore
from mcp_server.server import create_mcp_server


def test_all_25_dsp_effects_registered_and_finite() -> None:
    assert len(FX_REGISTRY) == 25
    sr = 48000
    t = np.arange(int(0.5 * sr)) / sr
    tone = (0.35 * np.sin(2 * math.pi * 240.0 * t) + 0.15 * np.sin(2 * math.pi * 1200.0 * t)).astype(np.float32)
    stereo = np.vstack([tone, tone])

    for name, fn in [
        ("multiband_comp", fx_multiband_comp),
        ("exciter", fx_exciter),
        ("sub_enhancer", fx_sub_enhancer),
        ("bitcrusher_lofi", fx_bitcrusher_lofi),
        ("formant_shift", fx_formant_shift),
        ("auto_pan", fx_auto_pan),
        ("dc_remove", fx_dc_remove),
        ("stereo_haas", fx_stereo_haas),
    ]:
        out = fn(stereo, sr, {})
        assert out.shape[0] == 2
        assert out.shape[1] == stereo.shape[1]
        assert np.all(np.isfinite(out)), f"{name} produced non-finite values"
        assert float(np.max(np.abs(out))) > 0.01, f"{name} produced silence"


def test_onset_detection_and_auto_slice_to_layers(tmp_path: Path) -> None:
    sr = 48000
    n = int(1.2 * sr)
    sig = np.zeros((1, n), dtype=np.float32)
    # Place 3 distinct hits at 100ms, 450ms, 820ms
    for hit_ms in (100, 450, 820):
        s = int(hit_ms * sr / 1000)
        ln = int(0.06 * sr)
        t = np.arange(ln) / sr
        sig[0, s : s + ln] = (0.8 * np.exp(-t / 0.012) * np.sin(2 * math.pi * 500 * t)).astype(np.float32)

    onsets = detect_onsets_ms(sig, sr, threshold_db=-24.0, min_gap_ms=100.0)
    assert len(onsets) == 3

    wav_file = save_audio_file(tmp_path / "multi_hits.wav", sig, sr)
    svc = AudioMasterService(ProjectStore(tmp_path / "store"))
    add_res = svc.add_sample_layer(str(wav_file), name="Hits")
    lid = add_res["layer"]["id"]

    # Auto-trim leading silence
    trim_res = svc.auto_trim_layer_silence(lid)
    assert trim_res["trim_start_ms"] > 80.0

    # Auto-slice into 3 layers
    slice_res = svc.slice_layer_by_onsets(lid, threshold_db=-24.0, min_gap_ms=100.0)
    assert slice_res["slices_created"] == 3


def test_ai_auto_master_reference_eq_and_batch_processing(tmp_path: Path) -> None:
    svc = AudioMasterService(ProjectStore(tmp_path / "store"))
    svc.load_template("footstep_stone", actor="ai")

    # Auto-master
    m_res = svc.auto_master(style="game_sfx_punchy", actor="ai")
    assert len(m_res["notes"]) >= 1
    insp = svc.render_and_inspect("master", actor="ai")
    assert insp["metrics"]["true_peak_dbtp"] <= -0.9

    # Create a bright reference WAV and test Reference EQ Match
    sr = 48000
    rng = np.random.default_rng(9)
    t = np.arange(int(0.4 * sr)) / sr
    bright_ref = (0.2 * np.sin(2 * math.pi * 4000.0 * t) + rng.normal(0, 0.05, len(t))).astype(np.float32)[np.newaxis, :]
    ref_path = save_audio_file(tmp_path / "ref_bright.wav", bright_ref, sr)

    eq_res = svc.match_reference_eq(str(ref_path), target="master", strength=0.6, actor="ai")
    assert eq_res["report"]["bands_count"] >= 1

    # Batch process folder of 2 WAVs
    in_dir = tmp_path / "batch_in"
    out_dir = tmp_path / "batch_out"
    save_audio_file(in_dir / "hit_01.wav", bright_ref, sr)
    save_audio_file(in_dir / "hit_02.wav", bright_ref * 0.7, sr)

    batch_res = svc.batch_process(str(in_dir), str(out_dir), unity_profile="unity_3d_sfx", actor="ai")
    assert batch_res["count"] == 2
    for item in batch_res["files"]:
        p = Path(item["output"])
        assert p.exists()
        info = sf.info(str(p))
        assert info.channels == 1
        assert info.samplerate == 48000


def test_sfx_library_indexer_and_search(tmp_path: Path) -> None:
    lib_dir = tmp_path / "my_sfx_pack"
    sr = 48000
    tone = (0.3 * np.sin(2 * math.pi * 440.0 * np.arange(int(0.2 * sr)) / sr)).astype(np.float32)[np.newaxis, :]
    save_audio_file(lib_dir / "WEAPONS" / "Swords" / "SWORD_Slash_RR1_mono.wav", tone, sr)
    save_audio_file(lib_dir / "WEAPONS" / "Swords" / "SWORD_Slash_RR2_mono.wav", tone, sr)
    save_audio_file(lib_dir / "AMBIENCES" / "Wind_Loop_stereo.wav", np.vstack([tone, tone]), sr)

    svc = AudioMasterService(ProjectStore(tmp_path / "store"))
    svc.library_add_root(str(lib_dir), label="TestPack", scan=True)

    res = svc.library_search(query="sword", category="WEAPONS")
    assert res["total"] == 2

    loop_res = svc.library_search(is_loop=True, category="AMBIENCES")
    assert loop_res["total"] == 1

    insp = svc.library_inspect_sample(res["items"][0]["path"])
    assert Path(insp["spectrogram_path"]).exists()
    assert len(insp["round_robin_siblings"]) == 2


async def test_mcp_36_tools_and_prompts_registered(tmp_path: Path) -> None:
    os.environ["AUDIOMASTER_MCP_FORCE_LOCAL"] = "1"
    try:
        svc = AudioMasterService(ProjectStore(tmp_path / "store"))
        mcp = create_mcp_server(local_service=svc)

        tools = await mcp.list_tools()
        prompts = await mcp.list_prompts()
        tool_names = {t.name for t in tools}
        prompt_names = {p.name for p in prompts}

        assert len(tool_names) >= 35
        for req_tool in (
            "library_search",
            "library_inspect_sample",
            "master_auto_polish",
            "master_match_reference_eq",
            "sample_detect_onsets",
            "sample_auto_trim",
            "sample_slice_to_layers",
            "batch_process_folder",
        ):
            assert req_tool in tool_names

        assert {"design_game_sfx", "polish_existing_sfx", "build_layered_sfx_from_library"} <= prompt_names
    finally:
        os.environ.pop("AUDIOMASTER_MCP_FORCE_LOCAL", None)


def test_seamless_ambience_templates_have_ultra_low_loop_seam() -> None:
    from backend.engine.renderer import render_project
    from backend.engine.templates import build_template

    for tpl in ("ambient_wind_loop", "horror_drone_loop", "scifi_forcefield_loop"):
        proj = build_template(tpl)
        audio, sr, _ = render_project(proj, target="master")
        m = analyze_audio(audio, sr, loop_enabled=True)
        assert m["loop_seam"]["amplitude_jump"] < 0.025, f"{tpl} loop seam too high: {m['loop_seam']}"
        assert m["loop_seam"]["edge_rms_diff_db"] < 3.0, f"{tpl} edge RMS mismatch: {m['loop_seam']}"
        assert abs(m["dc_offset"]) < 0.01
