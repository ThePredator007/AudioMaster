"""Signal-integrity unit tests for AudioMaster's surgical DSP and sample editing engine."""

from __future__ import annotations

import math

import numpy as np

from backend.engine.analyzer import analyze_audio
from backend.engine.dsp import (
    compute_true_peak_dbtp,
    fx_limiter,
    fx_parametric_eq,
    fx_spectral_denoise,
    fx_transient_shaper,
)
from backend.engine.editing import make_seamless_loop, trim_audio


def test_parametric_eq_notch_attenuates_target_frequency() -> None:
    sr = 48000
    t = np.arange(sr) / sr
    # 1 kHz pure tone
    tone = (0.5 * np.sin(2 * math.pi * 1000.0 * t)).astype(np.float32)[np.newaxis, :]
    in_rms = float(np.sqrt(np.mean(tone**2)))

    out = fx_parametric_eq(tone, sr, {"type": "notch", "freq_hz": 1000.0, "q": 6.0})
    # Ignore initial filter settle (first 2000 samples)
    out_rms = float(np.sqrt(np.mean(out[:, 4000:] ** 2)))
    atten_db = 20.0 * math.log10(max(out_rms, 1e-12) / in_rms)
    assert atten_db < -18.0, f"Expected >= 18 dB notch attenuation, got {atten_db:.2f} dB"


def test_transient_shaper_increases_crest_factor() -> None:
    sr = 48000
    n = int(0.6 * sr)
    t = np.arange(n) / sr
    # Percussive burst followed by sustained tail
    env = np.exp(-t / 0.015) * 0.6 + np.exp(-t / 0.25) * 0.25
    sig = (env * np.sin(2 * math.pi * 220.0 * t)).astype(np.float32)[np.newaxis, :]

    m_before = analyze_audio(sig, sr)
    shaped = fx_transient_shaper(sig, sr, {"attack_db": 9.0, "sustain_db": -6.0})
    m_after = analyze_audio(shaped, sr)

    assert m_after["crest_factor_db"] > m_before["crest_factor_db"] + 1.5


def test_true_peak_limiter_enforces_ceiling() -> None:
    sr = 48000
    t = np.arange(int(0.5 * sr)) / sr
    hot = (2.5 * np.sin(2 * math.pi * 440.0 * t)).astype(np.float32)
    stereo = np.vstack([hot, hot])

    limited = fx_limiter(stereo, sr, {"ceiling_dbtp": -1.0, "release_ms": 40.0})
    tp = compute_true_peak_dbtp(limited)
    assert tp <= -0.95, f"True peak exceeded ceiling: {tp} dBTP"


def test_zero_crossing_snap_eliminates_edge_click() -> None:
    sr = 48000
    t = np.arange(sr) / sr
    wave = np.sin(2 * math.pi * 300.0 * t).astype(np.float32)[np.newaxis, :]
    # Pick trim points deliberately near peaks (not zero crossings)
    trimmed = trim_audio(wave, sr, trim_start_ms=100.83, trim_end_ms=300.83, zero_crossing_snap=True)
    assert abs(float(trimmed[0, 0])) < 0.06
    assert abs(float(trimmed[0, -1])) < 0.06


def test_seamless_loop_reduces_seam_discontinuity() -> None:
    sr = 48000
    n = int(2.0 * sr)
    t = np.arange(n) / sr
    # Signal with strong amplitude ramp so raw wrap-around clicks hard
    raw = (np.linspace(0.1, 0.85, n) * np.sin(2 * math.pi * 123.45 * t)).astype(np.float32)
    stereo = np.vstack([raw, raw])

    raw_metrics = analyze_audio(stereo, sr, loop_enabled=True)
    looped = make_seamless_loop(stereo, sr, crossfade_ms=250.0)
    loop_metrics = analyze_audio(looped, sr, loop_enabled=True)

    assert loop_metrics["loop_seam"]["edge_rms_diff_db"] < raw_metrics["loop_seam"]["edge_rms_diff_db"] * 0.25


def test_spectral_denoise_reduces_stationary_noise() -> None:
    sr = 48000
    rng = np.random.default_rng(7)
    n = sr
    noise = rng.normal(0.0, 0.05, n).astype(np.float32)
    # Add short tone burst in middle so quiet regions are pure noise
    t = np.arange(n) / sr
    burst = np.zeros(n, dtype=np.float32)
    burst[sr // 3 : sr // 2] = 0.6 * np.sin(2 * math.pi * 880.0 * t[sr // 3 : sr // 2])
    noisy = (noise + burst)[np.newaxis, :]

    cleaned = fx_spectral_denoise(noisy, sr, {"reduction_db": 18.0, "sensitivity": 1.6})
    noise_rms_before = float(np.sqrt(np.mean(noisy[:, : sr // 5] ** 2)))
    noise_rms_after = float(np.sqrt(np.mean(cleaned[:, : sr // 5] ** 2)))
    assert noise_rms_after < noise_rms_before * 0.5
