"""Measured guarantees: loudness, limiting, loops, aliasing, variations, and resonance warnings."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from backend.engine.analyzer import analyze_audio
from backend.engine.dsp import compute_true_peak_dbtp, fx_distortion, fx_limiter, fx_normalize
from backend.engine.editing import apply_playback_rate
from backend.engine.exporter import export_for_unity
from backend.engine.param_specs import SYNTH_PARAM_SPECS
from backend.engine.renderer import render_project
from backend.engine.templates import build_template
from backend.engine.variations import PITCH_PARAM_KEYS, mutate_project_for_variation

SR = 48000
T = np.arange(SR) / SR


def _tone(freq: float, amp: float = 0.5) -> np.ndarray:
    return (amp * np.sin(2 * math.pi * freq * T)).astype(np.float32)[np.newaxis, :]


def _rms_db(x: np.ndarray) -> float:
    return 20 * math.log10(float(np.sqrt(np.mean(x.astype(np.float64) ** 2))) + 1e-12)


@pytest.mark.parametrize("level_db", [-40, -20, -6, -1.5])
def test_limiter_leaves_audio_below_the_ceiling_untouched(level_db: float) -> None:
    x = _tone(440, 10 ** (level_db / 20))
    assert np.array_equal(fx_limiter(x, SR, {"ceiling_dbtp": -1.0}), x)


def test_limiter_holds_ceiling_without_pulling_down_the_rest() -> None:
    rng = np.random.default_rng(3)
    x = rng.normal(0, 0.05, (2, SR)).astype(np.float32)
    x[:, SR // 2 : SR // 2 + 40] += 2.0
    y = fx_limiter(x, SR, {"ceiling_dbtp": -1.0, "release_ms": 50})
    assert -1.3 < compute_true_peak_dbtp(y) <= -0.99
    assert abs(_rms_db(y[:, : SR // 3]) - _rms_db(x[:, : SR // 3])) < 0.05
    assert abs(_rms_db(y[:, -SR // 4 :]) - _rms_db(x[:, -SR // 4 :])) < 0.05


@pytest.mark.parametrize("target", [-30.0, -20.0, -16.0])
def test_requested_loudness_is_delivered(target: float) -> None:
    x = np.random.default_rng(1).normal(0, 0.05, (2, SR * 2)).astype(np.float32)
    y = fx_normalize(x, SR, {"mode": "lufs", "target_lufs": target})
    assert analyze_audio(y, SR)["integrated_lufs"] == pytest.approx(target, abs=0.2)


@pytest.mark.parametrize("channels", [1, 2])
def test_master_target_loudness_is_met_in_mono_and_stereo(channels: int) -> None:
    proj = build_template("footstep_wood")
    proj.channels = channels
    proj.master_bus.target_lufs = -26.0
    audio, sr, _ = render_project(proj)
    assert audio.shape[0] == channels
    assert analyze_audio(audio, sr)["integrated_lufs"] == pytest.approx(-26.0, abs=0.2)


@pytest.mark.parametrize("project_sr", [48000, 44100])
def test_exported_loop_keeps_length_loudness_and_seam(tmp_path: Path, project_sr: int) -> None:
    proj = build_template("ambient_wind_loop")
    proj.sample_rate = project_sr
    res = export_for_unity(proj, tmp_path, "unity_ambience_loop", format_override="wav", variation_count=2)
    for f in res["files"]:
        assert f["duration_ms"] == pytest.approx(proj.loop_config.target_duration_ms, abs=0.1)
        assert f["integrated_lufs"] == pytest.approx(-20.0, abs=0.3)
        data, _ = sf.read(f["path"], always_2d=True)
        steps = np.abs(np.diff(data, axis=0))
        assert np.max(np.abs(data[0] - data[-1])) <= np.percentile(steps, 99.9) * 1.5


def test_loop_project_stays_a_loop_in_the_3d_profile(tmp_path: Path) -> None:
    res = export_for_unity(build_template("horror_drone_loop"), tmp_path, "unity_3d_sfx")
    assert res["files"][0]["duration_ms"] == pytest.approx(3600.0, abs=0.1)
    assert '"loop": true' in Path(res["manifest_path"]).read_text(encoding="utf-8")


def test_speeding_up_and_distorting_do_not_alias() -> None:
    fast = apply_playback_rate(_tone(15000), 2.0)  # 30 kHz cannot exist at 48 kHz
    assert fast.shape[1] == SR // 2
    assert _rms_db(fast) < _rms_db(_tone(15000)) - 40
    assert _rms_db(apply_playback_rate(_tone(1000), 1.3)) == pytest.approx(_rms_db(_tone(1000)), abs=0.1)

    for mode in ("soft_clip", "hard_clip", "tube"):
        y = fx_distortion(_tone(7000), SR, {"mode": mode, "drive_db": 24})[0]
        spec = np.abs(np.fft.rfft(y * np.hanning(SR)))
        # 5th harmonic (35 kHz) would fold to 13 kHz
        assert 20 * math.log10(spec[12998:13003].max() / spec[7000]) < -50, mode


def test_variations_shift_pitch_on_every_engine_that_has_one() -> None:
    for engine, spec in SYNTH_PARAM_SPECS.items():
        if engine != "noise":  # noise has a filter instead of a pitch
            assert set(spec) & set(PITCH_PARAM_KEYS), engine
    for tpl, key in (("glass_shatter", "min_freq_hz"), ("horror_drone_loop", "root_hz")):
        proj = build_template(tpl)
        var, _ = mutate_project_for_variation(proj, np.random.default_rng(4), pitch_cents_range=200)
        pairs = [(a.source.params[key], b.source.params[key]) for a, b in zip(proj.layers, var.layers) if key in a.source.params]
        assert pairs and all(a != b for a, b in pairs)


def test_resonance_warning_flags_ringing_noise_but_not_tonal_sounds() -> None:
    noise = np.random.default_rng(8).normal(0, 0.08, SR)
    assert not any("HARSH" in d for d in analyze_audio(noise[np.newaxis, :], SR)["diagnostics"])

    ringing = analyze_audio((noise + 0.03 * np.sin(2 * math.pi * 4200 * T))[np.newaxis, :], SR)
    assert any("HARSH" in d for d in ringing["diagnostics"])
    assert [p["freq_hz"] for p in ringing["resonant_peaks"] if p["harsh"]] == [pytest.approx(4200, abs=20)]

    bell = sum(np.sin(2 * math.pi * f * T) * np.exp(-T * 4) * a for f, a in ((900, 0.3), (2100, 0.2), (3700, 0.15), (5300, 0.1)))
    diag = analyze_audio((bell + noise * 0.02)[np.newaxis, :], SR)["diagnostics"]
    assert not any("HARSH" in d for d in diag) and any(d.startswith("INFO") for d in diag)

    warned = 0
    for tpl in ("sword_slash", "ui_confirm", "ui_click", "impact_punch", "footstep_stone"):
        audio, sr, _ = render_project(build_template(tpl))
        warned += any("HARSH" in d for d in analyze_audio(audio, sr)["diagnostics"])
    assert warned == 0
