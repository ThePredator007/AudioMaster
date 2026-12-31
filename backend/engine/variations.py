"""Game SFX organic variation generator (eliminates robotic repetition in gameplay)."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any, Literal

import numpy as np

from backend.engine.analyzer import analyze_audio
from backend.engine.editing import find_active_bounds_ms, load_audio_file, save_audio_file
from backend.engine.param_specs import reject_unknown_keys
from backend.engine.renderer import render_project
from backend.models.project import EffectNode, Project, SampleSource, SynthSource

# Synth params that set pitch, across all engines (granular grain range and drone root included)
PITCH_PARAM_KEYS = (
    "start_hz",
    "end_hz",
    "carrier_hz",
    "carrier_end_hz",
    "base_hz",
    "freq_hz",
    "min_freq_hz",
    "max_freq_hz",
    "root_hz",
)

INTENSITY_PRESETS = {
    "subtle": {
        "pitch_cents_range": 45.0,
        "layer_offset_jitter_ms": 4.0,
        "layer_gain_jitter_db": 1.2,
        "eq_tilt_db_range": 1.2,
        "filter_cutoff_pct_range": 0.08,
    },
    "medium": {
        "pitch_cents_range": 110.0,
        "layer_offset_jitter_ms": 9.0,
        "layer_gain_jitter_db": 2.4,
        "eq_tilt_db_range": 2.5,
        "filter_cutoff_pct_range": 0.16,
    },
    "wild": {
        "pitch_cents_range": 240.0,
        "layer_offset_jitter_ms": 18.0,
        "layer_gain_jitter_db": 4.0,
        "eq_tilt_db_range": 4.5,
        "filter_cutoff_pct_range": 0.30,
    },
}


def _swap_take(source: SampleSource, take: str) -> None:
    """Point a sample layer at another recording, moving its trim to the same place in the new file."""
    if source.trim_start_ms > 0.0 or source.trim_end_ms is not None:
        old, old_sr = load_audio_file(source.asset_path)
        new, new_sr = load_audio_file(take)
        old_start, old_end = find_active_bounds_ms(old, old_sr)
        new_start, new_end = find_active_bounds_ms(new, new_sr)
        start = max(0.0, new_start + source.trim_start_ms - old_start)
        end = None if source.trim_end_ms is None else new_end + source.trim_end_ms - old_end
        if end is not None and end < start + 10.0:
            start, end = new_start, new_end
        source.trim_start_ms = round(start, 2)
        source.trim_end_ms = None if end is None else round(end, 2)
    source.asset_path = take


def use_recorded_takes(project: Project, index: int, seed: int) -> list[str]:
    """Swap sample layers to their index-th alternate recording (1-based), repeating none until all are used."""
    used: list[str] = []
    for n, layer in enumerate(project.layers):
        if not isinstance(layer.source, SampleSource):
            continue
        takes = [t for t in layer.source.takes if Path(t).is_file()]
        if not takes:
            continue
        order = [takes[i] for i in np.random.default_rng([seed, n]).permutation(len(takes))]
        order.append(layer.source.asset_path)  # the original comes round again once every take has played
        take = order[(index - 1) % len(order)]
        if take != layer.source.asset_path:
            _swap_take(layer.source, take)
        used.append(Path(take).name)
    return used


def mutate_project_for_variation(
    project: Project,
    rng: np.random.Generator,
    pitch_cents_range: float = 90.0,
    layer_offset_jitter_ms: float = 7.0,
    layer_gain_jitter_db: float = 2.0,
    eq_tilt_db_range: float = 2.0,
    filter_cutoff_pct_range: float = 0.14,
    randomize_synth_seeds: bool = True,
) -> tuple[Project, dict[str, Any]]:
    """Create a deterministically varied clone of a project for natural alt-takes."""
    variant = copy.deepcopy(project)
    summary: dict[str, Any] = {"layers": []}

    global_pitch_cents = float(rng.uniform(-pitch_cents_range, pitch_cents_range))
    tilt_db = float(rng.uniform(-eq_tilt_db_range, eq_tilt_db_range))
    summary["global_pitch_cents"] = round(global_pitch_cents, 1)
    summary["eq_tilt_db"] = round(tilt_db, 2)

    for idx, layer in enumerate(variant.layers):
        l_gain_delta = float(rng.uniform(-layer_gain_jitter_db, layer_gain_jitter_db))
        layer.gain_db = float(np.clip(layer.gain_db + l_gain_delta, -60.0, 24.0))

        # Keep first transient anchor tight; jitter secondary layers
        if idx > 0 or layer.offset_ms > 2.0:
            off_delta = float(rng.uniform(-layer_offset_jitter_ms, layer_offset_jitter_ms))
            layer.offset_ms = max(0.0, round(layer.offset_ms + off_delta, 2))

        if isinstance(layer.source, SynthSource):
            if randomize_synth_seeds:
                layer.source.seed = int(rng.integers(1, 999999))
            pitch_mult = 2.0 ** ((global_pitch_cents + rng.uniform(-25.0, 25.0)) / 1200.0)
            for freq_key in PITCH_PARAM_KEYS:
                if freq_key in layer.source.params:
                    layer.source.params[freq_key] = round(float(layer.source.params[freq_key]) * pitch_mult, 2)
            cut_mult = 1.0 + float(rng.uniform(-filter_cutoff_pct_range, filter_cutoff_pct_range))
            for cut_key in ("cutoff_start_hz", "cutoff_end_hz"):
                if cut_key in layer.source.params:
                    layer.source.params[cut_key] = round(max(40.0, float(layer.source.params[cut_key]) * cut_mult), 1)
        else:
            # Sample/External layer: subtle playback rate shift for organic pitch variation
            rate_mult = 2.0 ** ((global_pitch_cents + rng.uniform(-20.0, 20.0)) / 1200.0)
            layer.source.playback_rate = float(np.clip(layer.source.playback_rate * rate_mult, 0.25, 4.0))

        summary["layers"].append(
            {
                "id": layer.id,
                "name": layer.name,
                "offset_ms": layer.offset_ms,
                "gain_db": round(layer.gain_db, 2),
            }
        )

    # Subtle master spectral tilt EQ for natural tonal diversity
    if abs(tilt_db) > 0.2:
        variant.master_bus.fx_chain.insert(
            0,
            EffectNode(
                type="parametric_eq",
                name="Variation Tilt",
                params={
                    "bands": [
                        {"type": "low_shelf", "freq_hz": 220.0, "gain_db": round(-tilt_db * 0.5, 2), "q": 0.7},
                        {"type": "high_shelf", "freq_hz": 2800.0, "gain_db": round(tilt_db * 0.65, 2), "q": 0.7},
                    ]
                },
            ),
        )

    return variant, summary


def generate_variations(
    project: Project,
    output_dir: Path,
    count: int = 5,
    intensity: Literal["subtle", "medium", "wild"] = "medium",
    base_seed: int = 2026,
    overrides: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Render N organic variations of the active SFX project to WAV files with telemetry."""
    count = max(1, min(24, int(count)))
    output_dir.mkdir(parents=True, exist_ok=True)
    cfg = dict(INTENSITY_PRESETS.get(intensity, INTENSITY_PRESETS["medium"]))
    if overrides:
        reject_unknown_keys(overrides, cfg, "variation override")
        for k, v in overrides.items():
            if v is not None and k in cfg:
                cfg[k] = float(v)

    rng = np.random.default_rng(base_seed)
    safe_base = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in project.name.lower()).strip("_") or "sfx"

    results: list[dict[str, Any]] = []
    for i in range(1, count + 1):
        var_seed = int(rng.integers(1, 2**31 - 1))
        var_rng = np.random.default_rng(var_seed)
        var_proj, mutation_info = mutate_project_for_variation(project, var_rng, **cfg)
        mutation_info["takes"] = use_recorded_takes(var_proj, i, base_seed)
        audio, sr, _ = render_project(var_proj, target="master")
        metrics = analyze_audio(audio, sr, loop_enabled=var_proj.loop_config.enabled)

        fname = f"{safe_base}_var_{i:02d}.wav"
        fpath = output_dir / fname
        save_audio_file(fpath, audio, sr, subtype="PCM_16")

        results.append(
            {
                "index": i,
                "seed": var_seed,
                "filename": fname,
                "path": str(fpath.resolve()),
                "duration_ms": metrics["duration_ms"],
                "integrated_lufs": metrics["integrated_lufs"],
                "true_peak_dbtp": metrics["true_peak_dbtp"],
                "crest_factor_db": metrics["crest_factor_db"],
                "mutations": mutation_info,
            }
        )
    return results
