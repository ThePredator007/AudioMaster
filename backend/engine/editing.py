"""Precision sample-accurate audio I/O, trimming, zero-crossing snap, fades, automation, and seamless looping."""

from __future__ import annotations

from fractions import Fraction
import math
from pathlib import Path
import subprocess
import tempfile
from typing import Callable

import numpy as np
from scipy import signal
import soundfile as sf

from backend.models.project import AutomationPoint, CurveType, LayerAutomation, LayerEnvelope


def db_to_linear(db: float) -> float:
    return float(10.0 ** (db / 20.0))


def linear_to_db(val: float, floor_db: float = -120.0) -> float:
    if val <= 1e-12:
        return floor_db
    return max(floor_db, float(20.0 * math.log10(val)))


def ensure_2d(audio: np.ndarray) -> np.ndarray:
    arr = np.asarray(audio, dtype=np.float32)
    if arr.ndim == 1:
        arr = arr[np.newaxis, :]
    elif arr.ndim == 2 and arr.shape[0] > arr.shape[1] and arr.shape[1] <= 8:
        # Convert (samples, channels) to (channels, samples) if needed
        arr = arr.T
    return np.ascontiguousarray(arr, dtype=np.float32)


def to_channels(audio: np.ndarray, target_channels: int) -> np.ndarray:
    arr = ensure_2d(audio)
    ch, n = arr.shape
    if ch == target_channels:
        return arr
    if target_channels == 1:
        return np.mean(arr, axis=0, keepdims=True).astype(np.float32)
    if target_channels == 2:
        if ch == 1:
            return np.repeat(arr, 2, axis=0).astype(np.float32)
        return arr[:2, :].astype(np.float32)
    raise ValueError(f"Unsupported target channel count: {target_channels}")


def sanitize_audio(audio: np.ndarray) -> np.ndarray:
    arr = ensure_2d(audio)
    return np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0).astype(np.float32)


def resample_audio(audio: np.ndarray, orig_sr: int, target_sr: int) -> np.ndarray:
    arr = ensure_2d(audio)
    if orig_sr == target_sr or arr.shape[1] == 0:
        return arr
    g = math.gcd(orig_sr, target_sr)
    up = target_sr // g
    down = orig_sr // g
    out = signal.resample_poly(arr, up, down, axis=1)
    return np.ascontiguousarray(out, dtype=np.float32)


def load_audio_file(path: str | Path, target_sr: int | None = None) -> tuple[np.ndarray, int]:
    """Load WAV/FLAC/OGG/MP3/M4A via soundfile with FFmpeg fallback for exotic formats."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Audio file not found: {p}")
    try:
        data, sr = sf.read(str(p), always_2d=True, dtype="float32")
        audio = np.ascontiguousarray(data.T, dtype=np.float32)
    except Exception:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp_path = Path(tmp.name)
        try:
            cmd = [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(p),
                "-c:a",
                "pcm_f32le",
                str(tmp_path),
            ]
            subprocess.run(cmd, check=True, capture_output=True)
            data, sr = sf.read(str(tmp_path), always_2d=True, dtype="float32")
            audio = np.ascontiguousarray(data.T, dtype=np.float32)
        finally:
            tmp_path.unlink(missing_ok=True)

    if target_sr is not None and sr != target_sr:
        audio = resample_audio(audio, sr, target_sr)
        sr = target_sr
    return sanitize_audio(audio), sr


def save_audio_file(
    path: str | Path,
    audio: np.ndarray,
    sr: int,
    subtype: str = "PCM_16",
) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    arr = sanitize_audio(audio)
    sf.write(str(p), arr.T, sr, subtype=subtype)
    return p


def find_nearest_zero_crossing(
    mono: np.ndarray,
    index: int,
    search_radius: int = 256,
) -> int:
    """Snap a sample index to the closest zero-crossing to avoid click/pop artifacts."""
    n = len(mono)
    if n == 0:
        return 0
    idx = int(np.clip(index, 0, n - 1))
    lo = max(0, idx - search_radius)
    hi = min(n - 1, idx + search_radius)
    seg = mono[lo : hi + 1]
    if len(seg) < 2:
        return idx

    # Detect sign changes or exact zeros
    signs = np.signbit(seg)
    crossings = np.flatnonzero(signs[:-1] != signs[1:])
    if len(crossings) == 0:
        # Fallback to minimum magnitude sample in window
        best_rel = int(np.argmin(np.abs(seg)))
        return lo + best_rel

    # Pick whichever side of each crossing is closer to zero amplitude
    candidates = []
    for c in crossings:
        if abs(seg[c]) <= abs(seg[c + 1]):
            candidates.append(lo + int(c))
        else:
            candidates.append(lo + int(c) + 1)

    return min(candidates, key=lambda c: abs(c - idx))


def trim_audio(
    audio: np.ndarray,
    sr: int,
    trim_start_ms: float = 0.0,
    trim_end_ms: float | None = None,
    zero_crossing_snap: bool = True,
) -> np.ndarray:
    arr = ensure_2d(audio)
    n = arr.shape[1]
    if n == 0:
        return arr

    start_idx = int(round(max(0.0, trim_start_ms) * sr / 1000.0))
    end_idx = n if trim_end_ms is None else int(round(trim_end_ms * sr / 1000.0))
    start_idx = max(0, min(start_idx, n - 1))
    end_idx = max(start_idx + 1, min(end_idx, n))

    if zero_crossing_snap:
        mono = np.mean(arr, axis=0)
        radius = max(16, int(0.006 * sr))  # ±6 ms search radius
        if start_idx > 0:
            start_idx = find_nearest_zero_crossing(mono, start_idx, radius)
        if end_idx < n:
            end_idx = find_nearest_zero_crossing(mono, end_idx, radius)
            if end_idx <= start_idx:
                end_idx = min(n, start_idx + 1)

    return np.ascontiguousarray(arr[:, start_idx:end_idx], dtype=np.float32)


def _curve_shape(t: np.ndarray, curve: CurveType) -> np.ndarray:
    t = np.clip(t, 0.0, 1.0)
    if curve == "exp":
        return t * t
    if curve == "log":
        return np.sqrt(t)
    if curve == "scurve":
        return 0.5 - 0.5 * np.cos(np.pi * t)
    return t


def apply_fades(audio: np.ndarray, sr: int, envelope: LayerEnvelope) -> np.ndarray:
    arr = ensure_2d(audio).copy()
    n = arr.shape[1]
    if n == 0:
        return arr

    fade_in = int(round(envelope.fade_in_ms * sr / 1000.0))
    fade_out = int(round(envelope.fade_out_ms * sr / 1000.0))
    fade_in = min(fade_in, n)
    fade_out = min(fade_out, n)

    if fade_in > 1:
        t = np.linspace(0.0, 1.0, fade_in, dtype=np.float32)
        arr[:, :fade_in] *= _curve_shape(t, envelope.fade_in_curve)[np.newaxis, :]
    if fade_out > 1:
        t = np.linspace(1.0, 0.0, fade_out, dtype=np.float32)
        arr[:, n - fade_out :] *= _curve_shape(t, envelope.fade_out_curve)[np.newaxis, :]
    return arr


def _evaluate_automation(
    points: list[AutomationPoint],
    num_samples: int,
    sr: int,
    default_val: float,
) -> np.ndarray:
    if not points or num_samples == 0:
        return np.full(num_samples, default_val, dtype=np.float32)

    pts = sorted(points, key=lambda p: p.time_ms)
    times_ms = np.arange(num_samples, dtype=np.float64) * (1000.0 / sr)
    out = np.full(num_samples, pts[0].value, dtype=np.float64)

    for i in range(len(pts) - 1):
        t0, v0 = pts[i].time_ms, pts[i].value
        t1, v1 = pts[i + 1].time_ms, pts[i + 1].value
        mask = (times_ms >= t0) & (times_ms <= t1)
        if t1 <= t0:
            out[mask] = v1
        else:
            u = (times_ms[mask] - t0) / (t1 - t0)
            shaped = _curve_shape(u, pts[i].curve)
            out[mask] = v0 + (v1 - v0) * shaped

    out[times_ms > pts[-1].time_ms] = pts[-1].value
    return out.astype(np.float32)


def apply_playback_rate(audio: np.ndarray, rate: float) -> np.ndarray:
    arr = ensure_2d(audio)
    if abs(rate - 1.0) < 1e-5 or arr.shape[1] < 2:
        return arr
    n_in = arr.shape[1]
    n_out = max(1, int(round(n_in / rate)))
    # Band-limited resampling: speeding up must filter content that would fold back as aliasing
    ratio = Fraction(1.0 / rate).limit_denominator(1000)
    out = signal.resample_poly(arr, ratio.numerator, ratio.denominator, axis=1)[:, :n_out]
    if out.shape[1] < n_out:
        out = np.pad(out, ((0, 0), (0, n_out - out.shape[1])))
    return np.ascontiguousarray(out, dtype=np.float32)


def apply_automation(audio: np.ndarray, sr: int, automation: LayerAutomation) -> np.ndarray:
    arr = ensure_2d(audio)
    n = arr.shape[1]
    if n < 2:
        return arr

    # 1. Pitch automation (variable-rate resampling)
    if automation.pitch_semitones:
        semi_curve = _evaluate_automation(automation.pitch_semitones, n, sr, 0.0)
        rates = np.power(2.0, semi_curve.astype(np.float64) / 12.0)
        # Read at 4x: pitching up then stays below Nyquist and the final downsampling filters the excess
        os_factor = 4
        up = signal.resample_poly(arr, os_factor, 1, axis=1)
        fine_rates = np.repeat(rates, os_factor)
        phase = np.cumsum(fine_rates)
        phase -= phase[0]
        read_pos = phase[phase <= (n - 1) * os_factor]
        if len(read_pos) >= 2 * os_factor:
            x_old = np.arange(up.shape[1], dtype=np.float64)
            moved = np.vstack([np.interp(read_pos, x_old, up[c]) for c in range(up.shape[0])])
            arr = signal.resample_poly(moved, 1, os_factor, axis=1).astype(np.float32)
            n = arr.shape[1]

    # 2. Time-varying filter cutoff automation (block-based smooth biquad sweep)
    if automation.filter_cutoff_hz:
        cutoff_curve = _evaluate_automation(automation.filter_cutoff_hz, n, sr, 20000.0)
        block = 128
        out = np.zeros_like(arr)
        nyq = sr * 0.48
        q = float(np.clip(automation.filter_q, 0.2, 18.0))
        ftype = automation.filter_type
        zi = [None] * arr.shape[0]
        for start in range(0, n, block):
            end = min(n, start + block)
            fc = float(np.clip(np.mean(cutoff_curve[start:end]), 25.0, nyq))
            w0 = 2.0 * math.pi * fc / sr
            alpha = math.sin(w0) / (2.0 * q)
            cosw = math.cos(w0)
            if ftype == "lowpass":
                b0 = (1.0 - cosw) / 2.0
                b1 = 1.0 - cosw
                b2 = (1.0 - cosw) / 2.0
            elif ftype == "highpass":
                b0 = (1.0 + cosw) / 2.0
                b1 = -(1.0 + cosw)
                b2 = (1.0 + cosw) / 2.0
            else:  # bandpass
                b0 = alpha
                b1 = 0.0
                b2 = -alpha
            a0 = 1.0 + alpha
            a1 = -2.0 * cosw
            a2 = 1.0 - alpha
            sos = np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)
            for c in range(arr.shape[0]):
                if zi[c] is None:
                    zi[c] = np.zeros((1, 2), dtype=np.float64)
                y, zi[c] = signal.sosfilt(sos, arr[c, start:end].astype(np.float64), zi=zi[c])
                out[c, start:end] = y.astype(np.float32)
        arr = out

    # 3. Volume automation (dB curve)
    if automation.volume_db:
        vol_db = _evaluate_automation(automation.volume_db, n, sr, 0.0)
        gain = np.power(10.0, vol_db / 20.0).astype(np.float32)
        arr = arr * gain[np.newaxis, :]

    return sanitize_audio(arr)


def apply_pan_and_gain(
    audio: np.ndarray,
    gain_db: float,
    pan: float,
    phase_invert: bool = False,
) -> np.ndarray:
    """Apply gain, phase invert, and constant-power stereo panning."""
    arr = to_channels(audio, 2).copy()
    g = db_to_linear(gain_db)
    if phase_invert:
        g = -g
    arr *= g

    # Constant-power pan law (-1 = full left, 0 = center, +1 = full right)
    angle = (np.clip(pan, -1.0, 1.0) + 1.0) * (math.pi / 4.0)
    left_gain = math.cos(angle) * math.sqrt(2.0)
    right_gain = math.sin(angle) * math.sqrt(2.0)
    arr[0] *= left_gain
    arr[1] *= right_gain
    return arr


def make_seamless_loop(
    audio: np.ndarray,
    sr: int,
    crossfade_ms: float = 150.0,
    target_duration_ms: float | None = None,
) -> np.ndarray:
    """Create a seamless loop using equal-power wrap-around crossfade."""
    arr = ensure_2d(audio)
    n = arr.shape[1]
    if n < 64:
        return arr

    if target_duration_ms is not None:
        target_samples = int(round(target_duration_ms * sr / 1000.0))
        xfade = int(round(crossfade_ms * sr / 1000.0))
        if target_samples + xfade < n:
            arr = arr[:, : target_samples + xfade]
            n = arr.shape[1]

    xfade = int(round(crossfade_ms * sr / 1000.0))
    xfade = max(16, min(xfade, n // 3))
    loop_len = n - xfade
    if loop_len <= xfade:
        return arr

    body = arr[:, :loop_len].copy()
    tail = arr[:, loop_len:]

    # Equal-power fade curves: fade-in on start of body, fade-out on wrapped tail
    theta = np.linspace(0.0, math.pi / 2.0, xfade, dtype=np.float32)
    fade_in = np.sin(theta)[np.newaxis, :]
    fade_out = np.cos(theta)[np.newaxis, :]

    body[:, :xfade] = body[:, :xfade] * fade_in + tail * fade_out
    return sanitize_audio(body)


def process_circular(
    audio: np.ndarray,
    sr: int,
    fn: Callable[[np.ndarray], np.ndarray],
    context_ms: float = 1000.0,
) -> np.ndarray:
    """Run a filter/dynamics step on a loop as if it were already repeating, keeping its seam intact."""
    arr = ensure_2d(audio)
    n = arr.shape[1]
    if n == 0:
        return arr
    pad = int(context_ms * sr / 1000.0)
    out = fn(np.pad(arr, ((0, 0), (pad, pad)), mode="wrap"))
    return np.ascontiguousarray(out[:, pad : pad + n], dtype=np.float32)


def detect_onsets_ms(
    audio: np.ndarray,
    sr: int,
    threshold_db: float = -28.0,
    min_gap_ms: float = 80.0,
) -> list[dict[str, float]]:
    """Detect hit/transient onset timestamps inside a sample (for auto-slicing multi-hit recordings)."""
    arr = ensure_2d(audio)
    n = arr.shape[1]
    if n < 64:
        return []
    mono = np.max(np.abs(arr), axis=0).astype(np.float64)
    hop = max(16, int(0.004 * sr))  # 4ms frames
    n_frames = n // hop
    if n_frames < 3:
        return []

    frames = mono[: n_frames * hop].reshape(n_frames, hop)
    rms = np.sqrt(np.mean(frames**2, axis=1))
    peak = np.max(frames, axis=1)
    env_db = 20.0 * np.log10(np.maximum(peak, 1e-8))
    flux = np.maximum(0.0, np.diff(rms, prepend=0.0))

    min_frames = max(1, int(round(min_gap_ms / (hop * 1000.0 / sr))))
    thresh_lin = db_to_linear(threshold_db)
    candidates = np.flatnonzero((peak > thresh_lin) & (flux > np.percentile(flux, 70) * 1.5))

    onsets: list[dict[str, float]] = []
    last_f = -min_frames - 1
    for f_idx in candidates:
        if f_idx - last_f < min_frames:
            continue
        # Walk back slightly to exact start of rise
        start_f = max(0, int(f_idx) - 1)
        t_ms = round((start_f * hop / sr) * 1000.0, 2)
        onsets.append({"time_ms": t_ms, "peak_dbfs": round(float(env_db[f_idx]), 2)})
        last_f = int(f_idx)

    # Always include first active sound if nothing triggered flux threshold
    if not onsets:
        active = np.flatnonzero(peak > thresh_lin)
        if len(active) > 0:
            f0 = int(active[0])
            onsets.append({"time_ms": round((f0 * hop / sr) * 1000.0, 2), "peak_dbfs": round(float(env_db[f0]), 2)})

    # Compute suggested end_ms for each slice
    total_ms = (n / sr) * 1000.0
    for i, item in enumerate(onsets):
        nxt = onsets[i + 1]["time_ms"] - 8.0 if i + 1 < len(onsets) else total_ms
        item["suggested_end_ms"] = round(max(item["time_ms"] + 20.0, nxt), 2)
    return onsets


def find_hit_ms(audio: np.ndarray, sr: int, hit: str | int = "loudest") -> float:
    """When a hit starts: the loudest one, the first one, or the Nth (1-based) detected onset."""
    if hit != "loudest":
        onsets = detect_onsets_ms(audio, sr, threshold_db=-40.0, min_gap_ms=60.0)
        idx = 1 if hit == "first" else int(hit)
        if not 1 <= idx <= len(onsets):
            times = ", ".join(f"{o['time_ms']:.0f}" for o in onsets) or "none"
            raise ValueError(f"No hit number {idx}. This layer has {len(onsets)} detected hit(s), at ms: {times}")
        return float(onsets[idx - 1]["time_ms"])
    level = np.max(np.abs(ensure_2d(audio)), axis=0)
    if level.size == 0 or float(np.max(level)) < 1e-6:
        raise ValueError("This layer is silent, so there is no hit to align")
    peak = int(np.argmax(level))
    # The ear hears the attack, not the crest: go back to where this hit rises
    lead = max(0, peak - int(0.012 * sr))
    return round((lead + int(np.argmax(level[lead : peak + 1] >= 0.25 * level[peak]))) * 1000.0 / sr, 2)


def find_active_bounds_ms(
    audio: np.ndarray,
    sr: int,
    threshold_db: float = -52.0,
    head_pad_ms: float = 1.5,
    tail_pad_ms: float = 30.0,
) -> tuple[float, float]:
    """Find tight active start/end timestamps (ms) to eliminate dead silence."""
    arr = ensure_2d(audio)
    n = arr.shape[1]
    total_ms = (n / sr) * 1000.0
    if n < 32:
        return 0.0, total_ms
    thresh = db_to_linear(threshold_db)
    active = np.flatnonzero(np.max(np.abs(arr), axis=0) > thresh)
    if len(active) == 0:
        return 0.0, total_ms
    start_ms = max(0.0, (int(active[0]) / sr) * 1000.0 - head_pad_ms)
    end_ms = min(total_ms, (int(active[-1]) / sr) * 1000.0 + tail_pad_ms)
    return round(start_ms, 2), round(end_ms, 2)
