"""Non-destructive project schema for AudioMaster."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Any, Literal, Union
import uuid

from pydantic import BaseModel as PydanticBaseModel, ConfigDict, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def short_id(prefix: str = "") -> str:
    uid = uuid.uuid4().hex[:8]
    return f"{prefix}_{uid}" if prefix else uid


class BaseModel(PydanticBaseModel):
    """Checks edits as strictly as construction, so a project can never hold an unloadable value."""

    model_config = ConfigDict(validate_assignment=True, allow_inf_nan=False)


CurveType = Literal["linear", "exp", "log", "scurve"]

LayerRole = Literal[
    "transient",
    "body",
    "tail",
    "sweetener",
    "ambience",
    "ui",
    "custom",
]

EffectType = Literal[
    "parametric_eq",
    "transient_shaper",
    "compressor",
    "multiband_comp",
    "limiter",
    "gate",
    "distortion",
    "exciter",
    "sub_enhancer",
    "bitcrusher_lofi",
    "pitch_shift",
    "formant_shift",
    "time_stretch",
    "reverb",
    "convolution",
    "delay",
    "chorus",
    "phaser",
    "ring_mod",
    "auto_pan",
    "spectral_denoise",
    "dc_remove",
    "stereo_width",
    "stereo_haas",
    "normalize",
]

SynthEngineType = Literal[
    "osc",
    "fm",
    "noise",
    "sub_impact",
    "modal",
    "karplus",
    "granular_impact",
    "drone_pad",
]


class EffectNode(BaseModel):
    id: str = Field(default_factory=lambda: short_id("fx"))
    type: EffectType
    name: str | None = None
    enabled: bool = True
    params: dict[str, Any] = Field(default_factory=dict)


class AutomationPoint(BaseModel):
    time_ms: float = Field(ge=0.0)
    value: float
    curve: CurveType = "linear"


class LayerEnvelope(BaseModel):
    fade_in_ms: float = Field(default=0.0, ge=0.0)
    fade_in_curve: CurveType = "linear"
    fade_out_ms: float = Field(default=0.0, ge=0.0)
    fade_out_curve: CurveType = "linear"


class LayerAutomation(BaseModel):
    volume_db: list[AutomationPoint] = Field(default_factory=list)
    pitch_semitones: list[AutomationPoint] = Field(default_factory=list)
    filter_cutoff_hz: list[AutomationPoint] = Field(default_factory=list)
    filter_q: float = Field(default=1.0, ge=0.1, le=20.0)
    filter_type: Literal["lowpass", "highpass", "bandpass"] = "lowpass"


class SampleSource(BaseModel):
    kind: Literal["sample"] = "sample"
    asset_path: str
    trim_start_ms: float = Field(default=0.0, ge=0.0)
    trim_end_ms: float | None = Field(default=None, ge=0.0)
    zero_crossing_snap: bool = True
    reverse: bool = False
    playback_rate: float = Field(default=1.0, gt=0.1, le=8.0)
    # Other recordings of the same sound; variations play these instead of re-pitching one file
    takes: list[str] = Field(default_factory=list)


class SynthSource(BaseModel):
    kind: Literal["synth"] = "synth"
    engine: SynthEngineType = "osc"
    duration_ms: float = Field(default=400.0, gt=1.0, le=60000.0)
    seed: int = 42
    params: dict[str, Any] = Field(default_factory=dict)


class ExternalAISource(BaseModel):
    kind: Literal["external_ai"] = "external_ai"
    provider: str = "elevenlabs"
    prompt: str = ""
    asset_path: str
    trim_start_ms: float = Field(default=0.0, ge=0.0)
    trim_end_ms: float | None = Field(default=None, ge=0.0)
    zero_crossing_snap: bool = True
    reverse: bool = False
    playback_rate: float = Field(default=1.0, gt=0.1, le=8.0)


LayerSource = Annotated[
    Union[SampleSource, SynthSource, ExternalAISource],
    Field(discriminator="kind"),
]


class Layer(BaseModel):
    id: str = Field(default_factory=lambda: short_id("lyr"))
    name: str
    role: LayerRole = "custom"
    source: LayerSource
    offset_ms: float = Field(default=0.0, ge=0.0)
    gain_db: float = Field(default=0.0, ge=-60.0, le=24.0)
    pan: float = Field(default=0.0, ge=-1.0, le=1.0)
    mute: bool = False
    solo: bool = False
    phase_invert: bool = False
    envelope: LayerEnvelope = Field(default_factory=LayerEnvelope)
    automation: LayerAutomation = Field(default_factory=LayerAutomation)
    fx_chain: list[EffectNode] = Field(default_factory=list)


class LoopConfig(BaseModel):
    enabled: bool = False
    crossfade_ms: float = Field(default=150.0, ge=5.0, le=5000.0)
    target_duration_ms: float | None = Field(default=None, ge=50.0)


class MasterBus(BaseModel):
    gain_db: float = Field(default=0.0, ge=-48.0, le=24.0)
    fx_chain: list[EffectNode] = Field(default_factory=list)
    target_lufs: float | None = None
    ceiling_dbtp: float = Field(default=-1.0, ge=-12.0, le=0.0)


class ProjectSnapshot(BaseModel):
    name: str
    created_at: str = Field(default_factory=utc_now_iso)
    note: str = ""
    state: dict[str, Any]


class ActivityEntry(BaseModel):
    id: str = Field(default_factory=lambda: short_id("act"))
    timestamp: str = Field(default_factory=utc_now_iso)
    actor: Literal["user", "ai", "system"] = "user"
    action: str
    details: str = ""


class Project(BaseModel):
    id: str = Field(default_factory=lambda: short_id("proj"))
    name: str = "Untitled SFX"
    description: str = ""
    sample_rate: int = Field(default=48000, ge=8000, le=192000)
    channels: Literal[1, 2] = 2
    layers: list[Layer] = Field(default_factory=list)
    master_bus: MasterBus = Field(default_factory=MasterBus)
    loop_config: LoopConfig = Field(default_factory=LoopConfig)
    snapshots: dict[str, ProjectSnapshot] = Field(default_factory=dict)
    updated_at: str = Field(default_factory=utc_now_iso)

    def core_state_dict(self) -> dict[str, Any]:
        """Serializable state excluding snapshots (used for undo/redo & A/B snapshots)."""
        data = self.model_dump(mode="json")
        data.pop("snapshots", None)
        return data

    def apply_core_state(self, state: dict[str, Any]) -> None:
        """Restore core project fields while preserving saved snapshots."""
        preserved_snapshots = self.snapshots
        restored = Project.model_validate({**state, "snapshots": {}})
        self.id = restored.id
        self.name = restored.name
        self.description = restored.description
        self.sample_rate = restored.sample_rate
        self.channels = restored.channels
        self.layers = restored.layers
        self.master_bus = restored.master_bus
        self.loop_config = restored.loop_config
        self.snapshots = preserved_snapshots
        self.updated_at = utc_now_iso()
