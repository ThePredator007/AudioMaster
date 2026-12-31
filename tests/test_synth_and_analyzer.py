"""Tests for procedural Game SFX templates and AI Ears diagnostic analyzer."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from backend.engine.analyzer import analyze_audio, render_diagnostic_png
from backend.engine.renderer import render_project
from backend.engine.templates import TEMPLATE_BUILDERS, build_template


def test_all_game_sfx_templates_render_cleanly_and_deterministically() -> None:
    assert len(TEMPLATE_BUILDERS) == 22
    for tpl_id in TEMPLATE_BUILDERS:
        p1 = build_template(tpl_id)
        p2 = build_template(tpl_id)
        a1, sr1, lr1 = render_project(p1, target="master")
        a2, sr2, _ = render_project(p2, target="master")

        assert sr1 == sr2 == 48000
        assert a1.shape == a2.shape
        assert a1.shape[1] > 100
        assert np.all(np.isfinite(a1)), f"Non-finite audio in template {tpl_id}"
        assert float(np.max(np.abs(a1))) > 0.02, f"Template {tpl_id} rendered silent"
        assert np.allclose(a1, a2, atol=1e-5), f"Template {tpl_id} was not deterministic"
        assert len(lr1) == len(p1.layers)


def test_ai_ears_detects_clipping_and_resonance_and_renders_png(tmp_path: Path) -> None:
    sr = 48000
    t = np.arange(int(0.8 * sr)) / sr
    rng = np.random.default_rng(42)
    # Broadband pink-ish noise + sharp harsh resonance at 3200 Hz + deliberate clip spike
    sig = rng.normal(0.0, 0.06, len(t)) + 0.35 * np.sin(2 * math.pi * 3200.0 * t)
    sig[int(0.12 * sr) : int(0.125 * sr)] = 1.0  # clip at 120ms
    stereo = np.vstack([sig, sig]).astype(np.float32)

    metrics = analyze_audio(stereo, sr)
    assert metrics["clip_sample_count"] > 0
    assert any(abs(ts - 120.0) < 10.0 for ts in metrics["clip_timestamps_ms"])
    assert any(abs(pk["freq_hz"] - 3200.0) < 120.0 for pk in metrics["resonant_peaks"])
    assert any("CLIPPING" in d for d in metrics["diagnostics"])

    png_path = render_diagnostic_png(stereo, sr, metrics, tmp_path / "inspect.png", title="Test Signal")
    assert png_path.exists()
    assert png_path.stat().st_size > 15_000
