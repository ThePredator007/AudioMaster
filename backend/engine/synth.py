"""Deterministic procedural game SFX synthesis engine (8 engines, zero external API required)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy import signal

from backend.engine.dsp import _biquad_sos
from backend.engine.editing import sanitize_audio
from backend.models.project import SynthSource


def _adsr_envelope(
    n: int,
    sr: int,
    attack_ms: float = 5.0,
    decay_ms: float = 120.0,
    sustain: float = 0.0,
    release_ms: float = 80.0,
) -> np.ndarray:
    a = max(1, int(round(attack_ms * sr / 1000.0)))
    d = max(1, int(round(decay_ms * sr / 1000.0)))
    r = max(1, int(round(release_ms * sr / 1000.0)))
    env = np.zeros(n, dtype=np.float64)

    if a + d + r > n:
        scale = n / float(a + d + r)
        a = max(1, int(a * scale))
        d = max(1, int(d * scale))
        r = max(1, n - a - d)

    s_len = max(0, n - a - d - r)
    pos = 0
    if a > 0:
        env[pos : pos + a] = np.linspace(0.0, 1.0, a)
        pos += a
    if d > 0 and pos < n:
        end = min(n, pos + d)
        t = np.linspace(0.0, 1.0, end - pos)
        env[pos:end] = sustain + (1.0 - sustain) * np.exp(-4.5 * t)
        pos = end
    if s_len > 0 and pos < n:
        end = min(n, pos + s_len)
        env[pos:end] = sustain
        pos = end
    if pos < n:
        rem = n - pos
        start_val = env[pos - 1] if pos > 0 else sustain
        t = np.linspace(0.0, 1.0, rem)
        env[pos:] = start_val * np.exp(-5.0 * t)
    return env


def _waveform(phase: np.ndarray, shape: str) -> np.ndarray:
    s = shape.lower()
    if s == "triangle":
        return 2.0 * np.abs(2.0 * (phase / (2.0 * math.pi) - np.floor(phase / (2.0 * math.pi) + 0.5))) - 1.0
    if s == "saw":
        frac = (phase / (2.0 * math.pi)) % 1.0
        return 2.0 * frac - 1.0
    if s == "square":
        return np.where(np.sin(phase) >= 0.0, 1.0, -1.0)
    if s == "pulse25":
        frac = (phase / (2.0 * math.pi)) % 1.0
        # Zero-mean 25% pulse wave (no DC offset!)
        return np.where(frac < 0.25, 1.5, -0.5)
    return np.sin(phase)


def _pitch_sweep(n: int, start_hz: float, end_hz: float, curve: str = "exp") -> np.ndarray:
    t = np.linspace(0.0, 1.0, n, dtype=np.float64)
    if curve == "linear":
        return start_hz + (end_hz - start_hz) * t
    if curve == "fast_exp":
        return end_hz + (start_hz - end_hz) * np.exp(-7.0 * t)
    s = max(1.0, start_hz)
    e = max(1.0, end_hz)
    return s * np.power(e / s, t)


def _synth_osc(n: int, sr: int, params: dict[str, Any], rng: np.random.Generator) -> np.ndarray:
    shape = str(params.get("waveform", "sine"))
    start_hz = float(params.get("start_hz", 440.0))
    end_hz = float(params.get("end_hz", start_hz))
    sweep_curve = str(params.get("pitch_curve", "exp"))
    detune_cents = float(params.get("detune_cents", 0.0))
    voices = int(np.clip(params.get("voices", 1), 1, 7))
    stereo_spread = float(np.clip(params.get("stereo_spread", 0.3), 0.0, 1.0))

    freqs = _pitch_sweep(n, start_hz, end_hz, sweep_curve)
    env = _adsr_envelope(
        n,
        sr,
        attack_ms=float(params.get("attack_ms", 4.0)),
        decay_ms=float(params.get("decay_ms", 160.0)),
        sustain=float(params.get("sustain", 0.0)),
        release_ms=float(params.get("release_ms", 80.0)),
    )

    out = np.zeros((2, n), dtype=np.float64)
    for v in range(voices):
        if voices == 1:
            offset_cents = detune_cents
            pan = 0.0
        else:
            frac = (v / (voices - 1)) * 2.0 - 1.0
            offset_cents = frac * max(6.0, detune_cents)
            pan = frac * stereo_spread
        mult = 2.0 ** (offset_cents / 1200.0)
        init_phase = rng.uniform(0.0, 2.0 * math.pi) if voices > 1 else 0.0
        phase = init_phase + 2.0 * math.pi * np.cumsum(freqs * mult) / sr
        sig = _waveform(phase, shape) * env
        out[0] += sig * math.cos((pan + 1.0) * math.pi / 4.0)
        out[1] += sig * math.sin((pan + 1.0) * math.pi / 4.0)

    out /= max(1.0, math.sqrt(voices))
    return out


def _synth_fm(n: int, sr: int, params: dict[str, Any], rng: np.random.Generator) -> np.ndarray:
    """2-operator FM synthesis for metallic clangs, sci-fi lasers, glass chimes, and UI bells."""
    carrier_start = float(params.get("carrier_hz", 520.0))
    carrier_end = float(params.get("carrier_end_hz", carrier_start))
    mod_ratio = float(params.get("mod_ratio", 2.756))
    mod_index = float(params.get("mod_index", 5.5))
    mod_decay_ms = float(params.get("mod_decay_ms", 180.0))

    c_freq = _pitch_sweep(n, carrier_start, carrier_end, str(params.get("pitch_curve", "exp")))
    m_freq = c_freq * mod_ratio
    t = np.arange(n, dtype=np.float64) / sr
    mod_env = np.exp(-t / max(0.005, mod_decay_ms / 1000.0))
    amp_env = _adsr_envelope(
        n,
        sr,
        attack_ms=float(params.get("attack_ms", 1.5)),
        decay_ms=float(params.get("decay_ms", 260.0)),
        sustain=float(params.get("sustain", 0.0)),
        release_ms=float(params.get("release_ms", 120.0)),
    )

    m_phase = 2.0 * math.pi * np.cumsum(m_freq) / sr
    c_phase = 2.0 * math.pi * np.cumsum(c_freq) / sr
    left = np.sin(c_phase + mod_index * mod_env * np.sin(m_phase)) * amp_env
    right = np.sin(c_phase + mod_index * mod_env * np.sin(m_phase + 0.18)) * amp_env
    return np.vstack([left, right])


def _synth_noise(n: int, sr: int, params: dict[str, Any], rng: np.random.Generator) -> np.ndarray:
    """Sculpted noise generator with mono-safe stereo width control and dynamic filter sweep."""
    color = str(params.get("color", "white")).lower()
    # Controlled stereo width (0 = pure mono, 0.35 = natural mono-compatible stereo, 1.0 = wide uncorrelated)
    stereo_width = float(np.clip(params.get("stereo_width", 0.35), 0.0, 1.0))

    mid_raw = rng.standard_normal(n)
    side_raw = rng.standard_normal(n) if stereo_width > 0.01 else np.zeros(n)

    def _colorize(sig: np.ndarray) -> np.ndarray:
        if color == "pink":
            freqs = np.fft.rfftfreq(n, 1.0 / sr)
            scale = 1.0 / np.maximum(1.0, np.sqrt(freqs / 20.0))
            scale[0] = 0.0
            return np.fft.irfft(np.fft.rfft(sig) * scale, n=n)
        if color == "brown":
            b = np.cumsum(sig)
            sos_hp = _biquad_sos("high_pass", 25.0, sr, 0.0, 0.707)
            return signal.sosfilt(sos_hp, b)
        if color == "crackle":
            density = float(np.clip(params.get("density", 0.015), 0.0005, 0.25))
            mask = rng.random(n) < density
            return sig * mask * 6.0
        return sig

    mid_c = _colorize(mid_raw)
    side_c = _colorize(side_raw) if stereo_width > 0.01 else np.zeros(n)
    raw = np.vstack([mid_c + side_c * stereo_width, mid_c - side_c * stereo_width])

    peak = float(np.max(np.abs(raw)))
    if peak > 1e-8:
        raw /= peak

    ftype = str(params.get("filter_type", "bandpass")).lower()
    fc_start = float(params.get("cutoff_start_hz", 1200.0))
    fc_end = float(params.get("cutoff_end_hz", fc_start))
    q = float(np.clip(params.get("q", 1.5), 0.2, 16.0))

    if ftype != "none":
        fc_curve = _pitch_sweep(n, fc_start, fc_end, str(params.get("filter_curve", "exp")))
        block = 128
        filtered = np.zeros_like(raw)
        zi = [np.zeros((1, 2), dtype=np.float64) for _ in range(2)]
        for start in range(0, n, block):
            end = min(n, start + block)
            fc = float(np.mean(fc_curve[start:end]))
            if ftype == "bandpass":
                w0 = 2.0 * math.pi * np.clip(fc, 25.0, sr * 0.47) / sr
                alpha = math.sin(w0) / (2.0 * q)
                cosw = math.cos(w0)
                a0 = 1.0 + alpha
                sos = np.array([[alpha / a0, 0.0, -alpha / a0, 1.0, -2.0 * cosw / a0, (1.0 - alpha) / a0]])
            else:
                sos = _biquad_sos(ftype, fc, sr, 0.0, q)
            for c in range(2):
                filtered[c, start:end], zi[c] = signal.sosfilt(sos, raw[c, start:end], zi=zi[c])
        raw = filtered

    env = _adsr_envelope(
        n,
        sr,
        attack_ms=float(params.get("attack_ms", 12.0)),
        decay_ms=float(params.get("decay_ms", 250.0)),
        sustain=float(params.get("sustain", 0.0)),
        release_ms=float(params.get("release_ms", 120.0)),
    )
    return raw * env[np.newaxis, :]


def _synth_sub_impact(n: int, sr: int, params: dict[str, Any], rng: np.random.Generator) -> np.ndarray:
    """Punchy sub-bass drop + optional sharp transient click for hits, kicks, explosions, doors."""
    start_hz = float(params.get("start_hz", 160.0))
    end_hz = float(params.get("end_hz", 36.0))
    click_level = float(np.clip(params.get("click_level", 0.35), 0.0, 1.0))
    drive = float(np.clip(params.get("drive", 1.8), 1.0, 10.0))

    freqs = _pitch_sweep(n, start_hz, end_hz, "fast_exp")
    phase = 2.0 * math.pi * np.cumsum(freqs) / sr
    env = _adsr_envelope(
        n,
        sr,
        attack_ms=float(params.get("attack_ms", 1.0)),
        decay_ms=float(params.get("decay_ms", 220.0)),
        sustain=0.0,
        release_ms=float(params.get("release_ms", 90.0)),
    )
    sub = np.tanh(np.sin(phase) * drive) * env

    if click_level > 0.0:
        click_len = min(n, max(16, int(0.008 * sr)))
        click_noise = rng.standard_normal(click_len) * np.exp(-np.linspace(0.0, 6.0, click_len))
        sos = _biquad_sos("high_pass", 1200.0, sr, 0.0, 0.707)
        click_noise = signal.sosfilt(sos, click_noise)
        sub[:click_len] += click_noise * click_level

    return np.vstack([sub, sub])


def _synth_modal(n: int, sr: int, params: dict[str, Any], rng: np.random.Generator) -> np.ndarray:
    """Modal physical-modeling resonator for metal hits, wood knocks, glass pings, stones."""
    base_hz = float(params.get("base_hz", 380.0))
    material = str(params.get("material", "metal")).lower()
    decay_ms = float(params.get("decay_ms", 350.0))
    brightness = float(np.clip(params.get("brightness", 0.7), 0.1, 1.5))

    ratios_map = {
        "metal": [1.0, 1.58, 2.34, 3.19, 4.41, 5.87, 7.23],
        "wood": [1.0, 1.42, 2.08, 2.81, 3.65],
        "glass": [1.0, 2.32, 3.85, 5.61, 7.92, 10.4],
        "stone": [1.0, 1.29, 1.73, 2.41, 3.12],
    }
    ratios = ratios_map.get(material, ratios_map["metal"])

    t = np.arange(n, dtype=np.float64) / sr
    base_tau = max(0.012, decay_ms / 1000.0)
    left = np.zeros(n, dtype=np.float64)
    right = np.zeros(n, dtype=np.float64)

    for i, r in enumerate(ratios):
        freq = base_hz * r * rng.uniform(0.992, 1.008)
        if freq >= sr * 0.46:
            continue
        tau = base_tau / (1.0 + i * (1.2 - 0.5 * brightness))
        amp = (1.0 / (1.0 + i * 0.65)) * (brightness ** (i * 0.35))
        ph_l = rng.uniform(0.0, 2.0 * math.pi)
        ph_r = ph_l + rng.uniform(-0.22, 0.22)
        env = np.exp(-t / max(0.005, tau)) * (1.0 - np.exp(-t / 0.0012))
        left += amp * np.sin(2.0 * math.pi * freq * t + ph_l) * env
        right += amp * np.sin(2.0 * math.pi * freq * t + ph_r) * env

    imp_len = min(n, max(8, int(0.005 * sr)))
    imp = rng.standard_normal(imp_len) * np.exp(-np.linspace(0.0, 5.0, imp_len)) * 0.35
    left[:imp_len] += imp
    right[:imp_len] += imp

    peak = max(1e-6, float(np.max(np.abs(np.vstack([left, right])))))
    return np.vstack([left, right]) / peak * 0.85


def _synth_karplus(n: int, sr: int, params: dict[str, Any], rng: np.random.Generator) -> np.ndarray:
    """Zero-DC Karplus-Strong plucked string / magic harp / bowstring resonator."""
    freq_hz = float(np.clip(params.get("freq_hz", 220.0), 40.0, 4000.0))
    damping = float(np.clip(params.get("damping", 0.994), 0.9, 0.9995))
    period = max(2, int(round(sr / freq_hz)))

    buf = rng.uniform(-1.0, 1.0, period).astype(np.float64)
    buf -= np.mean(buf)  # Eliminate DC offset completely!
    out = np.zeros(n, dtype=np.float64)
    idx = 0
    for i in range(n):
        out[i] = buf[idx]
        nxt = (idx + 1) % period
        buf[idx] = damping * 0.5 * (buf[idx] + buf[nxt])
        idx = nxt

    out -= np.mean(out)
    peak = max(1e-6, float(np.max(np.abs(out))))
    out = (out / peak) * 0.85
    shift = min(n // 4, int(0.0004 * sr))
    right = np.roll(out, shift)
    return np.vstack([out, right])


def _synth_granular_impact(n: int, sr: int, params: dict[str, Any], rng: np.random.Generator) -> np.ndarray:
    """Multi-grain stochastic foley synthesizer for realistic stone footsteps, gravel, glass shatter, debris."""
    grain_count = int(np.clip(params.get("grain_count", 28), 3, 180))
    min_freq = float(params.get("min_freq_hz", 450.0))
    max_freq = float(params.get("max_freq_hz", 4800.0))
    grain_ms = float(np.clip(params.get("grain_ms", 14.0), 2.0, 120.0))
    spread_ms = float(np.clip(params.get("spread_ms", 90.0), 5.0, 4000.0))
    q = float(np.clip(params.get("q", 2.2), 0.5, 12.0))
    tonality = float(np.clip(params.get("tonality", 0.15), 0.0, 1.0))  # 0 = gritty stone/gravel, 0.7 = glass shards
    stereo_width = float(np.clip(params.get("stereo_width", 0.3), 0.0, 1.0))

    left = np.zeros(n, dtype=np.float64)
    right = np.zeros(n, dtype=np.float64)
    spread_samples = max(1, min(n - 1, int(spread_ms * sr / 1000.0)))

    for i in range(grain_count):
        # Cluster more grains near impact start (exponential arrival)
        u = rng.random() ** 1.7
        pos = int(u * spread_samples)
        g_len = max(16, int(round(grain_ms * rng.uniform(0.45, 1.6) * sr / 1000.0)))
        end = min(n, pos + g_len)
        actual_len = end - pos
        if actual_len < 8:
            continue

        fc = float(np.exp(rng.uniform(math.log(max(60.0, min_freq)), math.log(min(sr * 0.44, max_freq)))))
        t_g = np.arange(actual_len, dtype=np.float64) / sr
        env = np.exp(-t_g / max(0.001, (actual_len / sr) * 0.28)) * (1.0 - np.exp(-t_g / 0.0005))

        noise_burst = rng.standard_normal(actual_len)
        w0 = 2.0 * math.pi * fc / sr
        alpha = math.sin(w0) / (2.0 * q)
        cosw = math.cos(w0)
        a0 = 1.0 + alpha
        sos = np.array([[alpha / a0, 0.0, -alpha / a0, 1.0, -2.0 * cosw / a0, (1.0 - alpha) / a0]])
        grain = signal.sosfilt(sos, noise_burst)

        if tonality > 0.01:
            grain = grain * (1.0 - tonality) + np.sin(2.0 * math.pi * fc * t_g) * tonality * 0.6

        amp = rng.uniform(0.35, 1.0) * (1.0 - 0.55 * u)
        grain *= env * amp
        pan = rng.uniform(-stereo_width, stereo_width)
        left[pos:end] += grain * math.cos((pan + 1.0) * math.pi / 4.0)
        right[pos:end] += grain * math.sin((pan + 1.0) * math.pi / 4.0)

    out = np.vstack([left, right])
    peak = max(1e-6, float(np.max(np.abs(out))))
    return (out / peak) * 0.85


def _synth_drone_pad(n: int, sr: int, params: dict[str, Any], rng: np.random.Generator) -> np.ndarray:
    """Evolving harmonic drone/pad synthesizer for horror rooms, sci-fi engines, force fields."""
    root_hz = float(np.clip(params.get("root_hz", 65.0), 25.0, 1000.0))
    harmonics = params.get("harmonics", [1.0, 1.5, 2.0, 3.01, 4.98])
    lfo_hz = float(np.clip(params.get("lfo_hz", 0.35), 0.05, 8.0))
    lfo_depth = float(np.clip(params.get("lfo_depth", 0.35), 0.0, 1.0))
    noise_mix = float(np.clip(params.get("noise_mix", 0.18), 0.0, 1.0))
    stereo_spread = float(np.clip(params.get("stereo_spread", 0.35), 0.0, 1.0))

    t = np.arange(n, dtype=np.float64) / sr
    left = np.zeros(n, dtype=np.float64)
    right = np.zeros(n, dtype=np.float64)

    for idx, ratio in enumerate(harmonics):
        f = root_hz * float(ratio)
        if f >= sr * 0.45:
            continue
        amp = 1.0 / (1.0 + idx * 0.75)
        mod = 1.0 + lfo_depth * 0.4 * np.sin(2.0 * math.pi * (lfo_hz * (1.0 + idx * 0.17)) * t + idx)
        det = 1.0 + rng.uniform(-0.0025, 0.0025)
        base_ph = rng.uniform(0, 2 * math.pi)
        ph_l = 2.0 * math.pi * f * t + base_ph
        ph_r = 2.0 * math.pi * (f * det) * t + base_ph + rng.uniform(-0.22, 0.22)
        sig_l = np.sin(ph_l) * mod * amp
        sig_r = np.sin(ph_r) * mod * amp
        left += sig_l * (1.0 - 0.3 * stereo_spread) + sig_r * (0.3 * stereo_spread)
        right += sig_r * (1.0 - 0.3 * stereo_spread) + sig_l * (0.3 * stereo_spread)

    if noise_mix > 0.01:
        n_sig = _synth_noise(
            n,
            sr,
            {
                "color": "brown",
                "stereo_width": stereo_spread,
                "filter_type": "low_pass",
                "cutoff_start_hz": root_hz * 5.0,
                "cutoff_end_hz": root_hz * 5.0,
                "attack_ms": 20,
                "decay_ms": 40,
                "sustain": 1.0,
                "release_ms": 20,
            },
            rng,
        )
        left += n_sig[0] * noise_mix
        right += n_sig[1] * noise_mix

    out = np.vstack([left, right])
    peak = max(1e-6, float(np.max(np.abs(out))))
    return (out / peak) * 0.75


SYNTH_ENGINES = {
    "osc": _synth_osc,
    "fm": _synth_fm,
    "noise": _synth_noise,
    "sub_impact": _synth_sub_impact,
    "modal": _synth_modal,
    "karplus": _synth_karplus,
    "granular_impact": _synth_granular_impact,
    "drone_pad": _synth_drone_pad,
}


def synthesize_source(source: SynthSource, sr: int) -> np.ndarray:
    n = max(16, int(round(source.duration_ms * sr / 1000.0)))
    rng = np.random.default_rng(source.seed)
    fn = SYNTH_ENGINES.get(source.engine, _synth_osc)
    audio = fn(n, sr, source.params, rng)
    # Apply gentle 3ms anti-click fade-out at buffer end to prevent hard-cutoff clicks
    anti_click = min(audio.shape[1] // 4, max(16, int(0.003 * sr)))
    if anti_click > 1:
        fade = np.linspace(1.0, 0.0, anti_click, dtype=np.float64)[np.newaxis, :]
        audio[:, -anti_click:] *= fade
    peak = float(np.max(np.abs(audio)))
    if peak > 0.98:
        audio = audio * (0.92 / peak)
    return sanitize_audio(audio)
