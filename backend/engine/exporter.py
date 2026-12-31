"""Unity-first game engine audio export pipeline (Mono 3D SFX, Stereo UI, Loops, Variation Packs)."""

from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import tempfile
from typing import Any, Callable, Literal

import numpy as np

from backend.engine.analyzer import analyze_audio
from backend.engine.dsp import compute_true_peak_dbtp, fx_limiter, fx_parametric_eq, lufs_gain_db
from backend.engine.editing import (
    db_to_linear,
    ensure_2d,
    make_seamless_loop,
    process_circular,
    resample_audio,
    save_audio_file,
    to_channels,
    trim_audio,
)
from backend.engine.renderer import render_project
from backend.engine.variations import INTENSITY_PRESETS, mutate_project_for_variation, use_recorded_takes
from backend.models.project import Project

UnityProfileName = Literal[
    "unity_3d_sfx",
    "unity_2d_ui",
    "unity_ambience_loop",
    "unity_voice",
]

UNITY_PROFILES: dict[str, dict[str, Any]] = {
    "unity_3d_sfx": {
        "description": "Unity 3D Spatial SFX — Mono, 48kHz, 16-bit WAV, tight leading-silence trim, -1.0 dBTP ceiling",
        "channels": 1,
        "sample_rate": 48000,
        "format": "wav",
        "bit_depth": 16,
        "trim_leading_silence": True,
        "trim_trailing_silence": True,
        "high_pass_hz": 30.0,
        "target_lufs": None,
        "ceiling_dbtp": -1.0,
        "force_loop": False,
        "unity_recommended_load_type": "DecompressOnLoad",
        "unity_spatial_blend": 1.0,
    },
    "unity_2d_ui": {
        "description": "Unity 2D UI SFX — Stereo, 48kHz, 16-bit WAV, crisp transient preservation, -1.0 dBTP ceiling",
        "channels": 2,
        "sample_rate": 48000,
        "format": "wav",
        "bit_depth": 16,
        "trim_leading_silence": True,
        "trim_trailing_silence": True,
        "high_pass_hz": 40.0,
        "target_lufs": -14.0,
        "ceiling_dbtp": -1.0,
        "force_loop": False,
        "unity_recommended_load_type": "DecompressOnLoad",
        "unity_spatial_blend": 0.0,
    },
    "unity_ambience_loop": {
        "description": "Unity Seamless Ambience Loop — Stereo, 48kHz, OGG Vorbis (or WAV), -20 LUFS, verified loop seam",
        "channels": 2,
        "sample_rate": 48000,
        "format": "ogg",
        "bit_depth": 16,
        "trim_leading_silence": False,
        "trim_trailing_silence": False,
        "high_pass_hz": 35.0,
        "target_lufs": -20.0,
        "ceiling_dbtp": -1.5,
        "force_loop": True,
        "unity_recommended_load_type": "Streaming",
        "unity_spatial_blend": 0.0,
    },
    "unity_voice": {
        "description": "Unity Dialogue/Voice — Mono, 48kHz, 16-bit WAV, 80Hz high-pass, -16 LUFS, -1.0 dBTP",
        "channels": 1,
        "sample_rate": 48000,
        "format": "wav",
        "bit_depth": 16,
        "trim_leading_silence": True,
        "trim_trailing_silence": True,
        "high_pass_hz": 80.0,
        "target_lufs": -16.0,
        "ceiling_dbtp": -1.0,
        "force_loop": False,
        "unity_recommended_load_type": "CompressedInMemory",
        "unity_spatial_blend": 0.5,
    },
}


# Loudness targets may push peaks this far into the limiter; more would flatten the attack of short sounds
MAX_LIMITING_DB = 3.0


def _slug(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "_", text.strip().lower()).strip("_")
    return s or "sfx"


def _auto_trim_silence(
    audio: np.ndarray,
    sr: int,
    trim_lead: bool,
    trim_trail: bool,
    threshold_db: float = -55.0,
) -> np.ndarray:
    arr = ensure_2d(audio)
    n = arr.shape[1]
    if n < 32:
        return arr
    thresh = 10.0 ** (threshold_db / 20.0)
    env = np.max(np.abs(arr), axis=0)
    active = np.flatnonzero(env > thresh)
    if len(active) == 0:
        return arr

    # Keep tiny 1ms head guard and 35ms tail fade guard
    start_ms = max(0.0, (int(active[0]) / sr) * 1000.0 - 1.0) if trim_lead else 0.0
    end_ms = min((n / sr) * 1000.0, (int(active[-1]) / sr) * 1000.0 + 35.0) if trim_trail else (n / sr) * 1000.0
    return trim_audio(arr, sr, trim_start_ms=start_ms, trim_end_ms=end_ms, zero_crossing_snap=True)


def _write_encoded(
    audio: np.ndarray,
    sr: int,
    out_path: Path,
    fmt: str,
    bit_depth: int = 16,
) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fmt_l = fmt.lower()
    if fmt_l == "wav":
        subtype = "PCM_24" if bit_depth == 24 else "PCM_16"
        return save_audio_file(out_path, audio, sr, subtype=subtype)

    # Encode OGG Vorbis / MP3 / FLAC via FFmpeg
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp_wav = Path(tmp.name)
    try:
        save_audio_file(tmp_wav, audio, sr, subtype="PCM_24")
        if fmt_l == "ogg":
            codec_args = ["-c:a", "libvorbis", "-q:a", "6"]
        elif fmt_l == "mp3":
            codec_args = ["-c:a", "libmp3lame", "-b:a", "192k"]
        else:
            codec_args = ["-c:a", "flac"]
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp_wav), *codec_args, str(out_path)]
        subprocess.run(cmd, check=True, capture_output=True)
    finally:
        tmp_wav.unlink(missing_ok=True)
    return out_path


def _postprocess_for_profile(
    audio: np.ndarray,
    sr: int,
    profile: dict[str, Any],
    loop_crossfade_ms: float = 200.0,
    already_looped: bool = False,
) -> tuple[np.ndarray, int]:
    """Apply an export profile. `already_looped` audio keeps its exact length and seam."""
    out = ensure_2d(audio)

    def run(step: Callable[[np.ndarray], np.ndarray], data: np.ndarray) -> np.ndarray:
        return process_circular(data, sr, step) if already_looped else step(data)

    target_sr = int(profile["sample_rate"])
    if sr != target_sr:
        if already_looped:
            n_out = int(round(out.shape[1] * target_sr / sr))
            # One second of wrapped context is a whole number of samples at both rates
            wrapped = np.pad(out, ((0, 0), (sr, sr)), mode="wrap")
            out = resample_audio(wrapped, sr, target_sr)[:, target_sr : target_sr + n_out]
        else:
            out = resample_audio(out, sr, target_sr)
        sr = target_sr

    # High-pass rumble/DC cleanup
    hp = profile.get("high_pass_hz")
    if hp:
        hp_params = {"bands": [{"type": "high_pass", "freq_hz": float(hp), "q": 0.707}]}
        out = run(lambda x: fx_parametric_eq(x, sr, hp_params), out)

    # Convert channels (e.g., Mono for Unity 3D spatialized SFX)
    out = to_channels(out, int(profile["channels"]))

    # Trim dead silence on one-shot SFX
    if not already_looped and (profile["trim_leading_silence"] or profile["trim_trailing_silence"]):
        out = _auto_trim_silence(
            out,
            sr,
            trim_lead=bool(profile["trim_leading_silence"]),
            trim_trail=bool(profile["trim_trailing_silence"]),
        )

    # Loudness & True-Peak safety ceiling
    ceiling = float(profile["ceiling_dbtp"])
    target_lufs = profile.get("target_lufs")
    if target_lufs is not None:
        headroom = ceiling - compute_true_peak_dbtp(out) + MAX_LIMITING_DB
        out = out * db_to_linear(min(lufs_gain_db(out, sr, float(target_lufs)), headroom))
    out = run(lambda x: fx_limiter(x, sr, {"ceiling_dbtp": ceiling}), out)

    # Enforce seamless loop AFTER dynamics, then apply constant-gain peak guard
    if profile.get("force_loop") and not already_looped:
        out = make_seamless_loop(out, sr, crossfade_ms=loop_crossfade_ms)
        tp = compute_true_peak_dbtp(out)
        if tp > ceiling:
            out = out * db_to_linear(ceiling - tp - 0.02)

    if profile.get("level_offset_db"):
        out = out * db_to_linear(float(profile["level_offset_db"]))
    return out, sr


def loudest_clean_lufs(project: Project, profile_name: UnityProfileName) -> float:
    """The loudest a sound can be exported before the limiter would audibly flatten it."""
    profile = {**UNITY_PROFILES[profile_name], "target_lufs": 0.0}
    raw, sr, _ = render_project(project, target="master")
    out, sr = _postprocess_for_profile(
        raw, sr, profile, project.loop_config.crossfade_ms, already_looped=project.loop_config.enabled
    )
    return float(analyze_audio(out, sr)["integrated_lufs"])


def export_for_unity(
    project: Project,
    output_root: Path,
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
) -> dict[str, Any]:
    """Export one-shot or multi-variation SFX pack formatted cleanly for Unity."""
    if profile_name not in UNITY_PROFILES:
        raise KeyError(f"Unknown Unity profile '{profile_name}'. Available: {list(UNITY_PROFILES.keys())}")

    profile = dict(UNITY_PROFILES[profile_name])
    if format_override:
        profile["format"] = format_override
    profile["bit_depth"] = bit_depth
    if not -60.0 <= level_offset_db <= 0.0:
        raise ValueError("level_offset_db must be between -60 and 0")
    if target_lufs is not None and not -60.0 <= target_lufs <= -5.0:
        raise ValueError("target_lufs must be between -60 and -5")
    profile["level_offset_db"] = level_offset_db
    # An explicit request wins, then the level chosen in the project, then the profile's default
    chosen = target_lufs if target_lufs is not None else project.master_bus.target_lufs
    if chosen is not None:
        profile["target_lufs"] = chosen

    cat_clean = re.sub(r"[^a-zA-Z0-9_-]+", "", category.strip()) or "General"
    cat_slug = _slug(cat_clean)
    name_slug = _slug(asset_name or project.name)

    if unity_project_assets_dir:
        base_dir = Path(unity_project_assets_dir).resolve() / "Audio" / "SFX" / cat_clean
    else:
        base_dir = output_root.resolve() / "UnityExport" / "Audio" / "SFX" / cat_clean
    base_dir.mkdir(parents=True, exist_ok=True)

    ext = profile["format"]
    # A loop project is rendered seamless by the engine, whatever profile it is exported with
    is_loop = project.loop_config.enabled or bool(profile.get("force_loop"))
    exported_files: list[dict[str, Any]] = []
    variation_count = max(1, min(24, int(variation_count)))
    rng = np.random.default_rng(variation_seed)
    var_cfg = INTENSITY_PRESETS.get(variation_intensity, INTENSITY_PRESETS["medium"])

    for idx in range(1, variation_count + 1):
        if idx == 1 and variation_count == 1:
            proj_to_render = project
            fname = f"sfx_{cat_slug}_{name_slug}.{ext}"
        elif idx == 1:
            # First variation is the exact hero take; 02..N are organic variations
            proj_to_render = project
            fname = f"sfx_{cat_slug}_{name_slug}_{idx:02d}.{ext}"
        else:
            sub_rng = np.random.default_rng(int(rng.integers(1, 2**31 - 1)))
            proj_to_render, _ = mutate_project_for_variation(project, sub_rng, **var_cfg)
            use_recorded_takes(proj_to_render, idx - 1, variation_seed)
            fname = f"sfx_{cat_slug}_{name_slug}_{idx:02d}.{ext}"

        raw_audio, sr, _ = render_project(proj_to_render, target="master")
        proc_audio, out_sr = _postprocess_for_profile(
            raw_audio,
            sr,
            profile,
            loop_crossfade_ms=proj_to_render.loop_config.crossfade_ms,
            already_looped=proj_to_render.loop_config.enabled,
        )
        out_path = base_dir / fname
        _write_encoded(proc_audio, out_sr, out_path, fmt=ext, bit_depth=bit_depth)
        metrics = analyze_audio(proc_audio, out_sr, loop_enabled=is_loop)
        exported_files.append(
            {
                "filename": fname,
                "path": str(out_path.resolve()),
                "channels": int(proc_audio.shape[0]),
                "sample_rate": out_sr,
                "format": ext,
                "bit_depth": bit_depth if ext == "wav" else None,
                "duration_ms": metrics["duration_ms"],
                "integrated_lufs": metrics["integrated_lufs"],
                "true_peak_dbtp": metrics["true_peak_dbtp"],
                "crest_factor_db": metrics["crest_factor_db"],
            }
        )

    manifest = {
        "generator": "AudioMaster",
        "project_name": project.name,
        "profile": profile_name,
        "category": cat_clean,
        "unity_import_hints": {
            "load_type": profile["unity_recommended_load_type"],
            # Already the right channel count. Unity's Force To Mono also normalizes, which would undo the levels
            "force_to_mono": False,
            "spatial_blend": profile["unity_spatial_blend"],
            "loop": is_loop,
        },
        "files": exported_files,
    }
    manifest_path = base_dir / f"sfx_{cat_slug}_{name_slug}_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    return {
        "profile": profile_name,
        "output_directory": str(base_dir.resolve()),
        "manifest_path": str(manifest_path.resolve()),
        "count": len(exported_files),
        "files": exported_files,
    }
