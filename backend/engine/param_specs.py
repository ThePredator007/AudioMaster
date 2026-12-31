"""Single source of truth for FX and synth parameter names, defaults, and ranges.

Used to reject misspelled or out-of-range parameters (the engine would silently ignore them) and
to document the parameters in the MCP tool descriptions.
"""

from __future__ import annotations

from dataclasses import dataclass
import difflib
import math
from typing import Any, Literal


@dataclass(frozen=True)
class Param:
    default: Any = None
    lo: float | None = None
    hi: float | None = None
    choices: tuple[str, ...] = ()
    kind: Literal["number", "choice", "text", "numbers", "bands"] = "number"
    alias_of: str | None = None  # accepted for compatibility, left out of the docs

    def describe(self) -> str:
        if self.kind == "choice":
            return "|".join(self.choices)
        if self.kind == "bands":
            return "[{type,freq_hz,gain_db,q}, ...]"
        if self.kind == "numbers":
            return f"list, default {self.default}"
        if self.kind == "text":
            return "file path"
        rng = f" [{self.lo:g}..{self.hi:g}]" if self.lo is not None and self.hi is not None else ""
        return ("" if self.default is None else f"{self.default:g}") + rng


def _choice(default: str | None, *choices: str) -> Param:
    return Param(default, choices=choices, kind="choice")


EQ_TYPES = ("bell", "notch", "high_pass", "low_pass", "low_shelf", "high_shelf")
EQ_TYPE_ALIASES = ("peak", "peaking", "bandstop", "highpass", "hp", "lowpass", "lp", "lowshelf", "highshelf")
PITCH_CURVES = ("exp", "linear", "fast_exp")

_MIX = {"lo": 0.0, "hi": 1.0}

EQ_BAND_SPEC: dict[str, Param] = {
    "type": _choice("bell", *EQ_TYPES),
    "freq_hz": Param(1000.0, 10.0, 24000.0),
    "gain_db": Param(0.0, -48.0, 48.0),
    "q": Param(1.4, 0.1, 30.0),
}

FX_PARAM_SPECS: dict[str, dict[str, Param]] = {
    "parametric_eq": {
        "bands": Param(kind="bands"),
        **EQ_BAND_SPEC,
        "filter_type": Param("bell", choices=EQ_TYPES, kind="choice", alias_of="type"),
    },
    "transient_shaper": {"attack_db": Param(0.0, -18, 18), "sustain_db": Param(0.0, -18, 18)},
    "compressor": {
        "threshold_db": Param(-18.0, -80, 0),
        "ratio": Param(4.0, 1, 100),
        "attack_ms": Param(5.0, 0.1, 500),
        "release_ms": Param(80.0, 5, 5000),
        "makeup_db": Param(0.0, -24, 36),
    },
    "multiband_comp": {
        "low_hz": Param(200.0, 40, 1000),
        "high_hz": Param(2800.0, 240, 20000),
        "low_threshold_db": Param(-16.0, -80, 0),
        "low_ratio": Param(3.5, 1, 100),
        "low_gain_db": Param(1.0, -24, 24),
        "mid_threshold_db": Param(-18.0, -80, 0),
        "mid_ratio": Param(3.0, 1, 100),
        "mid_gain_db": Param(0.5, -24, 24),
        "high_threshold_db": Param(-20.0, -80, 0),
        "high_ratio": Param(3.0, 1, 100),
        "high_gain_db": Param(0.5, -24, 24),
    },
    "limiter": {
        "ceiling_dbtp": Param(-1.0, -24, 0),
        "release_ms": Param(60.0, 5, 5000),
        "threshold_db": Param(-1.0, -24, 0, alias_of="ceiling_dbtp"),
    },
    "gate": {
        "threshold_db": Param(-45.0, -100, 0),
        "ratio": Param(10.0, 1, 100),
        "attack_ms": Param(2.0, 0.1, 500),
        "release_ms": Param(60.0, 5, 5000),
    },
    "distortion": {
        "mode": _choice("soft_clip", "soft_clip", "hard_clip", "tube", "wavefold", "bitcrush"),
        "drive_db": Param(12.0, 0, 48),
        "mix": Param(1.0, **_MIX),
        "bit_depth": Param(8.0, 2, 16),
        "downsample": Param(4, 1, 64),
    },
    "exciter": {"freq_hz": Param(3200.0, 800, 12000), "drive_db": Param(10.0, 0, 30), "mix": Param(0.35, **_MIX)},
    "sub_enhancer": {"freq_hz": Param(110.0, 40, 260), "mix": Param(0.45, 0, 1.5), "drive": Param(1.6, 1, 6)},
    "bitcrusher_lofi": {
        "bit_depth": Param(8.0, 2, 16),
        "sample_rate_hz": Param(11025.0, 1500, 192000),
        "bandpass_low_hz": Param(180.0, 0, 20000),
        "bandpass_high_hz": Param(5500.0, 20, 96000),
        "noise_floor_db": Param(-48.0, -120, 0),
        "mix": Param(1.0, **_MIX),
    },
    "pitch_shift": {"semitones": Param(0.0, -24, 24)},
    "formant_shift": {"semitones": Param(-4.0, -12, 12)},
    "time_stretch": {"rate": Param(1.0, 0.25, 4)},
    "reverb": {
        "room_size": Param(0.45, **_MIX),
        "damping": Param(0.5, **_MIX),
        "wet_level": Param(0.28, **_MIX),
        "dry_level": Param(0.85, **_MIX),
        "width": Param(1.0, **_MIX),
        "tail_pad_s": Param(0.8, 0, 4),
    },
    "convolution": {
        "preset": _choice("small_room", "small_room", "metal_hall", "cave", "outdoor_slap", "plate"),
        "ir_path": Param(kind="text"),
        "mix": Param(0.35, **_MIX),
        "pre_delay_ms": Param(0.0, 0, 200),
    },
    "delay": {"delay_ms": Param(120.0, 5, 2000), "feedback": Param(0.3, 0, 0.92), "mix": Param(0.3, **_MIX)},
    "chorus": {
        "rate_hz": Param(1.5, 0.01, 100),
        "depth": Param(0.25, **_MIX),
        "centre_delay_ms": Param(7.0, 1, 100),
        "feedback": Param(0.0, -0.95, 0.95),
        "mix": Param(0.4, **_MIX),
    },
    "phaser": {
        "rate_hz": Param(1.0, 0.01, 100),
        "depth": Param(0.5, **_MIX),
        "centre_frequency_hz": Param(1300.0, 20, 20000),
        "feedback": Param(0.2, -0.95, 0.95),
        "mix": Param(0.5, **_MIX),
    },
    "ring_mod": {"freq_hz": Param(180.0, 5, 8000), "mix": Param(0.6, **_MIX)},
    "auto_pan": {"rate_hz": Param(2.0, 0.05, 30), "depth": Param(0.7, **_MIX), "phase_deg": Param(0.0, -360, 360)},
    "spectral_denoise": {"reduction_db": Param(14.0, 0, 40), "sensitivity": Param(1.5, 0.5, 5)},
    "dc_remove": {"freq_hz": Param(18.0, 5, 60)},
    "stereo_width": {"width": Param(1.0, 0, 2.5)},
    "stereo_haas": {
        "delay_ms": Param(12.0, 1, 35),
        "mix": Param(0.6, **_MIX),
        "mono_below_hz": Param(160.0, 20, 600),
    },
    "normalize": {
        "mode": _choice("peak", "peak", "lufs"),
        "target_db": Param(-1.0, -60, 0),
        "target_lufs": Param(-14.0, -60, 0),
        "ceiling_dbtp": Param(-1.0, -24, 0),
    },
}


def _hz(default: float | None) -> Param:
    return Param(default, 1, 24000)


def _adsr(attack: float, decay: float, sustain: float | None, release: float) -> dict[str, Param]:
    env = {
        "attack_ms": Param(attack, 0, 60000),
        "decay_ms": Param(decay, 0, 60000),
        "release_ms": Param(release, 0, 60000),
    }
    if sustain is not None:
        env["sustain"] = Param(sustain, **_MIX)
    return env


SYNTH_PARAM_SPECS: dict[str, dict[str, Param]] = {
    "osc": {
        "waveform": _choice("sine", "sine", "triangle", "saw", "square", "pulse25"),
        "start_hz": _hz(440.0),
        "end_hz": _hz(None),
        "pitch_curve": _choice("exp", *PITCH_CURVES),
        "voices": Param(1, 1, 7),
        "detune_cents": Param(0.0, -2400, 2400),
        "stereo_spread": Param(0.3, **_MIX),
        **_adsr(4.0, 160.0, 0.0, 80.0),
    },
    "fm": {
        "carrier_hz": _hz(520.0),
        "carrier_end_hz": _hz(None),
        "pitch_curve": _choice("exp", *PITCH_CURVES),
        "mod_ratio": Param(2.756, 0, 32),
        "mod_index": Param(5.5, 0, 100),
        "mod_decay_ms": Param(180.0, 0, 60000),
        **_adsr(1.5, 260.0, 0.0, 120.0),
    },
    "noise": {
        "color": _choice("white", "white", "pink", "brown", "crackle"),
        "density": Param(0.015, 0.0005, 0.25),
        "stereo_width": Param(0.35, **_MIX),
        "filter_type": _choice("bandpass", "bandpass", *EQ_TYPES, "none"),
        "cutoff_start_hz": _hz(1200.0),
        "cutoff_end_hz": _hz(None),
        "filter_curve": _choice("exp", *PITCH_CURVES),
        "q": Param(1.5, 0.2, 16),
        **_adsr(12.0, 250.0, 0.0, 120.0),
    },
    "sub_impact": {
        "start_hz": _hz(160.0),
        "end_hz": _hz(36.0),
        "click_level": Param(0.35, **_MIX),
        "drive": Param(1.8, 1, 10),
        **_adsr(1.0, 220.0, None, 90.0),
    },
    "modal": {
        "base_hz": _hz(380.0),
        "material": _choice("metal", "metal", "wood", "glass", "stone"),
        "decay_ms": Param(350.0, 0, 60000),
        "brightness": Param(0.7, 0.1, 1.5),
    },
    "karplus": {"freq_hz": Param(220.0, 40, 4000), "damping": Param(0.994, 0.9, 0.9995)},
    "granular_impact": {
        "grain_count": Param(28, 3, 180),
        "min_freq_hz": _hz(450.0),
        "max_freq_hz": _hz(4800.0),
        "grain_ms": Param(14.0, 2, 120),
        "spread_ms": Param(90.0, 5, 4000),
        "q": Param(2.2, 0.5, 12),
        "tonality": Param(0.15, **_MIX),
        "stereo_width": Param(0.3, **_MIX),
    },
    "drone_pad": {
        "root_hz": Param(65.0, 25, 1000),
        "harmonics": Param((1.0, 1.5, 2.0, 3.01, 4.98), kind="numbers"),
        "lfo_hz": Param(0.35, 0.05, 8),
        "lfo_depth": Param(0.35, **_MIX),
        "noise_mix": Param(0.18, **_MIX),
        "stereo_spread": Param(0.35, **_MIX),
    },
}


def reject_unknown_keys(given: Any, allowed: Any, what: str) -> None:
    """Raise a ValueError naming every key that is not allowed, with a closest-match hint."""
    allowed = list(allowed)
    unknown = [str(k) for k in given if k not in allowed]
    if not unknown:
        return
    hints = []
    for key in unknown:
        near = difflib.get_close_matches(key, allowed, n=1, cutoff=0.5) or [a for a in allowed if key in a or a in key][:1]
        hints.append(f"'{key}'" + (f" (did you mean '{near[0]}'?)" if near else ""))
    raise ValueError(f"Unknown {what}: {', '.join(hints)}. Valid: {', '.join(allowed)}")


def _number(value: Any, where: str) -> float:
    if isinstance(value, str):
        try:
            value = float(value)
        except ValueError:
            pass
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{where} must be a finite number, got {value!r}")
    return value


def _check(value: Any, spec: Param, where: str) -> Any:
    if spec.kind == "choice":
        name = str(value).lower()
        accepted = spec.choices + (EQ_TYPE_ALIASES if "low_shelf" in spec.choices else ())
        if name not in accepted:
            raise ValueError(f"{where} must be one of {', '.join(spec.choices)}; got {value!r}")
        return name
    if spec.kind == "text":
        if value is not None and not isinstance(value, str):
            raise ValueError(f"{where} must be text, got {value!r}")
        return value
    if spec.kind == "numbers":
        if not isinstance(value, (list, tuple)) or not value:
            raise ValueError(f"{where} must be a non-empty list of numbers, got {value!r}")
        return [_number(v, where) for v in value]
    if spec.kind == "bands":
        if not isinstance(value, (list, tuple)) or not all(isinstance(b, dict) for b in value):
            raise ValueError(f"{where} must be a list like [{{'type': 'bell', 'freq_hz': 1000, 'gain_db': -3, 'q': 1.4}}]")
        return [_validate(b, EQ_BAND_SPEC, f"{where}[{i}]") for i, b in enumerate(value)]
    num = _number(value, where)
    if (spec.lo is not None and num < spec.lo) or (spec.hi is not None and num > spec.hi):
        raise ValueError(f"{where} must be between {spec.lo:g} and {spec.hi:g}, got {num:g}")
    return num


def _validate(params: dict[str, Any], specs: dict[str, Param], what: str) -> dict[str, Any]:
    if not isinstance(params, dict):
        raise ValueError(f"{what} params must be an object, got {params!r}")
    reject_unknown_keys(params, specs, f"{what} parameter")
    return {k: _check(v, specs[k], f"{what}.{k}") for k, v in params.items()}


def validate_fx_params(fx_type: str, params: dict[str, Any] | None) -> dict[str, Any]:
    if fx_type not in FX_PARAM_SPECS:
        raise ValueError(f"Unknown effect '{fx_type}'. Valid: {', '.join(FX_PARAM_SPECS)}")
    return _validate(params or {}, FX_PARAM_SPECS[fx_type], fx_type)


def validate_synth_params(engine: str, params: dict[str, Any] | None) -> dict[str, Any]:
    if engine not in SYNTH_PARAM_SPECS:
        raise ValueError(f"Unknown synth engine '{engine}'. Valid: {', '.join(SYNTH_PARAM_SPECS)}")
    return _validate(params or {}, SYNTH_PARAM_SPECS[engine], engine)


def describe_specs(specs: dict[str, dict[str, Param]]) -> str:
    """One line per effect/engine: `name: param=default [lo..hi], ...`."""
    return "\n".join(
        f"- {name}: " + ", ".join(f"{k}={p.describe()}" for k, p in params.items() if p.alias_of is None)
        for name, params in specs.items()
    )
