"""AI Mastering Assistant, Reference EQ Matcher, and Batch Folder Processor."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Literal

import numpy as np
from scipy import signal

from backend.engine.analyzer import analyze_audio
from backend.engine.dsp import apply_fx_chain
from backend.engine.editing import ensure_2d, load_audio_file
from backend.engine.exporter import UNITY_PROFILES, UnityProfileName, _postprocess_for_profile, _write_encoded
from backend.engine.renderer import render_project
from backend.models.project import EffectNode, Project

MasterStyle = Literal[
    "game_sfx_punchy",
    "game_ui_clean",
    "game_ambience_loop",
    "cinematic_heavy",
    "retro_psx",
]

EQ_MATCH_CENTERS_HZ = [60.0, 140.0, 320.0, 750.0, 1600.0, 3200.0, 6400.0, 12000.0]


def build_auto_master_chain(
    project: Project,
    style: MasterStyle = "game_sfx_punchy",
) -> tuple[list[EffectNode], float | None, float, list[str]]:
    """Inspect current audio and craft a surgical, non-destructive Master Bus chain."""
    audio, sr, _ = render_project(project, target="master")
    metrics = analyze_audio(audio, sr, loop_enabled=project.loop_config.enabled)

    chain: list[EffectNode] = []
    notes: list[str] = []

    # 1. Always clean sub-rumble / DC offset
    hp_hz = 25.0 if style in ("cinematic_heavy", "game_ambience_loop") else 35.0
    if style == "game_ui_clean":
        hp_hz = 60.0
    eq_bands: list[dict[str, Any]] = [{"type": "high_pass", "freq_hz": hp_hz, "q": 0.707}]
    notes.append(f"High-pass cleanup at {hp_hz} Hz")

    # 2. Surgical resonance taming (only peaks judged harsh; the partials of a tonal sound are its character)
    for pk in [p for p in metrics.get("resonant_peaks", []) if p["harsh"]][:2]:
        f_hz = pk["freq_hz"]
        prom = pk["prominence_db"]
        if prom >= 10.0:
            cut_db = -round(min(6.5, prom * 0.25), 1)
            eq_bands.append({"type": "bell", "freq_hz": round(f_hz, 1), "gain_db": cut_db, "q": 5.5})
            notes.append(f"Tamed harsh resonance at {f_hz:.0f} Hz ({cut_db} dB)")

    # 3. Style-specific tonal & dynamic sculpting
    target_lufs: float | None = -14.0
    ceiling_dbtp = -1.0

    if style == "game_sfx_punchy":
        # Add presence if dull, or warmth if thin
        if metrics["spectral_centroid_hz"] < 1400.0:
            eq_bands.append({"type": "high_shelf", "freq_hz": 4200.0, "gain_db": 2.0, "q": 0.7})
            notes.append("Added +2 dB air/presence shelf")
        chain.append(EffectNode(type="parametric_eq", name="AI Surgical EQ", params={"bands": eq_bands}))
        if metrics["crest_factor_db"] < 10.0:
            chain.append(EffectNode(type="transient_shaper", name="AI Punch", params={"attack_db": 3.5, "sustain_db": -1.5}))
            notes.append("Boosted attack transient (+3.5 dB) for crisp gameplay punch")
        chain.append(EffectNode(type="multiband_comp", name="AI Glue Comp", params={"low_gain_db": 1.0, "mid_gain_db": 0.5}))
        target_lufs = -13.5
        ceiling_dbtp = -1.0

    elif style == "game_ui_clean":
        eq_bands.append({"type": "high_shelf", "freq_hz": 6500.0, "gain_db": 1.5, "q": 0.7})
        chain.append(EffectNode(type="parametric_eq", name="AI UI EQ", params={"bands": eq_bands}))
        chain.append(EffectNode(type="compressor", name="AI Gentle Comp", params={"threshold_db": -18.0, "ratio": 2.5, "attack_ms": 5.0, "release_ms": 60.0}))
        target_lufs = -15.0
        ceiling_dbtp = -1.0

    elif style == "game_ambience_loop":
        eq_bands.append({"type": "low_pass", "freq_hz": 12000.0, "q": 0.707})
        chain.append(EffectNode(type="parametric_eq", name="AI Ambience EQ", params={"bands": eq_bands}))
        if metrics["channels"] >= 2 and metrics["mono_correlation"] < 0.3:
            chain.append(EffectNode(type="stereo_width", name="AI Mono-Safe Width", params={"width": 0.65}))
            notes.append("Narrowed stereo width to improve Unity 3D mono compatibility")
        target_lufs = -20.0
        ceiling_dbtp = -1.5

    elif style == "cinematic_heavy":
        eq_bands.append({"type": "low_shelf", "freq_hz": 95.0, "gain_db": 2.5, "q": 0.75})
        chain.append(EffectNode(type="parametric_eq", name="AI Cinematic EQ", params={"bands": eq_bands}))
        chain.append(EffectNode(type="sub_enhancer", name="AI Sub Weight", params={"freq_hz": 95.0, "mix": 0.3, "drive": 1.5}))
        chain.append(EffectNode(type="multiband_comp", name="AI Heavy Multiband", params={"low_gain_db": 1.5, "mid_gain_db": 0.5, "high_gain_db": 1.0}))
        chain.append(EffectNode(type="exciter", name="AI Air Sheen", params={"freq_hz": 4000.0, "drive_db": 7.0, "mix": 0.22}))
        target_lufs = -12.0
        ceiling_dbtp = -1.0

    elif style == "retro_psx":
        chain.append(EffectNode(type="parametric_eq", name="AI Retro EQ", params={"bands": eq_bands}))
        chain.append(
            EffectNode(
                type="bitcrusher_lofi",
                name="AI PSX Crunch",
                params={"bit_depth": 10.0, "sample_rate_hz": 22050.0, "bandpass_low_hz": 110.0, "bandpass_high_hz": 9500.0, "noise_floor_db": -62.0, "mix": 0.75},
            )
        )
        target_lufs = -14.0
        ceiling_dbtp = -1.0

    chain.append(EffectNode(type="limiter", name="AI True-Peak Ceiling", params={"ceiling_dbtp": ceiling_dbtp}))
    return chain, target_lufs, ceiling_dbtp, notes


def compute_reference_eq_match(
    source_audio: np.ndarray,
    ref_audio: np.ndarray,
    sr: int,
    strength: float = 0.65,
    max_band_db: float = 8.0,
) -> tuple[EffectNode, dict[str, Any]]:
    """Compute an 8-band Parametric EQ matching the spectral balance of source_audio to ref_audio."""
    src_m = np.mean(ensure_2d(source_audio), axis=0).astype(np.float64)
    ref_m = np.mean(ensure_2d(ref_audio), axis=0).astype(np.float64)

    nperseg = min(4096, max(256, 2 ** int(math.log2(max(256, min(len(src_m), len(ref_m)))))))
    f_s, p_s = signal.welch(src_m, fs=sr, nperseg=nperseg, noverlap=nperseg // 2)
    f_r, p_r = signal.welch(ref_m, fs=sr, nperseg=nperseg, noverlap=nperseg // 2)

    # Normalize total power so we match tonal shape, not raw volume
    p_s = p_s / (np.sum(p_s) + 1e-20)
    p_r = p_r / (np.sum(p_r) + 1e-20)

    strength = float(np.clip(strength, 0.1, 1.0))
    bands: list[dict[str, Any]] = []
    report: dict[str, float] = {}

    for fc in EQ_MATCH_CENTERS_HZ:
        lo = fc / math.sqrt(2.0)
        hi = fc * math.sqrt(2.0)
        ms = (f_s >= lo) & (f_s < hi)
        mr = (f_r >= lo) & (f_r < hi)
        if not np.any(ms) or not np.any(mr):
            continue
        es = float(np.sum(p_s[ms])) + 1e-16
        er = float(np.sum(p_r[mr])) + 1e-16
        diff_db = 10.0 * math.log10(er / es)
        applied = float(np.clip(diff_db * strength, -max_band_db, max_band_db))
        report[f"{int(fc)}Hz"] = round(applied, 2)
        if abs(applied) >= 0.4:
            bands.append({"type": "bell", "freq_hz": fc, "gain_db": round(applied, 2), "q": 1.2})

    node = EffectNode(type="parametric_eq", name="Reference Match EQ", params={"bands": bands})
    return node, {"strength": strength, "band_adjustments_db": report, "bands_count": len(bands)}


def batch_process_folder(
    input_dir: str | Path,
    output_dir: str | Path,
    fx_chain: list[EffectNode],
    unity_profile: UnityProfileName = "unity_3d_sfx",
    max_files: int = 100,
) -> dict[str, Any]:
    """Batch-apply a project's Master FX chain + Unity profile to a folder of audio files."""
    in_root = Path(input_dir).resolve()
    out_root = Path(output_dir).resolve()
    if not in_root.exists():
        raise FileNotFoundError(f"Input folder not found: {in_root}")
    out_root.mkdir(parents=True, exist_ok=True)
    profile = dict(UNITY_PROFILES[unity_profile])
    ext = profile["format"]

    files = sorted(
        [p for p in in_root.rglob("*") if p.is_file() and p.suffix.lower() in {".wav", ".ogg", ".mp3", ".flac"}]
    )[:max_files]

    processed: list[dict[str, Any]] = []
    for fpath in files:
        audio, sr = load_audio_file(fpath, target_sr=int(profile["sample_rate"]))
        audio = apply_fx_chain(audio, sr, fx_chain)
        proc, out_sr = _postprocess_for_profile(audio, sr, profile)
        rel = fpath.relative_to(in_root).with_suffix(f".{ext}")
        dest = out_root / rel
        _write_encoded(proc, out_sr, dest, fmt=ext, bit_depth=int(profile["bit_depth"]))
        m = analyze_audio(proc, out_sr, loop_enabled=bool(profile.get("force_loop")))
        processed.append(
            {
                "source": str(fpath),
                "output": str(dest),
                "duration_ms": m["duration_ms"],
                "integrated_lufs": m["integrated_lufs"],
                "true_peak_dbtp": m["true_peak_dbtp"],
            }
        )

    return {
        "input_dir": str(in_root),
        "output_dir": str(out_root),
        "profile": unity_profile,
        "count": len(processed),
        "files": processed,
    }
