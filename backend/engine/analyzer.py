"""AI Ears: Quantitative acoustic telemetry, diagnostic visuals (PNG), and A/B diff analysis."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pyloudnorm as pyln
from scipy import signal

from backend.engine.dsp import compute_true_peak_dbtp
from backend.engine.editing import ensure_2d, linear_to_db

FREQ_BANDS = [
    ("sub_20_60", 20.0, 60.0),
    ("bass_60_250", 60.0, 250.0),
    ("low_mid_250_500", 250.0, 500.0),
    ("mid_500_2k", 500.0, 2000.0),
    ("upper_mid_2k_4k", 2000.0, 4000.0),
    ("presence_4k_8k", 4000.0, 8000.0),
    ("air_8k_20k", 8000.0, 20000.0),
]


def _measure_lufs(audio: np.ndarray, sr: int) -> tuple[float, float]:
    """Compute Integrated LUFS and Short-Term Max LUFS (safely padded for short SFX)."""
    arr = ensure_2d(audio)
    meter = pyln.Meter(sr)
    # Integrated loudness requires >= 0.4s
    min_int = int(0.45 * sr)
    data = arr.T.astype(np.float64)
    if data.shape[0] < min_int:
        data_int = np.pad(data, ((0, min_int - data.shape[0]), (0, 0)))
    else:
        data_int = data

    try:
        integrated = float(meter.integrated_loudness(data_int))
    except Exception:
        integrated = -70.0
    if not math.isfinite(integrated):
        integrated = -70.0

    # Short-term max (400ms sliding window for game SFX impact evaluation)
    win = max(1, int(0.4 * sr))
    hop = max(1, int(0.05 * sr))
    st_max = integrated
    if data.shape[0] > win:
        vals = []
        for start in range(0, data.shape[0] - win + 1, hop):
            seg = data[start : start + win]
            try:
                v = float(meter.integrated_loudness(seg))
                if math.isfinite(v):
                    vals.append(v)
            except Exception:
                pass
        if vals:
            st_max = max(vals)
    return round(integrated, 2), round(st_max, 2)


def _persistent_peak_flags(mono: np.ndarray, sr: int, peak_freqs: list[float]) -> list[bool]:
    """Which spectral peaks really ring through the sound.

    A short or decaying noise burst has random spikes in its averaged spectrum; those move from
    frame to frame, while a true resonance or pitch stays in place.
    """
    nper = 1024 if len(mono) >= 6144 else 256
    if len(mono) < nper * 2 or not peak_freqs:
        return [False] * len(peak_freqs)
    freqs, _, spec = signal.stft(mono, fs=sr, nperseg=nper, noverlap=nper // 2, boundary=None, padded=False)
    level = 20.0 * np.log10(np.abs(spec) + 1e-12)
    loudness = np.max(level, axis=0)
    level = level[:, loudness > np.max(loudness) - 30.0]
    if level.shape[1] < 4:
        return [False] * len(peak_freqs)
    flags = []
    for f_hz in peak_freqs:
        i = int(np.argmin(np.abs(freqs - f_hz)))
        around = np.median(level[max(1, i - 10) : i + 11], axis=0)
        here = np.max(level[max(0, i - 1) : i + 2], axis=0)
        flags.append(bool(np.mean(here - around >= 8.0) >= 0.7))
    return flags


def _classify_peaks(
    mono: np.ndarray,
    sr: int,
    freqs: np.ndarray,
    psd: np.ndarray,
    peaks: list[dict[str, Any]],
) -> bool:
    """Set `harsh` on each peak; return True when the sound is tonal by nature (metal, bell, UI, drone)."""
    lasting = _persistent_peak_flags(mono, sr, [p["freq_hz"] for p in peaks])
    psd_db = 10.0 * np.log10(np.maximum(psd, 1e-20))
    loudest_db = float(np.max(psd_db))
    tone_bins = np.zeros(len(freqs), dtype=bool)
    level_db = []
    for pk, lasts in zip(peaks, lasting):
        i = int(np.argmin(np.abs(freqs - pk["freq_hz"])))
        level_db.append(float(psd_db[i]))
        if lasts:
            tone_bins[max(0, i - 2) : i + 3] = True
    tonal = sum(lasting) >= 3 or float(np.sum(psd[tone_bins])) > 0.6 * float(np.sum(psd))
    for pk, lasts, lvl in zip(peaks, lasting, level_db):
        # Harsh = one lasting, clearly audible ring in the ear's sensitive range over broadband sound
        pk["harsh"] = bool(
            lasts
            and not tonal
            and 1500.0 <= pk["freq_hz"] <= 10000.0
            and pk["prominence_db"] >= 7.0
            and lvl >= loudest_db - 25.0
        )
    return tonal


def analyze_audio(
    audio: np.ndarray,
    sr: int,
    loop_enabled: bool = False,
) -> dict[str, Any]:
    """Compute comprehensive mastering & game-SFX acoustic telemetry."""
    arr = ensure_2d(audio)
    ch, n = arr.shape
    duration_ms = (n / sr) * 1000.0 if n > 0 else 0.0
    if n == 0:
        return {"duration_ms": 0.0, "diagnostics": ["Empty audio buffer"]}

    mono = np.mean(arr, axis=0).astype(np.float64)
    abs_all = np.max(np.abs(arr), axis=0)

    peak_lin = float(np.max(abs_all))
    peak_dbfs = round(linear_to_db(peak_lin), 2)
    true_peak_dbtp = round(compute_true_peak_dbtp(arr), 2)
    rms_lin = float(np.sqrt(np.mean(arr.astype(np.float64) ** 2)))
    rms_dbfs = round(linear_to_db(rms_lin), 2)
    crest_factor_db = round(max(0.0, peak_dbfs - rms_dbfs), 2)
    dc_offset = round(float(np.mean(mono)), 6)

    # Active region & silence detection (-55 dBFS threshold)
    sil_thresh = 10.0 ** (-55.0 / 20.0)
    active_idx = np.flatnonzero(abs_all > sil_thresh)
    if len(active_idx) > 0:
        first_active = int(active_idx[0])
        last_active = int(active_idx[-1])
        leading_silence_ms = round((first_active / sr) * 1000.0, 2)
        trailing_silence_ms = round(((n - 1 - last_active) / sr) * 1000.0, 2)
        active_duration_ms = round(((last_active - first_active + 1) / sr) * 1000.0, 2)
    else:
        leading_silence_ms = round(duration_ms, 2)
        trailing_silence_ms = 0.0
        active_duration_ms = 0.0

    # Clipping detection
    clip_indices = np.flatnonzero(abs_all >= 0.999)
    clip_count = int(len(clip_indices))
    clip_timestamps_ms: list[float] = []
    if clip_count > 0:
        # Cluster consecutive clip samples into event timestamps (max 10)
        splits = np.where(np.diff(clip_indices) > int(0.005 * sr))[0] + 1
        groups = np.split(clip_indices, splits)
        clip_timestamps_ms = [round((int(g[0]) / sr) * 1000.0, 2) for g in groups[:10]]

    # Mono compatibility correlation (crucial for Unity 3D spatial audio)
    if ch >= 2:
        l_sig = arr[0].astype(np.float64)
        r_sig = arr[1].astype(np.float64)
        denom = float(np.linalg.norm(l_sig) * np.linalg.norm(r_sig))
        mono_corr = round(float(np.dot(l_sig, r_sig) / denom), 3) if denom > 1e-12 else 1.0
    else:
        mono_corr = 1.0

    # Loudness (LUFS)
    integrated_lufs, short_term_max_lufs = _measure_lufs(arr, sr)

    # Spectral Analysis (Welch / FFT)
    nperseg = min(4096, max(256, 2 ** int(math.log2(max(256, n)))))
    freqs, psd = signal.welch(mono, fs=sr, nperseg=nperseg, noverlap=nperseg // 2)
    mag = np.sqrt(np.maximum(psd, 1e-20))
    mag_db = 20.0 * np.log10(mag + 1e-12)

    mag_sum = float(np.sum(mag))
    if mag_sum > 1e-12:
        spectral_centroid_hz = round(float(np.sum(freqs * mag) / mag_sum), 1)
        cumsum = np.cumsum(mag)
        roll_idx = int(np.searchsorted(cumsum, 0.85 * mag_sum))
        spectral_rolloff_hz = round(float(freqs[min(roll_idx, len(freqs) - 1)]), 1)
        geom_mean = float(np.exp(np.mean(np.log(mag + 1e-12))))
        arith_mean = float(np.mean(mag + 1e-12))
        spectral_flatness = round(float(geom_mean / arith_mean), 4)
    else:
        spectral_centroid_hz = 0.0
        spectral_rolloff_hz = 0.0
        spectral_flatness = 0.0

    # 7-band energy balance (relative dB normalized to total power)
    total_power = float(np.sum(psd)) + 1e-20
    band_energy_db: dict[str, float] = {}
    for bname, flo, fhi in FREQ_BANDS:
        mask = (freqs >= flo) & (freqs < fhi)
        if np.any(mask):
            bp = float(np.sum(psd[mask]))
            band_energy_db[bname] = round(10.0 * math.log10(max(bp / total_power, 1e-12)), 2)
        else:
            band_energy_db[bname] = -120.0

    # Narrowband resonant peak detection (flags harsh/ringing frequencies for surgical Notch EQ)
    resonant_peaks: list[dict[str, Any]] = []
    audible_mask = (freqs >= 80.0) & (freqs <= min(16000.0, sr * 0.45))
    if np.sum(audible_mask) > 15:
        af = freqs[audible_mask]
        adb = mag_db[audible_mask]
        # Local moving-median baseline (robust against narrow spikes)
        k = min(21, (len(adb) // 2) * 2 - 1)
        if k >= 5:
            baseline = signal.medfilt(adb, kernel_size=k)
            excess = adb - baseline
            pk_idx, props = signal.find_peaks(excess, height=4.5, distance=max(2, len(adb) // 40), prominence=3.5)
            ranked = sorted(
                zip(pk_idx, props["peak_heights"]),
                key=lambda x: x[1],
                reverse=True,
            )[:5]
            for idx, prom in ranked:
                resonant_peaks.append(
                    {
                        "freq_hz": round(float(af[idx]), 1),
                        "prominence_db": round(float(prom), 2),
                    }
                )

    is_tonal = _classify_peaks(mono, sr, freqs, psd, resonant_peaks)

    # Loop seam discontinuity check
    loop_seam: dict[str, float] | None = None
    if loop_enabled and n > 64:
        amp_jump = float(np.max(np.abs(arr[:, 0] - arr[:, -1])))
        slope_start = float(np.mean(np.abs(arr[:, 1] - arr[:, 0])))
        slope_end = float(np.mean(np.abs(arr[:, -1] - arr[:, -2])))
        win_s = min(n // 4, int(0.08 * sr))
        rms_start = float(np.sqrt(np.mean(arr[:, :win_s] ** 2)))
        rms_end = float(np.sqrt(np.mean(arr[:, -win_s:] ** 2)))
        rms_diff_db = abs(linear_to_db(rms_start) - linear_to_db(rms_end))
        loop_seam = {
            "amplitude_jump": round(amp_jump, 5),
            "slope_mismatch": round(abs(slope_start - slope_end), 5),
            "edge_rms_diff_db": round(rms_diff_db, 2),
        }

    # Actionable AI Engineering Diagnostics
    diagnostics: list[str] = []
    if clip_count > 0 or true_peak_dbtp > -0.1:
        diagnostics.append(
            f"CLIPPING WARNING: True peak {true_peak_dbtp} dBTP ({clip_count} clipped samples near {clip_timestamps_ms[:3]} ms). Add/lower Master Limiter ceiling to -1.0 dBTP."
        )
    if abs(dc_offset) > 0.01:
        diagnostics.append(
            f"DC OFFSET: {dc_offset:+.4f}. Add a High-Pass EQ at 20-35 Hz."
        )
    if ch >= 2 and mono_corr < 0.35:
        diagnostics.append(
            f"MONO PHASE RISK: Stereo correlation is {mono_corr}. In Unity 3D spatial audio (mono downmix), significant phase cancellation may occur."
        )
    if leading_silence_ms > 15.0 and not loop_enabled:
        diagnostics.append(
            f"LATENCY WARNING: {leading_silence_ms} ms of leading silence before attack. Trim start to keep gameplay response snappy."
        )
    if trailing_silence_ms > 250.0 and not loop_enabled:
        diagnostics.append(
            f"TAIL BLOAT: {trailing_silence_ms} ms of trailing silence wastes game memory. Trim tail or tighten reverb."
        )
    if crest_factor_db < 4.5 and active_duration_ms > 60.0 and not loop_enabled:
        diagnostics.append(
            f"OVER-COMPRESSED: Crest factor is {crest_factor_db} dB (sounds squashed). Back off limiter/compressor or boost Transient Shaper attack."
        )
    for rp in resonant_peaks:
        if rp["harsh"]:
            diagnostics.append(
                f"HARSH RESONANCE: Narrow peak at {rp['freq_hz']} Hz (+{rp['prominence_db']} dB above local spectrum). Consider a surgical Notch/Bell EQ cut (Q=5-8)."
            )
    if loop_seam and (loop_seam["amplitude_jump"] > 0.05 or loop_seam["edge_rms_diff_db"] > 3.0):
        diagnostics.append(
            f"LOOP SEAM CLICK: Amplitude jump={loop_seam['amplitude_jump']}, edge RMS diff={loop_seam['edge_rms_diff_db']} dB. Increase loop crossfade_ms."
        )
    if not diagnostics:
        diagnostics.append("CLEAN: No clipping, phase, resonance, or silence issues detected.")
    if is_tonal:
        partials = ", ".join(f"{p['freq_hz']:.0f} Hz" for p in resonant_peaks[:3])
        diagnostics.append(
            f"INFO: Tonal sound (partials at {partials}). Normal for metal, bells, UI, and drones; not a fault, only cut if it sounds wrong."
        )

    return {
        "sample_rate": sr,
        "channels": ch,
        "duration_ms": round(duration_ms, 2),
        "active_duration_ms": active_duration_ms,
        "leading_silence_ms": leading_silence_ms,
        "trailing_silence_ms": trailing_silence_ms,
        "peak_dbfs": peak_dbfs,
        "true_peak_dbtp": true_peak_dbtp,
        "rms_dbfs": rms_dbfs,
        "integrated_lufs": integrated_lufs,
        "short_term_max_lufs": short_term_max_lufs,
        "crest_factor_db": crest_factor_db,
        "dc_offset": dc_offset,
        "clip_sample_count": clip_count,
        "clip_timestamps_ms": clip_timestamps_ms,
        "mono_correlation": mono_corr,
        "spectral_centroid_hz": spectral_centroid_hz,
        "spectral_rolloff_hz": spectral_rolloff_hz,
        "spectral_flatness": spectral_flatness,
        "band_energy_db": band_energy_db,
        "resonant_peaks": resonant_peaks,
        "loop_seam": loop_seam,
        "diagnostics": diagnostics,
    }


def render_diagnostic_png(
    audio: np.ndarray,
    sr: int,
    metrics: dict[str, Any],
    output_path: str | Path,
    title: str = "AudioMaster Inspection",
) -> Path:
    """Render a 3-panel pro-audio visual diagnostic plot (Waveform, Spectrogram, LTAS + Attack Zoom)."""
    arr = ensure_2d(audio)
    mono = np.mean(arr, axis=0)
    n = len(mono)
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    plt.style.use("dark_background")
    fig = plt.figure(figsize=(12, 8.2), dpi=135, facecolor="#0d1117")
    gs = fig.add_gridspec(3, 2, height_ratios=[1.0, 1.35, 1.05], hspace=0.42, wspace=0.22)

    t_ms = np.arange(n) * (1000.0 / sr)
    dur_ms = max(1.0, (n / sr) * 1000.0)

    # Panel 1: Waveform + RMS envelope + Clipping markers
    ax_wave = fig.add_subplot(gs[0, :])
    ax_wave.set_facecolor("#161b22")
    step = max(1, n // 4000)
    ax_wave.plot(t_ms[::step], mono[::step], color="#38bdf8", linewidth=0.75, alpha=0.92, label="Waveform")
    # RMS envelope
    win = max(16, int(0.01 * sr))
    if n > win:
        kernel = np.ones(win) / win
        rms_env = np.sqrt(np.convolve(mono**2, kernel, mode="same"))
        ax_wave.plot(t_ms[::step], rms_env[::step], color="#fbbf24", linewidth=1.1, alpha=0.85, label="RMS Envelope")
        ax_wave.plot(t_ms[::step], -rms_env[::step], color="#fbbf24", linewidth=1.1, alpha=0.85)
    for ts in metrics.get("clip_timestamps_ms", []):
        ax_wave.axvline(ts, color="#ef4444", linestyle="--", linewidth=1.0, alpha=0.85)
    ax_wave.axhline(0.0, color="#334155", linewidth=0.6)
    ax_wave.set_ylim(-1.08, 1.08)
    ax_wave.set_xlim(0, dur_ms)
    ax_wave.set_ylabel("Amp", fontsize=9, color="#cbd5e1")
    ax_wave.set_xlabel("Time (ms)", fontsize=9, color="#cbd5e1")
    header = (
        f"{title}  |  Dur: {metrics['duration_ms']:.1f}ms  |  "
        f"LUFS: {metrics['integrated_lufs']:.1f}  |  TP: {metrics['true_peak_dbtp']:.1f} dBTP  |  "
        f"Crest: {metrics['crest_factor_db']:.1f} dB  |  MonoCorr: {metrics['mono_correlation']:.2f}"
    )
    ax_wave.set_title(header, fontsize=10, fontweight="bold", color="#f8fafc", pad=8)
    ax_wave.legend(loc="upper right", fontsize=8, framealpha=0.35)
    ax_wave.grid(color="#1e293b", linewidth=0.5)

    # Panel 2: High-Res Log-Frequency Spectrogram
    ax_spec = fig.add_subplot(gs[1, :])
    ax_spec.set_facecolor("#0f172a")
    nperseg = min(1024, max(128, 2 ** int(math.log2(max(128, n // 4)))))
    f_stft, t_stft, Zxx = signal.stft(mono, fs=sr, nperseg=nperseg, noverlap=int(nperseg * 0.75))
    spec_db = 20.0 * np.log10(np.abs(Zxx) + 1e-7)
    vmax = float(np.max(spec_db)) if spec_db.size else 0.0
    vmin = vmax - 80.0
    f_mask = f_stft >= 20.0
    if np.any(f_mask) and len(t_stft) > 1:
        pcm = ax_spec.pcolormesh(
            t_stft * 1000.0,
            f_stft[f_mask],
            spec_db[f_mask, :],
            shading="auto",
            cmap="inferno",
            vmin=vmin,
            vmax=vmax,
        )
        ax_spec.set_yscale("log")
        ax_spec.set_ylim(25, min(20000, sr * 0.49))
        ax_spec.set_yticks([50, 100, 250, 500, 1000, 2000, 4000, 8000, 16000])
        ax_spec.set_yticklabels(["50", "100", "250", "500", "1k", "2k", "4k", "8k", "16k"], fontsize=8)
        cbar = fig.colorbar(pcm, ax=ax_spec, pad=0.01, aspect=18)
        cbar.set_label("dB", fontsize=8, color="#cbd5e1")
        cbar.ax.tick_params(labelsize=7)
    ax_spec.set_ylabel("Freq (Hz)", fontsize=9, color="#cbd5e1")
    ax_spec.set_xlabel("Time (ms)", fontsize=9, color="#cbd5e1")
    ax_spec.set_title("Log-Frequency Spectrogram (25 Hz – 20 kHz)", fontsize=9.5, color="#e2e8f0")

    # Panel 3 Left: LTAS Spectrum + Resonant Peaks
    ax_ltas = fig.add_subplot(gs[2, 0])
    ax_ltas.set_facecolor("#161b22")
    n_w = min(4096, max(256, 2 ** int(math.log2(max(256, n)))))
    fw, psd = signal.welch(mono, fs=sr, nperseg=n_w, noverlap=n_w // 2)
    pdb = 10.0 * np.log10(np.maximum(psd, 1e-16))
    valid = fw >= 20.0
    ax_ltas.semilogx(fw[valid], pdb[valid], color="#a78bfa", linewidth=1.2)
    ax_ltas.fill_between(fw[valid], np.min(pdb[valid]), pdb[valid], color="#8b5cf6", alpha=0.22)
    for rp in metrics.get("resonant_peaks", [])[:3]:
        f_pk = rp["freq_hz"]
        idx = int(np.argmin(np.abs(fw - f_pk)))
        ax_ltas.scatter([fw[idx]], [pdb[idx]], color="#f43f5e", s=26, zorder=5)
        ax_ltas.annotate(
            f"{int(f_pk)}Hz (+{rp['prominence_db']:.1f}dB)",
            (fw[idx], pdb[idx]),
            textcoords="offset points",
            xytext=(4, 6),
            fontsize=7.5,
            color="#fda4af",
        )
    ax_ltas.set_xlim(25, min(20000, sr * 0.49))
    ax_ltas.set_title("Average Spectrum (LTAS) & Resonances", fontsize=9, color="#e2e8f0")
    ax_ltas.set_xlabel("Freq (Hz)", fontsize=8, color="#cbd5e1")
    ax_ltas.set_ylabel("Power (dB)", fontsize=8, color="#cbd5e1")
    ax_ltas.grid(color="#1e293b", linewidth=0.5, which="both")

    # Panel 3 Right: Attack Transient Zoom (First 120ms from active start)
    ax_att = fig.add_subplot(gs[2, 1])
    ax_att.set_facecolor("#161b22")
    lead_ms = max(0.0, metrics.get("leading_silence_ms", 0.0) - 5.0)
    zoom_end = min(dur_ms, lead_ms + 120.0)
    s_i = max(0, int(lead_ms * sr / 1000.0))
    e_i = min(n, max(s_i + 16, int(zoom_end * sr / 1000.0)))
    ax_att.plot(t_ms[s_i:e_i], mono[s_i:e_i], color="#34d399", linewidth=0.9)
    ax_att.axhline(0.0, color="#334155", linewidth=0.6)
    ax_att.set_xlim(lead_ms, max(lead_ms + 5.0, zoom_end))
    ax_att.set_ylim(-1.05, 1.05)
    ax_att.set_title(f"Attack Transient Zoom ({lead_ms:.0f}–{zoom_end:.0f} ms)", fontsize=9, color="#e2e8f0")
    ax_att.set_xlabel("Time (ms)", fontsize=8, color="#cbd5e1")
    ax_att.set_ylabel("Amp", fontsize=8, color="#cbd5e1")
    ax_att.grid(color="#1e293b", linewidth=0.5)

    fig.savefig(str(out), dpi=135, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
    return out


def compare_audio_ab(
    audio_a: np.ndarray,
    audio_b: np.ndarray,
    sr: int,
    label_a: str,
    label_b: str,
    output_png: str | Path,
) -> dict[str, Any]:
    """Compare two rendered audio versions quantitatively and visually."""
    m_a = analyze_audio(audio_a, sr)
    m_b = analyze_audio(audio_b, sr)

    band_deltas = {
        k: round(m_b["band_energy_db"][k] - m_a["band_energy_db"][k], 2)
        for k in m_a["band_energy_db"]
    }

    deltas = {
        "duration_ms": round(m_b["duration_ms"] - m_a["duration_ms"], 2),
        "integrated_lufs": round(m_b["integrated_lufs"] - m_a["integrated_lufs"], 2),
        "true_peak_dbtp": round(m_b["true_peak_dbtp"] - m_a["true_peak_dbtp"], 2),
        "crest_factor_db": round(m_b["crest_factor_db"] - m_a["crest_factor_db"], 2),
        "spectral_centroid_hz": round(m_b["spectral_centroid_hz"] - m_a["spectral_centroid_hz"], 1),
        "mono_correlation": round(m_b["mono_correlation"] - m_a["mono_correlation"], 3),
        "band_energy_db": band_deltas,
    }

    # Side-by-side comparison PNG
    out = Path(output_png)
    out.parent.mkdir(parents=True, exist_ok=True)
    plt.style.use("dark_background")
    fig, axes = plt.subplots(2, 2, figsize=(12, 6.2), dpi=130, facecolor="#0d1117")

    for col, (sig, lbl, met, color) in enumerate(
        [(audio_a, label_a, m_a, "#38bdf8"), (audio_b, label_b, m_b, "#34d399")]
    ):
        mono = np.mean(ensure_2d(sig), axis=0)
        n = len(mono)
        t_ms = np.arange(n) * (1000.0 / sr)
        step = max(1, n // 3000)

        ax_w = axes[0, col]
        ax_w.set_facecolor("#161b22")
        ax_w.plot(t_ms[::step], mono[::step], color=color, linewidth=0.8)
        ax_w.set_ylim(-1.05, 1.05)
        ax_w.set_title(
            f"{lbl} | {met['integrated_lufs']:.1f} LUFS | TP {met['true_peak_dbtp']:.1f} | Crest {met['crest_factor_db']:.1f} dB",
            fontsize=9,
            color="#f8fafc",
        )
        ax_w.grid(color="#1e293b", linewidth=0.5)

        ax_s = axes[1, col]
        ax_s.set_facecolor("#0f172a")
        nperseg = min(1024, max(128, 2 ** int(math.log2(max(128, n // 4)))))
        f_stft, t_stft, Zxx = signal.stft(mono, fs=sr, nperseg=nperseg, noverlap=int(nperseg * 0.75))
        spec_db = 20.0 * np.log10(np.abs(Zxx) + 1e-7)
        vmax = float(np.max(spec_db)) if spec_db.size else 0.0
        f_mask = f_stft >= 25.0
        if np.any(f_mask) and len(t_stft) > 1:
            ax_s.pcolormesh(t_stft * 1000.0, f_stft[f_mask], spec_db[f_mask, :], shading="auto", cmap="inferno", vmin=vmax - 75, vmax=vmax)
            ax_s.set_yscale("log")
            ax_s.set_ylim(25, min(20000, sr * 0.49))
        ax_s.set_xlabel("Time (ms)", fontsize=8)
        ax_s.set_ylabel("Freq (Hz)", fontsize=8)

    fig.suptitle(f"AudioMaster A/B Comparison: {label_a}  vs  {label_b}", fontsize=11, fontweight="bold", color="#f8fafc")
    fig.tight_layout()
    fig.savefig(str(out), dpi=130, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)

    return {
        "label_a": label_a,
        "label_b": label_b,
        "metrics_a": m_a,
        "metrics_b": m_b,
        "deltas_b_minus_a": deltas,
        "comparison_png": str(out.resolve()),
    }
