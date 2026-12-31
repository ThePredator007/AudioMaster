"""Non-destructive multi-layer rendering pipeline for AudioMaster."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from backend.engine.dsp import apply_fx_chain, fx_limiter, fx_normalize
from backend.engine.editing import (
    apply_automation,
    apply_fades,
    apply_pan_and_gain,
    apply_playback_rate,
    db_to_linear,
    load_audio_file,
    make_seamless_loop,
    sanitize_audio,
    to_channels,
    trim_audio,
)
from backend.engine.synth import synthesize_source
from backend.models.project import ExternalAISource, Layer, Project, SampleSource, SynthSource


@dataclass
class LayerRenderResult:
    layer_id: str
    audio: np.ndarray  # (2, N) float32
    offset_samples: int
    duration_ms: float
    waveform_peaks: list[float]


def compute_waveform_peaks(audio: np.ndarray, num_bins: int = 160) -> list[float]:
    if audio.size == 0 or audio.shape[1] == 0:
        return [0.0] * num_bins
    mono = np.max(np.abs(audio), axis=0)
    n = len(mono)
    if n <= num_bins:
        vals = np.interp(np.linspace(0, n - 1, num_bins), np.arange(n), mono)
        return [round(float(v), 4) for v in vals]
    edges = np.linspace(0, n, num_bins + 1, dtype=int)
    peaks = [float(np.max(mono[edges[i] : max(edges[i] + 1, edges[i + 1])])) for i in range(num_bins)]
    return [round(p, 4) for p in peaks]


def render_single_layer(layer: Layer, sr: int) -> LayerRenderResult:
    """Render one layer through source -> trim -> rate -> automation -> fades -> layer FX -> pan/gain."""
    src = layer.source
    if isinstance(src, SynthSource):
        audio = synthesize_source(src, sr)
    elif isinstance(src, (SampleSource, ExternalAISource)):
        audio, _ = load_audio_file(src.asset_path, target_sr=sr)
        audio = trim_audio(
            audio,
            sr,
            trim_start_ms=src.trim_start_ms,
            trim_end_ms=src.trim_end_ms,
            zero_crossing_snap=src.zero_crossing_snap,
        )
        if src.reverse:
            audio = np.ascontiguousarray(audio[:, ::-1])
        if abs(src.playback_rate - 1.0) > 1e-5:
            audio = apply_playback_rate(audio, src.playback_rate)
    else:
        raise ValueError(f"Unsupported layer source: {type(src)}")

    audio = apply_automation(audio, sr, layer.automation)
    audio = apply_fades(audio, sr, layer.envelope)
    audio = apply_fx_chain(audio, sr, layer.fx_chain)
    stereo = apply_pan_and_gain(audio, gain_db=layer.gain_db, pan=layer.pan, phase_invert=layer.phase_invert)
    stereo = sanitize_audio(stereo)

    offset_samples = int(round(max(0.0, layer.offset_ms) * sr / 1000.0))
    dur_ms = (stereo.shape[1] / sr) * 1000.0
    return LayerRenderResult(
        layer_id=layer.id,
        audio=stereo,
        offset_samples=offset_samples,
        duration_ms=dur_ms,
        waveform_peaks=compute_waveform_peaks(stereo, 120),
    )


def render_project(
    project: Project,
    target: str = "master",
    region_ms: tuple[float, float] | None = None,
) -> tuple[np.ndarray, int, dict[str, LayerRenderResult]]:
    """
    Render the entire project or a solo target layer.

    Returns: (audio (channels, N), sample_rate, per_layer_results)
    """
    sr = project.sample_rate
    layer_results: dict[str, LayerRenderResult] = {}

    if not project.layers:
        silence = np.zeros((project.channels, int(sr * 0.25)), dtype=np.float32)
        return silence, sr, layer_results

    if target != "master":
        selected = [l for l in project.layers if l.id == target]
        if not selected:
            raise KeyError(f"Target layer '{target}' not found")
        res = render_single_layer(selected[0], sr)
        layer_results[res.layer_id] = res
        mix = res.audio
    else:
        any_solo = any(l.solo for l in project.layers)
        active_layers = []
        for lyr in project.layers:
            res = render_single_layer(lyr, sr)
            layer_results[lyr.id] = res
            if any_solo:
                if lyr.solo and not lyr.mute:
                    active_layers.append(res)
            elif not lyr.mute:
                active_layers.append(res)

        if not active_layers:
            mix = np.zeros((2, int(sr * 0.25)), dtype=np.float32)
        else:
            total_len = max(r.offset_samples + r.audio.shape[1] for r in active_layers)
            mix = np.zeros((2, max(16, total_len)), dtype=np.float32)
            for r in active_layers:
                end = r.offset_samples + r.audio.shape[1]
                mix[:, r.offset_samples : end] += r.audio

        # Master bus gain & FX chain
        if abs(project.master_bus.gain_db) > 1e-4:
            mix = mix * db_to_linear(project.master_bus.gain_db)
        mix = apply_fx_chain(mix, sr, project.master_bus.fx_chain)
        # Fold down first: a mono file measures 3 dB lower than the same sound on two channels
        mix = to_channels(mix, project.channels)

        # Optional target LUFS / safety true-peak ceiling BEFORE loop wrap so dynamics never break seam continuity
        if project.master_bus.target_lufs is not None:
            mix = fx_normalize(
                mix,
                sr,
                {
                    "mode": "lufs",
                    "target_lufs": project.master_bus.target_lufs,
                    "ceiling_dbtp": project.master_bus.ceiling_dbtp,
                },
            )
        elif project.master_bus.ceiling_dbtp < 0.0:
            mix = fx_limiter(mix, sr, {"ceiling_dbtp": project.master_bus.ceiling_dbtp})

        # Optional seamless loop processing AFTER causal dynamics, followed only by constant-gain peak guard
        if project.loop_config.enabled:
            mix = make_seamless_loop(
                mix,
                sr,
                crossfade_ms=project.loop_config.crossfade_ms,
                target_duration_ms=project.loop_config.target_duration_ms,
            )
            if project.master_bus.ceiling_dbtp < 0.0:
                from backend.engine.dsp import compute_true_peak_dbtp
                tp = compute_true_peak_dbtp(mix)
                if tp > project.master_bus.ceiling_dbtp:
                    mix = mix * db_to_linear(project.master_bus.ceiling_dbtp - tp - 0.02)

    mix = to_channels(mix, project.channels)

    # Optional micro-region slice for zoomed AI listening/inspection
    if region_ms is not None:
        start_ms, end_ms = region_ms
        s_idx = max(0, int(round(start_ms * sr / 1000.0)))
        e_idx = min(mix.shape[1], int(round(end_ms * sr / 1000.0)))
        if e_idx > s_idx:
            mix = np.ascontiguousarray(mix[:, s_idx:e_idx])

    return sanitize_audio(mix), sr, layer_results
