"""Surgical studio-grade DSP effects rack using SciPy, NumPy, and Spotify Pedalboard."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pedalboard as pb
import pyloudnorm as pyln
from scipy import ndimage, signal

from backend.engine.editing import db_to_linear, ensure_2d, load_audio_file, sanitize_audio
from backend.models.project import EffectNode


def _biquad_sos(
    filter_type: str,
    freq_hz: float,
    sr: int,
    gain_db: float = 0.0,
    q: float = 1.0,
) -> np.ndarray:
    """Audio EQ Cookbook biquad design returning a single SOS section."""
    nyq = sr * 0.49
    fc = float(np.clip(freq_hz, 15.0, nyq))
    q = float(np.clip(q, 0.1, 30.0))
    w0 = 2.0 * math.pi * fc / sr
    cosw = math.cos(w0)
    sinw = math.sin(w0)
    alpha = sinw / (2.0 * q)
    A = 10.0 ** (gain_db / 40.0)

    ft = filter_type.lower()
    if ft in ("bell", "peak", "peaking"):
        b0 = 1.0 + alpha * A
        b1 = -2.0 * cosw
        b2 = 1.0 - alpha * A
        a0 = 1.0 + alpha / A
        a1 = -2.0 * cosw
        a2 = 1.0 - alpha / A
    elif ft in ("notch", "bandstop"):
        b0 = 1.0
        b1 = -2.0 * cosw
        b2 = 1.0
        a0 = 1.0 + alpha
        a1 = -2.0 * cosw
        a2 = 1.0 - alpha
    elif ft in ("high_pass", "highpass", "hp"):
        b0 = (1.0 + cosw) / 2.0
        b1 = -(1.0 + cosw)
        b2 = (1.0 + cosw) / 2.0
        a0 = 1.0 + alpha
        a1 = -2.0 * cosw
        a2 = 1.0 - alpha
    elif ft in ("low_pass", "lowpass", "lp"):
        b0 = (1.0 - cosw) / 2.0
        b1 = 1.0 - cosw
        b2 = (1.0 - cosw) / 2.0
        a0 = 1.0 + alpha
        a1 = -2.0 * cosw
        a2 = 1.0 - alpha
    elif ft in ("low_shelf", "lowshelf"):
        sq = 2.0 * math.sqrt(A) * alpha
        b0 = A * ((A + 1.0) - (A - 1.0) * cosw + sq)
        b1 = 2.0 * A * ((A - 1.0) - (A + 1.0) * cosw)
        b2 = A * ((A + 1.0) - (A - 1.0) * cosw - sq)
        a0 = (A + 1.0) + (A - 1.0) * cosw + sq
        a1 = -2.0 * ((A - 1.0) + (A + 1.0) * cosw)
        a2 = (A + 1.0) + (A - 1.0) * cosw - sq
    elif ft in ("high_shelf", "highshelf"):
        sq = 2.0 * math.sqrt(A) * alpha
        b0 = A * ((A + 1.0) + (A - 1.0) * cosw + sq)
        b1 = -2.0 * A * ((A - 1.0) + (A + 1.0) * cosw)
        b2 = A * ((A + 1.0) + (A - 1.0) * cosw - sq)
        a0 = (A + 1.0) - (A - 1.0) * cosw + sq
        a1 = 2.0 * ((A - 1.0) - (A + 1.0) * cosw)
        a2 = (A + 1.0) - (A - 1.0) * cosw - sq
    else:
        return np.array([[1.0, 0.0, 0.0, 1.0, 0.0, 0.0]], dtype=np.float64)

    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def fx_parametric_eq(audio: np.ndarray, sr: int, params: dict[str, Any]) -> np.ndarray:
    """Multi-band or single-band surgical parametric EQ."""
    arr = ensure_2d(audio).astype(np.float64)
    bands = params.get("bands")
    if not bands:
        bands = [
            {
                "type": params.get("filter_type", params.get("type", "bell")),
                "freq_hz": params.get("freq_hz", 1000.0),
                "gain_db": params.get("gain_db", 0.0),
                "q": params.get("q", 1.4),
            }
        ]

    sos_list = []
    for b in bands:
        btype = str(b.get("type", "bell"))
        freq = float(b.get("freq_hz", 1000.0))
        gain = float(b.get("gain_db", 0.0))
        q = float(b.get("q", 1.4))
        if btype in ("bell", "peak", "peaking", "low_shelf", "high_shelf") and abs(gain) < 1e-4:
            continue
        sos_list.append(_biquad_sos(btype, freq, sr, gain, q))

    if not sos_list:
        return arr.astype(np.float32)

    sos = np.vstack(sos_list)
    out = signal.sosfilt(sos, arr, axis=1)
    return sanitize_audio(out)


def _envelope_follower(x: np.ndarray, sr: int, attack_ms: float, release_ms: float) -> np.ndarray:
    """Vectorized fast/slow smoothing envelope using single-pole IIR approximation."""
    # Asymmetric-friendly dual-pass smoothing via scipy.signal.lfilter for speed & accuracy
    tau_s = max(0.0005, (attack_ms + release_ms) * 0.5 / 1000.0)
    alpha = math.exp(-1.0 / (tau_s * sr))
    b = [1.0 - alpha]
    a = [1.0, -alpha]
    return signal.lfilter(b, a, np.abs(x).astype(np.float64))


def fx_transient_shaper(audio: np.ndarray, sr: int, params: dict[str, Any]) -> np.ndarray:
    """SPL-style differential-envelope transient shaper for sculpting punch (attack) and tail (sustain)."""
    arr = ensure_2d(audio)
    attack_db = float(np.clip(params.get("attack_db", 0.0), -18.0, 18.0))
    sustain_db = float(np.clip(params.get("sustain_db", 0.0), -18.0, 18.0))
    if abs(attack_db) < 1e-3 and abs(sustain_db) < 1e-3:
        return arr

    # Rectified peak across channels, lightly smoothed to track instantaneous amplitude
    peak_env = np.max(np.abs(arr), axis=0).astype(np.float64)
    # Fast envelope (~1.5 ms) captures immediate onset; slow envelope (~35 ms) lags behind attacks
    fast = _envelope_follower(peak_env, sr, attack_ms=0.5, release_ms=2.5)
    slow = _envelope_follower(peak_env, sr, attack_ms=20.0, release_ms=50.0)
    tail = _envelope_follower(peak_env, sr, attack_ms=40.0, release_ms=220.0)

    eps = 1e-5
    # Normalized differential attack detector in [0, 1]
    attack_diff = np.maximum(0.0, fast - slow) / (fast + eps)
    trans_mask = np.clip(attack_diff * 2.2, 0.0, 1.0)
    # Sustain detector: high during steady/decaying tail where slow/tail carries energy after attack
    sustain_diff = np.maximum(0.0, tail - fast * 0.75) / (tail + eps)
    sust_mask = np.clip((1.0 - trans_mask) * (0.45 + 0.55 * sustain_diff), 0.0, 1.0)

    gain_db = trans_mask * attack_db + sust_mask * sustain_db
    # Short 0.5ms smoothing to keep attack razor-sharp without zipper noise
    alpha = math.exp(-1.0 / (0.0005 * sr))
    gain_db = signal.lfilter([1.0 - alpha], [1.0, -alpha], gain_db)
    gain_lin = np.power(10.0, gain_db / 20.0).astype(np.float32)
    return sanitize_audio(arr * gain_lin[np.newaxis, :])


def fx_compressor(audio: np.ndarray, sr: int, params: dict[str, Any]) -> np.ndarray:
    arr = ensure_2d(audio)
    comp = pb.Compressor(
        threshold_db=float(params.get("threshold_db", -18.0)),
        ratio=float(max(1.0, params.get("ratio", 4.0))),
        attack_ms=float(max(0.1, params.get("attack_ms", 5.0))),
        release_ms=float(max(5.0, params.get("release_ms", 80.0))),
    )
    out = comp(arr, sr)
    makeup = float(params.get("makeup_db", 0.0))
    if abs(makeup) > 1e-4:
        out = out * db_to_linear(makeup)
    return sanitize_audio(out)


def compute_true_peak_dbtp(audio: np.ndarray) -> float:
    """4x oversampled true peak measurement (ITU-R BS.1770 style)."""
    arr = ensure_2d(audio)
    if arr.shape[1] == 0:
        return -120.0
    if arr.shape[1] >= 16:
        up = signal.resample_poly(arr.astype(np.float64), 4, 1, axis=1)
        peak = float(np.max(np.abs(up)))
    else:
        peak = float(np.max(np.abs(arr)))
    return -120.0 if peak <= 1e-12 else float(20.0 * math.log10(peak))


def _oversampled_peak_envelope(arr: np.ndarray) -> np.ndarray:
    """Per-sample inter-sample (4x) peak magnitude, linked across channels."""
    env = np.max(np.abs(arr), axis=0).astype(np.float64)
    if arr.shape[1] >= 16:
        up = np.max(np.abs(signal.resample_poly(arr.astype(np.float64), 4, 1, axis=1)), axis=0)
        # Each sample owns the 4x points at -2..+2 around it, so no inter-sample peak is missed
        near = ndimage.maximum_filter1d(up, size=5, mode="nearest")
        env = np.maximum(env, near[::4][: arr.shape[1]])
    return env


def fx_limiter(audio: np.ndarray, sr: int, params: dict[str, Any]) -> np.ndarray:
    """Transparent look-ahead true-peak limiter.

    Only ever turns the signal down, and only around peaks above the ceiling: audio that is
    already below the ceiling passes through untouched (no makeup gain).
    """
    arr = ensure_2d(audio)
    ceiling = float(np.clip(params.get("ceiling_dbtp", params.get("threshold_db", -1.0)), -24.0, 0.0))
    release_ms = float(max(5.0, params.get("release_ms", 60.0)))
    if arr.shape[1] == 0:
        return arr

    env = _oversampled_peak_envelope(arr)
    reduction = np.minimum(0.0, ceiling - 20.0 * np.log10(np.maximum(env, 1e-12)))
    if not np.any(reduction < 0.0):
        return arr

    # Hold the needed reduction across a short look-ahead window, then recover linearly in dB
    # (12 dB per release_ms). min over k<=n of (r[k] + slope*(n-k)) is a running minimum.
    half = max(1, int(0.001 * sr))
    window = 2 * half + 1
    held = ndimage.minimum_filter1d(reduction, size=window, mode="nearest")
    ramp = np.arange(held.size) * (12.0 / (release_ms * sr / 1000.0))
    gain_db = np.minimum(0.0, np.minimum.accumulate(held - ramp) + ramp)
    # Averaging over the same window smooths the attack and never exceeds the needed reduction
    gain_db = ndimage.uniform_filter1d(gain_db, size=window, mode="nearest")
    out = arr * np.power(10.0, gain_db / 20.0)[np.newaxis, :]

    # Gain modulation can leave a few hundredths of a dB of inter-sample overshoot
    tp = compute_true_peak_dbtp(out)
    if tp > ceiling:
        out = out * db_to_linear(ceiling - tp - 0.005)
    return sanitize_audio(out)


def fx_gate(audio: np.ndarray, sr: int, params: dict[str, Any]) -> np.ndarray:
    arr = ensure_2d(audio)
    gate = pb.NoiseGate(
        threshold_db=float(params.get("threshold_db", -45.0)),
        ratio=float(max(1.0, params.get("ratio", 10.0))),
        attack_ms=float(max(0.1, params.get("attack_ms", 2.0))),
        release_ms=float(max(5.0, params.get("release_ms", 60.0))),
    )
    return sanitize_audio(gate(arr, sr))


def fx_distortion(audio: np.ndarray, sr: int, params: dict[str, Any]) -> np.ndarray:
    arr = ensure_2d(audio)
    mode = str(params.get("mode", "soft_clip")).lower()
    drive_db = float(np.clip(params.get("drive_db", 12.0), 0.0, 48.0))
    mix = float(np.clip(params.get("mix", 1.0), 0.0, 1.0))
    drive = db_to_linear(drive_db)

    if mode == "bitcrush":
        bits = float(np.clip(params.get("bit_depth", 8.0), 2.0, 16.0))
        downsample = int(np.clip(params.get("downsample", 4), 1, 64))
        steps = 2.0 ** (bits - 1.0)
        q = np.round(np.clip(arr, -1.0, 1.0) * steps) / steps
        if downsample > 1:
            idx = (np.arange(q.shape[1]) // downsample) * downsample
            q = q[:, idx]
        wet = q
    else:
        # Waveshaping creates harmonics above Nyquist; shape at 4x so they are filtered, not aliased
        x = signal.resample_poly(arr.astype(np.float64), 4, 1, axis=1) * drive
        if mode == "hard_clip":
            shaped = np.clip(x, -1.0, 1.0)
        elif mode == "tube":
            # Asymmetric warm saturation
            shaped = np.where(x >= 0.0, np.tanh(x * 1.15), np.tanh(x * 0.85) * 1.05)
        elif mode == "wavefold":
            shaped = np.sin(x * (math.pi / 2.0))
        else:  # soft_clip
            shaped = np.tanh(x)
        wet = signal.resample_poly(shaped, 1, 4, axis=1)[:, : arr.shape[1]]

    # Auto-compensate level roughly so distortion doesn't blow out gain staging
    wet = wet * min(1.0, 1.0 / max(1.0, math.sqrt(drive)))
    out = arr * (1.0 - mix) + wet * mix
    return sanitize_audio(out)


def fx_pitch_shift(audio: np.ndarray, sr: int, params: dict[str, Any]) -> np.ndarray:
    arr = ensure_2d(audio)
    semitones = float(np.clip(params.get("semitones", 0.0), -24.0, 24.0))
    if abs(semitones) < 1e-4:
        return arr
    ps = pb.PitchShift(semitones=semitones)
    return sanitize_audio(ps(arr, sr))


def fx_time_stretch(audio: np.ndarray, sr: int, params: dict[str, Any]) -> np.ndarray:
    """High-quality pitch-preserving time stretch via Pedalboard."""
    arr = ensure_2d(audio)
    rate = float(np.clip(params.get("rate", 1.0), 0.25, 4.0))
    if abs(rate - 1.0) < 1e-4:
        return arr
    out = pb.time_stretch(arr, sr, stretch_factor=rate)
    return sanitize_audio(out)


def fx_reverb(audio: np.ndarray, sr: int, params: dict[str, Any]) -> np.ndarray:
    arr = ensure_2d(audio)
    tail_s = float(np.clip(params.get("tail_pad_s", 0.8), 0.0, 4.0))
    pad = int(tail_s * sr)
    padded = np.pad(arr, ((0, 0), (0, pad))) if pad > 0 else arr
    rev = pb.Reverb(
        room_size=float(np.clip(params.get("room_size", 0.45), 0.0, 1.0)),
        damping=float(np.clip(params.get("damping", 0.5), 0.0, 1.0)),
        wet_level=float(np.clip(params.get("wet_level", 0.28), 0.0, 1.0)),
        dry_level=float(np.clip(params.get("dry_level", 0.85), 0.0, 1.0)),
        width=float(np.clip(params.get("width", 1.0), 0.0, 1.0)),
    )
    return sanitize_audio(rev(padded, sr))


def _generate_synthetic_ir(preset: str, sr: int) -> np.ndarray:
    rng = np.random.default_rng(1337)
    specs = {
        "small_room": (0.45, 7.5, 4500.0),
        "metal_hall": (1.4, 3.2, 7000.0),
        "cave": (2.2, 2.2, 2400.0),
        "outdoor_slap": (0.35, 9.0, 3200.0),
        "plate": (1.1, 4.0, 8500.0),
    }
    dur_s, decay, lp_hz = specs.get(preset, specs["small_room"])
    n = int(dur_s * sr)
    t = np.linspace(0.0, dur_s, n, dtype=np.float64)
    ir = np.zeros((2, n), dtype=np.float64)
    for c in range(2):
        noise = rng.standard_normal(n)
        env = np.exp(-decay * t)
        # Add early reflection spikes
        for er_ms, amp in [(11, 0.6), (23, 0.45), (37, 0.35), (53, 0.25)]:
            idx = int(er_ms * sr / 1000.0) + c * 17
            if idx < n:
                noise[idx] += amp * 4.0
        raw = noise * env
        sos = _biquad_sos("low_pass", lp_hz, sr, 0.0, 0.707)
        ir[c] = signal.sosfilt(sos, raw)
    ir /= max(1e-6, np.sqrt(np.sum(ir**2)) * 0.5)
    # Trim dead tail below -60 dB to prevent unnecessary silent tail bloat in game SFX
    env = np.max(np.abs(ir), axis=0)
    peak_ir = float(np.max(env))
    active = np.flatnonzero(env > peak_ir * 0.001)
    if len(active) > 0:
        ir = ir[:, : int(active[-1]) + 1]
    return ir.astype(np.float32)


def fx_convolution(audio: np.ndarray, sr: int, params: dict[str, Any]) -> np.ndarray:
    arr = ensure_2d(audio)
    ir_path = params.get("ir_path")
    preset = str(params.get("preset", "small_room"))
    mix = float(np.clip(params.get("mix", 0.35), 0.0, 1.0))
    pre_delay_ms = float(np.clip(params.get("pre_delay_ms", 0.0), 0.0, 200.0))

    if ir_path:
        ir, _ = load_audio_file(ir_path, target_sr=sr)
    else:
        ir = _generate_synthetic_ir(preset, sr)

    ch = max(arr.shape[0], ir.shape[0])
    if arr.shape[0] == 1 and ch == 2:
        arr = np.repeat(arr, 2, axis=0)
    if ir.shape[0] == 1 and ch == 2:
        ir = np.repeat(ir, 2, axis=0)

    wet_channels = [signal.fftconvolve(arr[c], ir[c], mode="full") for c in range(ch)]
    wet = np.vstack(wet_channels).astype(np.float32)

    pre = int(round(pre_delay_ms * sr / 1000.0))
    if pre > 0:
        wet = np.pad(wet, ((0, 0), (pre, 0)))

    total_len = max(arr.shape[1], wet.shape[1])
    dry_padded = np.pad(arr, ((0, 0), (0, total_len - arr.shape[1])))
    wet_padded = np.pad(wet, ((0, 0), (0, total_len - wet.shape[1])))
    out = dry_padded * (1.0 - mix) + wet_padded * mix
    return sanitize_audio(out)


def fx_delay(audio: np.ndarray, sr: int, params: dict[str, Any]) -> np.ndarray:
    arr = ensure_2d(audio)
    delay_ms = float(np.clip(params.get("delay_ms", 120.0), 5.0, 2000.0))
    feedback = float(np.clip(params.get("feedback", 0.3), 0.0, 0.92))
    mix = float(np.clip(params.get("mix", 0.3), 0.0, 1.0))
    pad = int(min(3.0, (delay_ms / 1000.0) * 4.0) * sr)
    padded = np.pad(arr, ((0, 0), (0, pad)))
    dly = pb.Delay(delay_seconds=delay_ms / 1000.0, feedback=feedback, mix=mix)
    return sanitize_audio(dly(padded, sr))


def fx_chorus(audio: np.ndarray, sr: int, params: dict[str, Any]) -> np.ndarray:
    arr = ensure_2d(audio)
    ch = pb.Chorus(
        rate_hz=float(params.get("rate_hz", 1.5)),
        depth=float(np.clip(params.get("depth", 0.25), 0.0, 1.0)),
        centre_delay_ms=float(params.get("centre_delay_ms", 7.0)),
        feedback=float(np.clip(params.get("feedback", 0.0), -0.95, 0.95)),
        mix=float(np.clip(params.get("mix", 0.4), 0.0, 1.0)),
    )
    return sanitize_audio(ch(arr, sr))


def fx_phaser(audio: np.ndarray, sr: int, params: dict[str, Any]) -> np.ndarray:
    arr = ensure_2d(audio)
    ph = pb.Phaser(
        rate_hz=float(params.get("rate_hz", 1.0)),
        depth=float(np.clip(params.get("depth", 0.5), 0.0, 1.0)),
        centre_frequency_hz=float(params.get("centre_frequency_hz", 1300.0)),
        feedback=float(np.clip(params.get("feedback", 0.2), -0.95, 0.95)),
        mix=float(np.clip(params.get("mix", 0.5), 0.0, 1.0)),
    )
    return sanitize_audio(ph(arr, sr))


def fx_ring_mod(audio: np.ndarray, sr: int, params: dict[str, Any]) -> np.ndarray:
    """Ring modulation for robotic, sci-fi, and alien metallic textures."""
    arr = ensure_2d(audio)
    freq_hz = float(np.clip(params.get("freq_hz", 180.0), 5.0, 8000.0))
    mix = float(np.clip(params.get("mix", 0.6), 0.0, 1.0))
    t = np.arange(arr.shape[1], dtype=np.float32) / sr
    carrier = np.sin(2.0 * math.pi * freq_hz * t)[np.newaxis, :]
    wet = arr * carrier
    return sanitize_audio(arr * (1.0 - mix) + wet * mix)


def fx_spectral_denoise(audio: np.ndarray, sr: int, params: dict[str, Any]) -> np.ndarray:
    """STFT soft spectral gating to attenuate stationary background hiss/hum."""
    arr = ensure_2d(audio)
    if arr.shape[1] < 1024:
        return arr
    reduction_db = float(np.clip(params.get("reduction_db", 14.0), 0.0, 40.0))
    sensitivity = float(np.clip(params.get("sensitivity", 1.5), 0.5, 5.0))
    floor_gain = db_to_linear(-reduction_db)

    out_channels = []
    nperseg = 1024
    for c in range(arr.shape[0]):
        _, _, Zxx = signal.stft(arr[c], fs=sr, nperseg=nperseg, noverlap=nperseg // 2)
        mag = np.abs(Zxx)
        # Estimate stationary noise profile per frequency bin from quietest 15% of frames
        noise_profile = np.percentile(mag, 15, axis=1, keepdims=True)
        thresh = noise_profile * sensitivity + 1e-8
        # Smooth Wiener-like gain mask
        ratio = np.clip((mag - thresh) / (mag + 1e-8), 0.0, 1.0)
        mask = floor_gain + (1.0 - floor_gain) * (ratio**1.5)
        _, rec = signal.istft(Zxx * mask, fs=sr, nperseg=nperseg, noverlap=nperseg // 2)
        rec = rec[: arr.shape[1]]
        if len(rec) < arr.shape[1]:
            rec = np.pad(rec, (0, arr.shape[1] - len(rec)))
        out_channels.append(rec.astype(np.float32))
    return sanitize_audio(np.vstack(out_channels))


def fx_stereo_width(audio: np.ndarray, sr: int, params: dict[str, Any]) -> np.ndarray:
    """Mid/Side stereo width control (0.0 = mono, 1.0 = original, 2.0 = wide)."""
    arr = ensure_2d(audio)
    if arr.shape[0] < 2:
        return arr
    width = float(np.clip(params.get("width", 1.0), 0.0, 2.5))
    mid = 0.5 * (arr[0] + arr[1])
    side = 0.5 * (arr[0] - arr[1]) * width
    left = mid + side
    right = mid - side
    return sanitize_audio(np.vstack([left, right]))


def lufs_gain_db(audio: np.ndarray, sr: int, target_lufs: float) -> float:
    """Constant gain (dB) that brings audio to target_lufs; 0 when it is too quiet to measure."""
    data = ensure_2d(audio).T
    # Pad short SFX (<0.4s) briefly for BS.1770 meter measurement
    min_samples = int(0.45 * sr)
    if data.shape[0] < min_samples:
        data = np.pad(data, ((0, min_samples - data.shape[0]), (0, 0)))
    current = float(pyln.Meter(sr).integrated_loudness(data))
    if not math.isfinite(current) or current <= -70.0:
        return 0.0
    return float(np.clip(target_lufs - current, -36.0, 36.0))


def fx_normalize(audio: np.ndarray, sr: int, params: dict[str, Any]) -> np.ndarray:
    """Peak (dBTP) or Integrated LUFS loudness normalization."""
    arr = ensure_2d(audio)
    if arr.shape[1] == 0:
        return arr
    mode = str(params.get("mode", "peak")).lower()
    if mode == "lufs":
        target_lufs = float(params.get("target_lufs", -14.0))
        arr = arr * db_to_linear(lufs_gain_db(arr, sr, target_lufs))
        ceiling = float(params.get("ceiling_dbtp", -1.0))
        return fx_limiter(arr, sr, {"ceiling_dbtp": ceiling})

    target_db = float(params.get("target_db", -1.0))
    tp = compute_true_peak_dbtp(arr)
    if tp > -100.0:
        arr = arr * db_to_linear(target_db - tp)
    return sanitize_audio(arr)


def fx_multiband_comp(audio: np.ndarray, sr: int, params: dict[str, Any]) -> np.ndarray:
    """3-band crossover compressor (Low / Mid / High) for massive punchy game impacts & explosions."""
    arr = ensure_2d(audio)
    low_hz = float(np.clip(params.get("low_hz", 200.0), 40.0, 1000.0))
    high_hz = float(np.clip(params.get("high_hz", 2800.0), low_hz + 200.0, sr * 0.42))

    # 4th-order Butterworth crossover splits
    sos_lo = signal.butter(4, low_hz, btype="lowpass", fs=sr, output="sos")
    sos_hi = signal.butter(4, high_hz, btype="highpass", fs=sr, output="sos")

    lo = signal.sosfiltfilt(sos_lo, arr.astype(np.float64), axis=1).astype(np.float32)
    hi = signal.sosfiltfilt(sos_hi, arr.astype(np.float64), axis=1).astype(np.float32)
    mid = (arr - lo - hi).astype(np.float32)

    lo_c = fx_compressor(
        lo,
        sr,
        {
            "threshold_db": float(params.get("low_threshold_db", -16.0)),
            "ratio": float(params.get("low_ratio", 3.5)),
            "attack_ms": 12.0,
            "release_ms": 110.0,
            "makeup_db": float(params.get("low_gain_db", 1.0)),
        },
    )
    mid_c = fx_compressor(
        mid,
        sr,
        {
            "threshold_db": float(params.get("mid_threshold_db", -18.0)),
            "ratio": float(params.get("mid_ratio", 3.0)),
            "attack_ms": 5.0,
            "release_ms": 75.0,
            "makeup_db": float(params.get("mid_gain_db", 0.5)),
        },
    )
    hi_c = fx_compressor(
        hi,
        sr,
        {
            "threshold_db": float(params.get("high_threshold_db", -20.0)),
            "ratio": float(params.get("high_ratio", 3.0)),
            "attack_ms": 2.0,
            "release_ms": 50.0,
            "makeup_db": float(params.get("high_gain_db", 0.5)),
        },
    )
    return sanitize_audio(lo_c + mid_c + hi_c)


def fx_exciter(audio: np.ndarray, sr: int, params: dict[str, Any]) -> np.ndarray:
    """Harmonic high-frequency exciter for metallic sheen, sparkle, and air without harsh EQ peaks."""
    arr = ensure_2d(audio)
    freq_hz = float(np.clip(params.get("freq_hz", 3200.0), 800.0, 12000.0))
    drive_db = float(np.clip(params.get("drive_db", 10.0), 0.0, 30.0))
    mix = float(np.clip(params.get("mix", 0.35), 0.0, 1.0))

    sos = _biquad_sos("high_pass", freq_hz, sr, 0.0, 0.707)
    highs = signal.sosfilt(sos, arr.astype(np.float64), axis=1).astype(np.float32)
    drive = db_to_linear(drive_db)
    # Asymmetric harmonic generation (even + odd harmonics)
    harmonics = np.tanh(highs * drive + 0.15 * (highs * drive) ** 2) / max(1.0, math.sqrt(drive))
    harmonics = signal.sosfilt(sos, harmonics.astype(np.float64), axis=1).astype(np.float32)
    return sanitize_audio(arr + harmonics * mix)


def fx_sub_enhancer(audio: np.ndarray, sr: int, params: dict[str, Any]) -> np.ndarray:
    """Octave-down sub-harmonic weight generator for thin impacts, weapons, and doors."""
    arr = ensure_2d(audio)
    freq_hz = float(np.clip(params.get("freq_hz", 110.0), 40.0, 260.0))
    mix = float(np.clip(params.get("mix", 0.45), 0.0, 1.5))
    drive = float(np.clip(params.get("drive", 1.6), 1.0, 6.0))

    mono = np.mean(arr, axis=0).astype(np.float64)
    sos_lp = signal.butter(4, freq_hz * 1.4, btype="lowpass", fs=sr, output="sos")
    low = signal.sosfilt(sos_lp, mono)
    # Envelope-tracked octave-down synthesis via zero-crossing flip-flop divider
    signs = np.signbit(low)
    flips = np.cumsum(np.concatenate([[False], signs[1:] != signs[:-1]])) % 2
    divider = np.where(flips == 0, 1.0, -1.0)
    env = _envelope_follower(low, sr, attack_ms=3.0, release_ms=45.0)
    raw_sub = divider * env
    sos_sub_lp = signal.butter(4, max(45.0, freq_hz * 0.85), btype="lowpass", fs=sr, output="sos")
    sos_sub_hp = signal.butter(2, 28.0, btype="highpass", fs=sr, output="sos")
    sub = signal.sosfilt(sos_sub_hp, signal.sosfilt(sos_sub_lp, raw_sub))
    sub = np.tanh(sub * drive).astype(np.float32)

    sub_2d = np.repeat(sub[np.newaxis, :], arr.shape[0], axis=0)
    return sanitize_audio(arr + sub_2d * mix)


def fx_bitcrusher_lofi(audio: np.ndarray, sr: int, params: dict[str, Any]) -> np.ndarray:
    """Dedicated PSX / Retro / 8-bit / Radio Comms Lo-Fi processor."""
    arr = ensure_2d(audio)
    bit_depth = float(np.clip(params.get("bit_depth", 8.0), 2.0, 16.0))
    target_sr = float(np.clip(params.get("sample_rate_hz", 11025.0), 1500.0, float(sr)))
    bp_low = float(params.get("bandpass_low_hz", 180.0))
    bp_high = float(params.get("bandpass_high_hz", 5500.0))
    noise_db = float(params.get("noise_floor_db", -48.0))
    mix = float(np.clip(params.get("mix", 1.0), 0.0, 1.0))

    wet = arr.copy()
    # Sample-and-hold decimation
    step = max(1, int(round(sr / target_sr)))
    if step > 1:
        idx = (np.arange(wet.shape[1]) // step) * step
        wet = wet[:, idx]
    # Bit quantization
    levels = 2.0 ** (bit_depth - 1.0)
    wet = np.round(np.clip(wet, -1.0, 1.0) * levels) / levels
    # Radio/retro band-limiting
    if bp_low > 25.0:
        wet = signal.sosfilt(_biquad_sos("high_pass", bp_low, sr, 0.0, 0.707), wet.astype(np.float64), axis=1).astype(np.float32)
    if bp_high < sr * 0.45:
        wet = signal.sosfilt(_biquad_sos("low_pass", bp_high, sr, 0.0, 0.707), wet.astype(np.float64), axis=1).astype(np.float32)
    if noise_db > -75.0:
        rng = np.random.default_rng(1998)
        hiss = rng.normal(0.0, db_to_linear(noise_db), wet.shape).astype(np.float32)
        wet = wet + hiss

    return sanitize_audio(arr * (1.0 - mix) + wet * mix)


def fx_formant_shift(audio: np.ndarray, sr: int, params: dict[str, Any]) -> np.ndarray:
    """Spectral formant shifter (turns voices/roars into giant monsters or tiny creatures)."""
    arr = ensure_2d(audio)
    shift_semitones = float(np.clip(params.get("semitones", -4.0), -12.0, 12.0))
    if abs(shift_semitones) < 0.05 or arr.shape[1] < 1024:
        return arr

    # Shift spectral envelope by warping magnitude spectrum while keeping original pitch fine structure
    factor = 2.0 ** (shift_semitones / 12.0)
    nperseg = 1024
    hop = nperseg // 4
    out_ch = []
    for c in range(arr.shape[0]):
        _, _, Zxx = signal.stft(arr[c], fs=sr, nperseg=nperseg, noverlap=nperseg - hop)
        mag = np.abs(Zxx)
        phase = np.angle(Zxx)
        # Smooth spectral envelope per frame via low-order cepstral / moving average
        n_bins = mag.shape[0]
        kernel = np.hanning(17)
        kernel /= np.sum(kernel)
        env = np.apply_along_axis(lambda col: np.convolve(col, kernel, mode="same"), 0, mag) + 1e-7
        fine = mag / env

        # Warp the spectral envelope along frequency axis
        bins = np.arange(n_bins, dtype=np.float64)
        src_bins = np.clip(bins / factor, 0.0, n_bins - 1)
        warped_env = np.empty_like(env)
        for t_idx in range(env.shape[1]):
            warped_env[:, t_idx] = np.interp(src_bins, bins, env[:, t_idx])

        new_Zxx = (fine * warped_env) * np.exp(1j * phase)
        _, rec = signal.istft(new_Zxx, fs=sr, nperseg=nperseg, noverlap=nperseg - hop)
        rec = rec[: arr.shape[1]]
        if len(rec) < arr.shape[1]:
            rec = np.pad(rec, (0, arr.shape[1] - len(rec)))
        out_ch.append(rec.astype(np.float32))
    return sanitize_audio(np.vstack(out_ch))


def fx_auto_pan(audio: np.ndarray, sr: int, params: dict[str, Any]) -> np.ndarray:
    """LFO stereo auto-panner for spells, drones, and flying projectiles."""
    arr = ensure_2d(audio)
    if arr.shape[0] == 1:
        arr = np.repeat(arr, 2, axis=0)
    rate_hz = float(np.clip(params.get("rate_hz", 2.0), 0.05, 30.0))
    depth = float(np.clip(params.get("depth", 0.7), 0.0, 1.0))
    phase_deg = float(params.get("phase_deg", 0.0))

    t = np.arange(arr.shape[1], dtype=np.float32) / sr
    pan = depth * np.sin(2.0 * math.pi * rate_hz * t + math.radians(phase_deg))
    angle = (pan + 1.0) * (math.pi / 4.0)
    out = arr.copy()
    out[0] *= np.cos(angle) * math.sqrt(2.0)
    out[1] *= np.sin(angle) * math.sqrt(2.0)
    return sanitize_audio(out)


def fx_dc_remove(audio: np.ndarray, sr: int, params: dict[str, Any]) -> np.ndarray:
    """Precision 15 Hz DC-blocking high-pass filter."""
    arr = ensure_2d(audio)
    freq = float(np.clip(params.get("freq_hz", 18.0), 5.0, 60.0))
    sos = _biquad_sos("high_pass", freq, sr, 0.0, 0.707)
    return sanitize_audio(signal.sosfilt(sos, arr.astype(np.float64), axis=1))


def fx_stereo_haas(audio: np.ndarray, sr: int, params: dict[str, Any]) -> np.ndarray:
    """Haas micro-delay stereo widener with low-end mono-maker so bass stays mono-safe."""
    arr = ensure_2d(audio)
    if arr.shape[0] == 1:
        arr = np.repeat(arr, 2, axis=0)
    delay_ms = float(np.clip(params.get("delay_ms", 12.0), 1.0, 35.0))
    mix = float(np.clip(params.get("mix", 0.6), 0.0, 1.0))
    mono_below_hz = float(np.clip(params.get("mono_below_hz", 160.0), 20.0, 600.0))

    sos_lo = signal.butter(4, mono_below_hz, btype="lowpass", fs=sr, output="sos")
    lo = signal.sosfiltfilt(sos_lo, arr.astype(np.float64), axis=1).astype(np.float32)
    hi = (arr - lo).astype(np.float32)

    # Keep low frequencies pure mono
    lo_mono = np.mean(lo, axis=0, keepdims=True)
    lo_st = np.repeat(lo_mono, 2, axis=0)

    shift = int(round(delay_ms * sr / 1000.0))
    hi_haas = hi.copy()
    if shift > 0 and shift < hi.shape[1]:
        hi_haas[1] = np.concatenate([np.zeros(shift, dtype=np.float32), hi[1, :-shift]])

    hi_out = hi * (1.0 - mix) + hi_haas * mix
    return sanitize_audio(lo_st + hi_out)


FX_REGISTRY = {
    "parametric_eq": fx_parametric_eq,
    "transient_shaper": fx_transient_shaper,
    "compressor": fx_compressor,
    "multiband_comp": fx_multiband_comp,
    "limiter": fx_limiter,
    "gate": fx_gate,
    "distortion": fx_distortion,
    "exciter": fx_exciter,
    "sub_enhancer": fx_sub_enhancer,
    "bitcrusher_lofi": fx_bitcrusher_lofi,
    "pitch_shift": fx_pitch_shift,
    "formant_shift": fx_formant_shift,
    "time_stretch": fx_time_stretch,
    "reverb": fx_reverb,
    "convolution": fx_convolution,
    "delay": fx_delay,
    "chorus": fx_chorus,
    "phaser": fx_phaser,
    "ring_mod": fx_ring_mod,
    "auto_pan": fx_auto_pan,
    "spectral_denoise": fx_spectral_denoise,
    "dc_remove": fx_dc_remove,
    "stereo_width": fx_stereo_width,
    "stereo_haas": fx_stereo_haas,
    "normalize": fx_normalize,
}


def apply_fx_chain(audio: np.ndarray, sr: int, fx_chain: list[EffectNode]) -> np.ndarray:
    out = ensure_2d(audio)
    for node in fx_chain:
        if not node.enabled:
            continue
        fn = FX_REGISTRY.get(node.type)
        if fn is None:
            continue
        out = fn(out, sr, node.params)
    return sanitize_audio(out)
