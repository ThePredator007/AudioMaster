"""22 editable multi-layer Game SFX starter templates (non-destructive project graphs)."""

from __future__ import annotations

from backend.models.project import (
    EffectNode,
    Layer,
    LayerEnvelope,
    LoopConfig,
    MasterBus,
    Project,
    SynthSource,
)


def _impact_punch() -> Project:
    return Project(
        name="Impact Punch",
        description="Heavy melee/body impact: sub punch + meaty transient + air burst",
        layers=[
            Layer(
                name="Sub Thump",
                role="transient",
                source=SynthSource(
                    engine="sub_impact",
                    duration_ms=260,
                    seed=101,
                    params={"start_hz": 175, "end_hz": 38, "decay_ms": 160, "click_level": 0.45, "drive": 2.4},
                ),
                gain_db=-1.0,
                fx_chain=[
                    EffectNode(type="transient_shaper", params={"attack_db": 4.5, "sustain_db": -2.0}),
                ],
            ),
            Layer(
                name="Body Smack",
                role="body",
                offset_ms=3.0,
                source=SynthSource(
                    engine="noise",
                    duration_ms=145,
                    seed=102,
                    params={
                        "color": "pink",
                        "stereo_width": 0.25,
                        "filter_type": "bandpass",
                        "cutoff_start_hz": 1600,
                        "cutoff_end_hz": 300,
                        "q": 1.1,
                        "attack_ms": 1.0,
                        "decay_ms": 80,
                    },
                ),
                gain_db=-2.0,
                fx_chain=[
                    EffectNode(type="distortion", params={"mode": "tube", "drive_db": 8.0, "mix": 0.55}),
                ],
            ),
            Layer(
                name="Air Tail",
                role="tail",
                offset_ms=12.0,
                source=SynthSource(
                    engine="noise",
                    duration_ms=240,
                    seed=103,
                    params={
                        "color": "brown",
                        "stereo_width": 0.3,
                        "filter_type": "low_pass",
                        "cutoff_start_hz": 850,
                        "cutoff_end_hz": 180,
                        "attack_ms": 6.0,
                        "decay_ms": 160,
                    },
                ),
                gain_db=-7.5,
            ),
        ],
        master_bus=MasterBus(
            fx_chain=[
                EffectNode(type="compressor", params={"threshold_db": -14, "ratio": 3.5, "attack_ms": 3, "release_ms": 60, "makeup_db": 1.5}),
                EffectNode(type="limiter", params={"ceiling_dbtp": -1.0}),
            ]
        ),
    )


def _sword_slash() -> Project:
    return Project(
        name="Sword Slash",
        description="Sharp steel slash: air whoosh + metallic ring + crisp edge shimmer",
        layers=[
            Layer(
                name="Air Whoosh",
                role="body",
                offset_ms=0.0,
                source=SynthSource(
                    engine="noise",
                    duration_ms=340,
                    seed=201,
                    params={
                        "color": "pink",
                        "stereo_width": 0.3,
                        "filter_type": "bandpass",
                        "cutoff_start_hz": 450,
                        "cutoff_end_hz": 3600,
                        "q": 2.0,
                        "attack_ms": 50,
                        "decay_ms": 180,
                    },
                ),
                gain_db=-1.5,
                envelope=LayerEnvelope(fade_out_ms=60, fade_out_curve="exp"),
            ),
            Layer(
                name="Steel Shing",
                role="transient",
                offset_ms=38.0,
                source=SynthSource(
                    engine="fm",
                    duration_ms=380,
                    seed=202,
                    params={
                        "carrier_hz": 1480,
                        "carrier_end_hz": 920,
                        "mod_ratio": 2.756,
                        "mod_index": 6.5,
                        "mod_decay_ms": 130,
                        "attack_ms": 2.0,
                        "decay_ms": 250,
                    },
                ),
                gain_db=-5.0,
                fx_chain=[
                    EffectNode(
                        type="parametric_eq",
                        params={
                            "bands": [
                                {"type": "high_pass", "freq_hz": 420, "q": 0.707},
                                {"type": "high_shelf", "freq_hz": 5500, "gain_db": 2.5, "q": 0.7},
                            ]
                        },
                    )
                ],
            ),
            Layer(
                name="Blade Modal Ring",
                role="sweetener",
                offset_ms=44.0,
                source=SynthSource(
                    engine="modal",
                    duration_ms=420,
                    seed=203,
                    params={"base_hz": 780, "material": "metal", "decay_ms": 230, "brightness": 1.05},
                ),
                gain_db=-10.0,
            ),
        ],
        master_bus=MasterBus(
            fx_chain=[
                EffectNode(type="reverb", params={"room_size": 0.25, "wet_level": 0.14, "dry_level": 0.92, "tail_pad_s": 0.25}),
                EffectNode(type="limiter", params={"ceiling_dbtp": -1.0}),
            ]
        ),
    )


def _gunshot() -> Project:
    return Project(
        name="Gunshot Layered",
        description="Mono-safe tactical firearm shot: bolt click + supersonic crack + chest punch + outdoor slap",
        layers=[
            Layer(
                name="Bolt Transient",
                role="transient",
                offset_ms=0.0,
                source=SynthSource(
                    engine="granular_impact",
                    duration_ms=60,
                    seed=301,
                    params={"grain_count": 14, "min_freq_hz": 1400, "max_freq_hz": 6500, "grain_ms": 9, "spread_ms": 18, "tonality": 0.3, "stereo_width": 0.15},
                ),
                gain_db=-4.0,
            ),
            Layer(
                name="Supersonic Crack",
                role="transient",
                offset_ms=1.5,
                source=SynthSource(
                    engine="noise",
                    duration_ms=130,
                    seed=302,
                    params={
                        "color": "white",
                        "stereo_width": 0.15,
                        "filter_type": "high_pass",
                        "cutoff_start_hz": 950,
                        "cutoff_end_hz": 550,
                        "attack_ms": 0.5,
                        "decay_ms": 60,
                    },
                ),
                gain_db=0.0,
                fx_chain=[
                    EffectNode(type="transient_shaper", params={"attack_db": 5.5, "sustain_db": -3.0}),
                    EffectNode(type="distortion", params={"mode": "hard_clip", "drive_db": 9.0, "mix": 0.45}),
                ],
            ),
            Layer(
                name="Chest Punch",
                role="body",
                offset_ms=1.0,
                source=SynthSource(
                    engine="sub_impact",
                    duration_ms=190,
                    seed=303,
                    params={"start_hz": 210, "end_hz": 46, "decay_ms": 105, "click_level": 0.5, "drive": 3.0},
                ),
                gain_db=-0.5,
            ),
            Layer(
                name="Outdoor Blast Tail",
                role="tail",
                offset_ms=15.0,
                source=SynthSource(
                    engine="noise",
                    duration_ms=480,
                    seed=304,
                    params={
                        "color": "pink",
                        "stereo_width": 0.35,
                        "filter_type": "low_pass",
                        "cutoff_start_hz": 2400,
                        "cutoff_end_hz": 260,
                        "attack_ms": 4.0,
                        "decay_ms": 340,
                    },
                ),
                gain_db=-6.0,
                fx_chain=[
                    EffectNode(type="convolution", params={"preset": "outdoor_slap", "mix": 0.35}),
                ],
            ),
        ],
        master_bus=MasterBus(
            fx_chain=[
                EffectNode(type="multiband_comp", params={"low_gain_db": 1.5, "mid_gain_db": 0.5}),
                EffectNode(type="limiter", params={"ceiling_dbtp": -1.0}),
            ]
        ),
    )


def _footstep_stone() -> Project:
    return Project(
        name="Footstep Stone",
        description="Realistic gritty boot-on-stone step using granular foley + damped heel weight",
        layers=[
            Layer(
                name="Stone Grit Grains",
                role="transient",
                source=SynthSource(
                    engine="granular_impact",
                    duration_ms=125,
                    seed=401,
                    params={"grain_count": 38, "min_freq_hz": 480, "max_freq_hz": 5200, "grain_ms": 11, "spread_ms": 62, "q": 1.4, "tonality": 0.04, "stereo_width": 0.12},
                ),
                gain_db=-1.0,
            ),
            Layer(
                name="Heel Thud",
                role="body",
                offset_ms=1.0,
                source=SynthSource(
                    engine="sub_impact",
                    duration_ms=95,
                    seed=402,
                    params={"start_hz": 145, "end_hz": 58, "decay_ms": 50, "click_level": 0.25, "drive": 1.4},
                ),
                gain_db=-4.5,
            ),
            Layer(
                name="Sole Scuff",
                role="sweetener",
                offset_ms=14.0,
                source=SynthSource(
                    engine="noise",
                    duration_ms=95,
                    seed=403,
                    params={
                        "color": "pink",
                        "stereo_width": 0.1,
                        "filter_type": "bandpass",
                        "cutoff_start_hz": 2400,
                        "cutoff_end_hz": 1200,
                        "q": 1.0,
                        "attack_ms": 3.0,
                        "decay_ms": 55,
                    },
                ),
                gain_db=-8.5,
            ),
        ],
        master_bus=MasterBus(
            fx_chain=[
                EffectNode(type="parametric_eq", params={"bands": [{"type": "high_pass", "freq_hz": 65, "q": 0.707}]}),
                EffectNode(type="limiter", params={"ceiling_dbtp": -1.0}),
            ]
        ),
    )


def _footstep_wood() -> Project:
    return Project(
        name="Footstep Wood",
        description="Hollow wooden floorboard step: damped wood knock + granular scuff",
        layers=[
            Layer(
                name="Wood Knock",
                role="transient",
                source=SynthSource(
                    engine="modal",
                    duration_ms=115,
                    seed=411,
                    params={"base_hz": 185, "material": "wood", "decay_ms": 55, "brightness": 0.55},
                ),
                gain_db=-2.0,
            ),
            Layer(
                name="Hollow Floor Thump",
                role="body",
                offset_ms=2.0,
                source=SynthSource(
                    engine="sub_impact",
                    duration_ms=110,
                    seed=412,
                    params={"start_hz": 135, "end_hz": 66, "decay_ms": 68, "click_level": 0.15, "drive": 1.2},
                ),
                gain_db=-4.0,
            ),
            Layer(
                name="Sole Grit",
                role="sweetener",
                offset_ms=8.0,
                source=SynthSource(
                    engine="granular_impact",
                    duration_ms=90,
                    seed=413,
                    params={"grain_count": 20, "min_freq_hz": 700, "max_freq_hz": 3200, "grain_ms": 10, "spread_ms": 50, "tonality": 0.05, "stereo_width": 0.1},
                ),
                gain_db=-9.5,
            ),
        ],
        master_bus=MasterBus(fx_chain=[EffectNode(type="limiter", params={"ceiling_dbtp": -1.0})]),
    )


def _ui_click() -> Project:
    return Project(
        name="UI Tactile Click",
        description="Clean crisp interface click for buttons and menus",
        layers=[
            Layer(
                name="Tactile Snap",
                role="ui",
                source=SynthSource(
                    engine="osc",
                    duration_ms=42,
                    seed=501,
                    params={"waveform": "sine", "start_hz": 1850, "end_hz": 620, "pitch_curve": "fast_exp", "attack_ms": 0.5, "decay_ms": 22},
                ),
                gain_db=-2.0,
            ),
            Layer(
                name="Micro Tick",
                role="transient",
                source=SynthSource(
                    engine="modal",
                    duration_ms=30,
                    seed=502,
                    params={"base_hz": 2400, "material": "glass", "decay_ms": 18, "brightness": 1.0},
                ),
                gain_db=-8.0,
            ),
        ],
        master_bus=MasterBus(gain_db=2.5, fx_chain=[EffectNode(type="limiter", params={"ceiling_dbtp": -1.0})]),
    )


def _ui_confirm() -> Project:
    return Project(
        name="UI Confirm Chime",
        description="Positive two-note harmonic confirmation chime",
        layers=[
            Layer(
                name="Note 1 (C6)",
                role="ui",
                offset_ms=0.0,
                source=SynthSource(
                    engine="osc",
                    duration_ms=220,
                    seed=511,
                    params={"waveform": "triangle", "start_hz": 1046.5, "end_hz": 1046.5, "voices": 2, "detune_cents": 5, "attack_ms": 3, "decay_ms": 180},
                ),
                gain_db=-4.0,
            ),
            Layer(
                name="Note 2 (G6)",
                role="ui",
                offset_ms=72.0,
                source=SynthSource(
                    engine="osc",
                    duration_ms=340,
                    seed=512,
                    params={"waveform": "sine", "start_hz": 1567.98, "end_hz": 1567.98, "voices": 3, "detune_cents": 7, "attack_ms": 3, "decay_ms": 260},
                ),
                gain_db=-2.5,
            ),
            Layer(
                name="Glass Sparkle",
                role="sweetener",
                offset_ms=72.0,
                source=SynthSource(
                    engine="modal",
                    duration_ms=300,
                    seed=513,
                    params={"base_hz": 3136, "material": "glass", "decay_ms": 190, "brightness": 0.9},
                ),
                gain_db=-12.0,
            ),
        ],
        master_bus=MasterBus(
            fx_chain=[
                EffectNode(type="reverb", params={"room_size": 0.3, "wet_level": 0.16, "dry_level": 0.9, "tail_pad_s": 0.3}),
                EffectNode(type="limiter", params={"ceiling_dbtp": -1.0}),
            ]
        ),
    )


def _ui_error() -> Project:
    return Project(
        name="UI Error Buzz",
        description="Subtle downward muted error buzz",
        layers=[
            Layer(
                name="Buzz Pulse 1",
                role="ui",
                offset_ms=0.0,
                source=SynthSource(
                    engine="osc",
                    duration_ms=110,
                    seed=521,
                    params={"waveform": "saw", "start_hz": 220, "end_hz": 185, "attack_ms": 2, "decay_ms": 85},
                ),
                gain_db=-5.0,
                fx_chain=[EffectNode(type="parametric_eq", params={"bands": [{"type": "low_pass", "freq_hz": 900, "q": 0.9}]})],
            ),
            Layer(
                name="Buzz Pulse 2",
                role="ui",
                offset_ms=115.0,
                source=SynthSource(
                    engine="osc",
                    duration_ms=160,
                    seed=522,
                    params={"waveform": "saw", "start_hz": 165, "end_hz": 130, "attack_ms": 2, "decay_ms": 125},
                ),
                gain_db=-4.0,
                fx_chain=[EffectNode(type="parametric_eq", params={"bands": [{"type": "low_pass", "freq_hz": 750, "q": 0.9}]})],
            ),
        ],
        master_bus=MasterBus(gain_db=5.5, fx_chain=[EffectNode(type="limiter", params={"ceiling_dbtp": -1.0})]),
    )


def _laser_zap() -> Project:
    return Project(
        name="Sci-Fi Laser Zap",
        description="High-energy plasma/laser discharge with resonant sweep and FM edge",
        layers=[
            Layer(
                name="Core Pitch Zap",
                role="body",
                source=SynthSource(
                    engine="osc",
                    duration_ms=260,
                    seed=601,
                    params={"waveform": "saw", "start_hz": 2600, "end_hz": 120, "pitch_curve": "fast_exp", "voices": 2, "detune_cents": 12, "attack_ms": 1.5, "decay_ms": 190},
                ),
                gain_db=-2.0,
                fx_chain=[EffectNode(type="phaser", params={"rate_hz": 4.0, "depth": 0.6, "mix": 0.4})],
            ),
            Layer(
                name="Plasma FM Bite",
                role="transient",
                source=SynthSource(
                    engine="fm",
                    duration_ms=180,
                    seed=602,
                    params={"carrier_hz": 1900, "carrier_end_hz": 240, "mod_ratio": 1.5, "mod_index": 8.0, "mod_decay_ms": 95, "attack_ms": 1.0, "decay_ms": 140},
                ),
                gain_db=-4.5,
            ),
            Layer(
                name="Sub Kick",
                role="transient",
                source=SynthSource(
                    engine="sub_impact",
                    duration_ms=140,
                    seed=603,
                    params={"start_hz": 150, "end_hz": 42, "decay_ms": 90, "click_level": 0.3, "drive": 1.8},
                ),
                gain_db=-5.0,
            ),
        ],
        master_bus=MasterBus(
            fx_chain=[
                EffectNode(type="delay", params={"delay_ms": 55, "feedback": 0.22, "mix": 0.16}),
                EffectNode(type="limiter", params={"ceiling_dbtp": -1.0}),
            ]
        ),
    )


def _explosion() -> Project:
    return Project(
        name="Explosion Heavy",
        description="Cinematic game explosion: sub shockwave + crack + roaring fire rumble + granular debris",
        layers=[
            Layer(
                name="Shockwave Sub",
                role="transient",
                source=SynthSource(
                    engine="sub_impact",
                    duration_ms=720,
                    seed=701,
                    params={"start_hz": 140, "end_hz": 26, "decay_ms": 480, "click_level": 0.65, "drive": 3.5},
                ),
                gain_db=0.0,
            ),
            Layer(
                name="Fire Roar",
                role="body",
                offset_ms=6.0,
                source=SynthSource(
                    engine="noise",
                    duration_ms=1150,
                    seed=702,
                    params={
                        "color": "brown",
                        "stereo_width": 0.3,
                        "filter_type": "low_pass",
                        "cutoff_start_hz": 3200,
                        "cutoff_end_hz": 180,
                        "attack_ms": 4.0,
                        "decay_ms": 880,
                    },
                ),
                gain_db=-1.0,
                fx_chain=[EffectNode(type="distortion", params={"mode": "tube", "drive_db": 12.0, "mix": 0.65})],
            ),
            Layer(
                name="Debris Shower",
                role="tail",
                offset_ms=30.0,
                source=SynthSource(
                    engine="granular_impact",
                    duration_ms=1050,
                    seed=703,
                    params={"grain_count": 65, "min_freq_hz": 350, "max_freq_hz": 4500, "grain_ms": 18, "spread_ms": 780, "tonality": 0.08, "stereo_width": 0.45},
                ),
                gain_db=-7.5,
            ),
        ],
        master_bus=MasterBus(
            fx_chain=[
                EffectNode(type="multiband_comp", params={"low_gain_db": 1.5}),
                EffectNode(type="limiter", params={"ceiling_dbtp": -1.0}),
            ]
        ),
    )


def _magic_cast() -> Project:
    return Project(
        name="Magic Spell Cast",
        description="Arcane spell cast: shimmer sweep + zero-DC plucked chime + airy whoosh",
        layers=[
            Layer(
                name="Arcane Pluck",
                role="transient",
                offset_ms=25.0,
                source=SynthSource(
                    engine="karplus",
                    duration_ms=680,
                    seed=801,
                    params={"freq_hz": 587.33, "damping": 0.996},
                ),
                gain_db=-4.0,
                fx_chain=[EffectNode(type="chorus", params={"rate_hz": 2.2, "depth": 0.45, "mix": 0.5})],
            ),
            Layer(
                name="Crystalline Shimmer",
                role="sweetener",
                offset_ms=0.0,
                source=SynthSource(
                    engine="osc",
                    duration_ms=800,
                    seed=802,
                    params={"waveform": "sine", "start_hz": 440, "end_hz": 1760, "voices": 5, "detune_cents": 16, "attack_ms": 75, "decay_ms": 580},
                ),
                gain_db=-6.5,
            ),
            Layer(
                name="Ether Whoosh",
                role="body",
                offset_ms=0.0,
                source=SynthSource(
                    engine="noise",
                    duration_ms=720,
                    seed=803,
                    params={
                        "color": "pink",
                        "stereo_width": 0.35,
                        "filter_type": "bandpass",
                        "cutoff_start_hz": 600,
                        "cutoff_end_hz": 4200,
                        "q": 2.6,
                        "attack_ms": 80,
                        "decay_ms": 500,
                    },
                ),
                gain_db=-7.0,
            ),
        ],
        master_bus=MasterBus(
            fx_chain=[
                EffectNode(type="dc_remove", params={"freq_hz": 25.0}),
                EffectNode(type="reverb", params={"room_size": 0.65, "wet_level": 0.3, "dry_level": 0.85, "tail_pad_s": 0.65}),
                EffectNode(type="limiter", params={"ceiling_dbtp": -1.0}),
            ]
        ),
    )


def _ambient_wind_loop() -> Project:
    return Project(
        name="Ambient Wind Loop",
        description="Seamless mono-safe exterior wind bed ready for Unity ambience",
        layers=[
            Layer(
                name="Low Wind Bed",
                role="ambience",
                source=SynthSource(
                    engine="noise",
                    duration_ms=4200,
                    seed=901,
                    params={
                        "color": "brown",
                        "stereo_width": 0.25,
                        "filter_type": "low_pass",
                        "cutoff_start_hz": 380,
                        "cutoff_end_hz": 380,
                        "q": 0.9,
                        "attack_ms": 5,
                        "decay_ms": 20,
                        "sustain": 0.95,
                        "release_ms": 5,
                    },
                ),
                gain_db=-6.0,
            ),
            Layer(
                name="High Air Whistle",
                role="ambience",
                source=SynthSource(
                    engine="noise",
                    duration_ms=4200,
                    seed=902,
                    params={
                        "color": "pink",
                        "stereo_width": 0.3,
                        "filter_type": "bandpass",
                        "cutoff_start_hz": 1020,
                        "cutoff_end_hz": 1020,
                        "q": 3.0,
                        "attack_ms": 5,
                        "decay_ms": 20,
                        "sustain": 0.9,
                        "release_ms": 5,
                    },
                ),
                gain_db=-14.0,
                fx_chain=[EffectNode(type="phaser", params={"rate_hz": 0.25, "depth": 0.45, "mix": 0.4})],
            ),
        ],
        loop_config=LoopConfig(enabled=True, crossfade_ms=550.0, target_duration_ms=3400.0),
        master_bus=MasterBus(
            fx_chain=[
                EffectNode(type="parametric_eq", params={"bands": [{"type": "high_pass", "freq_hz": 45, "q": 0.707}]}),
            ],
            ceiling_dbtp=-1.5,
        ),
    )


def _horror_drone_loop() -> Project:
    return Project(
        name="Horror Drone Loop",
        description="Dark eerie seamless psychological-horror room tone & metallic undertone",
        layers=[
            Layer(
                name="Abyssal Drone",
                role="ambience",
                source=SynthSource(
                    engine="drone_pad",
                    duration_ms=4600,
                    seed=1001,
                    params={"root_hz": 49.0, "harmonics": [1.0, 1.414, 2.0, 2.98, 4.13], "lfo_hz": 0.28, "lfo_depth": 0.55, "noise_mix": 0.22, "stereo_spread": 0.35},
                ),
                gain_db=-4.0,
            ),
            Layer(
                name="Corridor Hiss",
                role="ambience",
                source=SynthSource(
                    engine="noise",
                    duration_ms=4600,
                    seed=1002,
                    params={"color": "pink", "stereo_width": 0.28, "filter_type": "bandpass", "cutoff_start_hz": 680, "cutoff_end_hz": 540, "q": 2.2, "attack_ms": 50, "decay_ms": 50, "sustain": 0.95, "release_ms": 50},
                ),
                gain_db=-16.0,
            ),
        ],
        loop_config=LoopConfig(enabled=True, crossfade_ms=650.0, target_duration_ms=3600.0),
        master_bus=MasterBus(
            fx_chain=[EffectNode(type="dc_remove", params={"freq_hz": 24.0})],
            target_lufs=-18.0,
            ceiling_dbtp=-1.5,
        ),
    )


def _retro_8bit_coin() -> Project:
    return Project(
        name="Retro 8-Bit Coin",
        description="Crisp arcade/NES two-tone square pickup with authentic lo-fi crunch",
        layers=[
            Layer(
                name="B5 Square",
                role="ui",
                offset_ms=0.0,
                source=SynthSource(
                    engine="osc",
                    duration_ms=85,
                    seed=1101,
                    params={"waveform": "pulse25", "start_hz": 987.77, "end_hz": 987.77, "attack_ms": 1.0, "decay_ms": 75},
                ),
                gain_db=-5.0,
            ),
            Layer(
                name="E6 Square",
                role="ui",
                offset_ms=78.0,
                source=SynthSource(
                    engine="osc",
                    duration_ms=300,
                    seed=1102,
                    params={"waveform": "pulse25", "start_hz": 1318.51, "end_hz": 1318.51, "attack_ms": 1.0, "decay_ms": 240},
                ),
                gain_db=-4.0,
            ),
        ],
        master_bus=MasterBus(
            gain_db=3.0,
            fx_chain=[
                EffectNode(type="bitcrusher_lofi", params={"bit_depth": 8, "sample_rate_hz": 22050, "bandpass_low_hz": 150, "bandpass_high_hz": 8500, "noise_floor_db": -80, "mix": 0.65}),
                EffectNode(type="limiter", params={"ceiling_dbtp": -1.0}),
            ]
        ),
    )


def _glass_shatter() -> Project:
    return Project(
        name="Glass Shatter",
        description="Brittle glass break: initial fracture crack + sparkling crystalline shard cascade",
        layers=[
            Layer(
                name="Fracture Crack",
                role="transient",
                source=SynthSource(
                    engine="noise",
                    duration_ms=90,
                    seed=1201,
                    params={"color": "white", "stereo_width": 0.2, "filter_type": "high_pass", "cutoff_start_hz": 2200, "cutoff_end_hz": 1800, "attack_ms": 0.5, "decay_ms": 48},
                ),
                gain_db=-2.0,
                fx_chain=[EffectNode(type="transient_shaper", params={"attack_db": 5.0})],
            ),
            Layer(
                name="Crystal Shards",
                role="body",
                offset_ms=6.0,
                source=SynthSource(
                    engine="granular_impact",
                    duration_ms=720,
                    seed=1202,
                    params={"grain_count": 75, "min_freq_hz": 2400, "max_freq_hz": 11000, "grain_ms": 26, "spread_ms": 540, "q": 6.5, "tonality": 0.68, "stereo_width": 0.45},
                ),
                gain_db=-1.0,
            ),
            Layer(
                name="Window Body",
                role="body",
                offset_ms=0.0,
                source=SynthSource(
                    engine="modal",
                    duration_ms=260,
                    seed=1203,
                    params={"base_hz": 1250, "material": "glass", "decay_ms": 140, "brightness": 1.25},
                ),
                gain_db=-7.0,
            ),
        ],
        master_bus=MasterBus(
            fx_chain=[
                EffectNode(type="exciter", params={"freq_hz": 4500, "drive_db": 8.0, "mix": 0.3}),
                EffectNode(type="limiter", params={"ceiling_dbtp": -1.0}),
            ]
        ),
    )


def _door_heavy_slam() -> Project:
    return Project(
        name="Door Heavy Slam",
        description="Heavy wooden/iron door slam: metallic latch + chest thump + wooden rattle + room resonance",
        layers=[
            Layer(
                name="Metal Latch Click",
                role="transient",
                offset_ms=0.0,
                source=SynthSource(
                    engine="modal",
                    duration_ms=70,
                    seed=1301,
                    params={"base_hz": 1350, "material": "metal", "decay_ms": 38, "brightness": 0.9},
                ),
                gain_db=-6.0,
            ),
            Layer(
                name="Frame Slam Sub",
                role="body",
                offset_ms=8.0,
                source=SynthSource(
                    engine="sub_impact",
                    duration_ms=340,
                    seed=1302,
                    params={"start_hz": 155, "end_hz": 34, "decay_ms": 210, "click_level": 0.4, "drive": 2.4},
                ),
                gain_db=-0.5,
            ),
            Layer(
                name="Wood Frame Rattle",
                role="sweetener",
                offset_ms=12.0,
                source=SynthSource(
                    engine="granular_impact",
                    duration_ms=240,
                    seed=1303,
                    params={"grain_count": 26, "min_freq_hz": 220, "max_freq_hz": 1800, "grain_ms": 16, "spread_ms": 140, "tonality": 0.12, "stereo_width": 0.2},
                ),
                gain_db=-5.0,
            ),
        ],
        master_bus=MasterBus(
            fx_chain=[
                EffectNode(type="convolution", params={"preset": "small_room", "mix": 0.24}),
                EffectNode(type="limiter", params={"ceiling_dbtp": -1.0}),
            ]
        ),
    )


def _monster_roar() -> Project:
    return Project(
        name="Monster Beast Roar",
        description="Formant-shifted creature roar: vocal growl + sub rumble + aggressive breath rasp",
        layers=[
            Layer(
                name="Growl Vocal Core",
                role="body",
                source=SynthSource(
                    engine="osc",
                    duration_ms=1050,
                    seed=1401,
                    params={"waveform": "saw", "start_hz": 155, "end_hz": 72, "voices": 4, "detune_cents": 28, "attack_ms": 65, "decay_ms": 780},
                ),
                gain_db=-2.0,
                fx_chain=[
                    EffectNode(type="formant_shift", params={"semitones": -5.5}),
                    EffectNode(type="distortion", params={"mode": "tube", "drive_db": 14.0, "mix": 0.7}),
                ],
            ),
            Layer(
                name="Throat Rasp",
                role="sweetener",
                offset_ms=20.0,
                source=SynthSource(
                    engine="noise",
                    duration_ms=980,
                    seed=1402,
                    params={"color": "pink", "stereo_width": 0.25, "filter_type": "bandpass", "cutoff_start_hz": 1400, "cutoff_end_hz": 450, "q": 2.4, "attack_ms": 80, "decay_ms": 720},
                ),
                gain_db=-5.5,
                fx_chain=[EffectNode(type="ring_mod", params={"freq_hz": 48.0, "mix": 0.55})],
            ),
            Layer(
                name="Chest Sub Rumble",
                role="transient",
                source=SynthSource(
                    engine="sub_impact",
                    duration_ms=900,
                    seed=1403,
                    params={"start_hz": 95, "end_hz": 36, "decay_ms": 650, "click_level": 0.05, "drive": 1.8},
                ),
                gain_db=-5.0,
            ),
        ],
        master_bus=MasterBus(
            fx_chain=[
                EffectNode(type="convolution", params={"preset": "cave", "mix": 0.22}),
                EffectNode(type="limiter", params={"ceiling_dbtp": -1.0}),
            ]
        ),
    )


def _scifi_forcefield_loop() -> Project:
    return Project(
        name="Sci-Fi Forcefield Loop",
        description="Seamless pulsing plasma shield / energy barrier loop",
        layers=[
            Layer(
                name="Energy Core Hum",
                role="ambience",
                source=SynthSource(
                    engine="drone_pad",
                    duration_ms=3600,
                    seed=1501,
                    params={"root_hz": 110.0, "harmonics": [1.0, 2.0, 3.0, 4.0, 6.0], "lfo_hz": 1.6, "lfo_depth": 0.45, "noise_mix": 0.1, "stereo_spread": 0.35},
                ),
                gain_db=-4.0,
                fx_chain=[EffectNode(type="phaser", params={"rate_hz": 0.8, "depth": 0.5, "mix": 0.35})],
            ),
            Layer(
                name="Static Crackle",
                role="sweetener",
                source=SynthSource(
                    engine="noise",
                    duration_ms=3600,
                    seed=1502,
                    params={"color": "crackle", "density": 0.012, "stereo_width": 0.3, "filter_type": "high_pass", "cutoff_start_hz": 3200, "cutoff_end_hz": 3200, "attack_ms": 30, "decay_ms": 30, "sustain": 0.95, "release_ms": 30},
                ),
                gain_db=-14.0,
            ),
        ],
        loop_config=LoopConfig(enabled=True, crossfade_ms=450.0, target_duration_ms=2800.0),
        master_bus=MasterBus(
            fx_chain=[EffectNode(type="dc_remove", params={"freq_hz": 30.0})],
            target_lufs=-16.0,
            ceiling_dbtp=-1.0,
        ),
    )


def _ui_hover() -> Project:
    return Project(
        name="UI Hover",
        description="Very soft tick for moving over buttons; meant to sit well below the click",
        layers=[
            Layer(
                name="Soft Tick",
                role="ui",
                offset_ms=0.0,
                source=SynthSource(engine="modal", duration_ms=60, seed=521, params={"base_hz": 1500, "material": "wood", "decay_ms": 14, "brightness": 0.5}),
                gain_db=-10.0,
            ),
        ],
        master_bus=MasterBus(gain_db=0.0, fx_chain=[EffectNode(type="limiter", params={"ceiling_dbtp": -1.0})]),
    )


def _footstep_grass() -> Project:
    return Project(
        name="Footstep Grass",
        description="Soft step on grass: rustling blades over a padded heel",
        layers=[
            Layer(
                name="Blade Rustle",
                role="body",
                offset_ms=0.0,
                source=SynthSource(engine="granular_impact", duration_ms=230, seed=411, params={"grain_count": 90, "min_freq_hz": 1800, "max_freq_hz": 9000, "grain_ms": 7, "spread_ms": 150, "q": 0.8, "tonality": 0.0, "stereo_width": 0.1}),
                gain_db=-3.0,
            ),
            Layer(
                name="Grass Brush",
                role="sweetener",
                offset_ms=8.0,
                source=SynthSource(engine="noise", duration_ms=220, seed=412, params={"color": "pink", "stereo_width": 0.1, "filter_type": "bandpass", "cutoff_start_hz": 2600, "cutoff_end_hz": 4200, "q": 0.7, "attack_ms": 18, "decay_ms": 120}),
                gain_db=-9.0,
            ),
            Layer(
                name="Padded Heel",
                role="transient",
                offset_ms=4.0,
                source=SynthSource(engine="sub_impact", duration_ms=110, seed=413, params={"start_hz": 100, "end_hz": 52, "decay_ms": 60, "click_level": 0.0, "drive": 1.2}),
                gain_db=-9.0,
            ),
        ],
        master_bus=MasterBus(gain_db=0.0, fx_chain=[EffectNode(type="limiter", params={"ceiling_dbtp": -1.0})]),
    )


def _gun_reload() -> Project:
    return Project(
        name="Gun Reload",
        description="Magazine out, magazine in, slide rack; move the layers to match your animation",
        layers=[
            Layer(
                name="Mag Release",
                role="transient",
                offset_ms=0.0,
                source=SynthSource(engine="modal", duration_ms=90, seed=421, params={"base_hz": 1900, "material": "metal", "decay_ms": 22, "brightness": 0.8}),
                gain_db=-10.0,
            ),
            Layer(
                name="Mag Slide Out",
                role="body",
                offset_ms=30.0,
                source=SynthSource(engine="noise", duration_ms=170, seed=422, params={"color": "pink", "stereo_width": 0.1, "filter_type": "bandpass", "cutoff_start_hz": 2200, "cutoff_end_hz": 3400, "q": 1.2, "attack_ms": 25, "decay_ms": 110}),
                gain_db=-16.0,
            ),
            Layer(
                name="Mag Seat",
                role="transient",
                offset_ms=850.0,
                source=SynthSource(engine="modal", duration_ms=140, seed=423, params={"base_hz": 620, "material": "metal", "decay_ms": 38, "brightness": 0.7}),
                gain_db=-4.0,
            ),
            Layer(
                name="Mag Seat Weight",
                role="body",
                offset_ms=850.0,
                source=SynthSource(engine="sub_impact", duration_ms=110, seed=424, params={"start_hz": 190, "end_hz": 85, "decay_ms": 45, "click_level": 0.2, "drive": 1.6}),
                gain_db=-7.0,
            ),
            Layer(
                name="Slide Back",
                role="transient",
                offset_ms=1450.0,
                source=SynthSource(engine="modal", duration_ms=120, seed=425, params={"base_hz": 980, "material": "metal", "decay_ms": 30, "brightness": 0.9}),
                gain_db=-6.0,
            ),
            Layer(
                name="Slide Scrape",
                role="body",
                offset_ms=1460.0,
                source=SynthSource(engine="noise", duration_ms=130, seed=426, params={"color": "white", "stereo_width": 0.1, "filter_type": "bandpass", "cutoff_start_hz": 2600, "cutoff_end_hz": 4800, "q": 1.4, "attack_ms": 10, "decay_ms": 90}),
                gain_db=-15.0,
            ),
            Layer(
                name="Slide Home",
                role="transient",
                offset_ms=1620.0,
                source=SynthSource(engine="modal", duration_ms=170, seed=427, params={"base_hz": 760, "material": "metal", "decay_ms": 42, "brightness": 1.0}),
                gain_db=-2.0,
            ),
            Layer(
                name="Slide Home Weight",
                role="body",
                offset_ms=1620.0,
                source=SynthSource(engine="sub_impact", duration_ms=100, seed=428, params={"start_hz": 210, "end_hz": 95, "decay_ms": 40, "click_level": 0.3, "drive": 1.8}),
                gain_db=-7.0,
            ),
        ],
        master_bus=MasterBus(gain_db=0.0, fx_chain=[EffectNode(type="limiter", params={"ceiling_dbtp": -1.0})]),
    )


def _item_pickup() -> Project:
    return Project(
        name="Item Pickup",
        description="Short rising three-note pickup with a glassy top",
        layers=[
            Layer(
                name="Note 1 (G5)",
                role="ui",
                offset_ms=0.0,
                source=SynthSource(engine="osc", duration_ms=130, seed=531, params={"waveform": "triangle", "start_hz": 783.99, "end_hz": 783.99, "voices": 2, "detune_cents": 4, "attack_ms": 2, "decay_ms": 80}),
                gain_db=-6.0,
            ),
            Layer(
                name="Note 2 (C6)",
                role="ui",
                offset_ms=55.0,
                source=SynthSource(engine="osc", duration_ms=150, seed=532, params={"waveform": "triangle", "start_hz": 1046.5, "end_hz": 1046.5, "voices": 2, "detune_cents": 4, "attack_ms": 2, "decay_ms": 95}),
                gain_db=-5.0,
            ),
            Layer(
                name="Note 3 (E6)",
                role="ui",
                offset_ms=110.0,
                source=SynthSource(engine="osc", duration_ms=260, seed=533, params={"waveform": "triangle", "start_hz": 1318.51, "end_hz": 1318.51, "voices": 2, "detune_cents": 4, "attack_ms": 2, "decay_ms": 180}),
                gain_db=-4.0,
            ),
            Layer(
                name="Glass Top",
                role="sweetener",
                offset_ms=110.0,
                source=SynthSource(engine="modal", duration_ms=240, seed=534, params={"base_hz": 2637, "material": "glass", "decay_ms": 90, "brightness": 0.7}),
                gain_db=-15.0,
            ),
        ],
        master_bus=MasterBus(gain_db=0.0, fx_chain=[EffectNode(type="limiter", params={"ceiling_dbtp": -1.0})]),
    )


TEMPLATE_BUILDERS = {
    "impact_punch": _impact_punch,
    "sword_slash": _sword_slash,
    "gunshot": _gunshot,
    "footstep_stone": _footstep_stone,
    "footstep_wood": _footstep_wood,
    "ui_click": _ui_click,
    "ui_confirm": _ui_confirm,
    "ui_error": _ui_error,
    "laser_zap": _laser_zap,
    "explosion": _explosion,
    "magic_cast": _magic_cast,
    "ambient_wind_loop": _ambient_wind_loop,
    "horror_drone_loop": _horror_drone_loop,
    "retro_8bit_coin": _retro_8bit_coin,
    "glass_shatter": _glass_shatter,
    "door_heavy_slam": _door_heavy_slam,
    "monster_roar": _monster_roar,
    "scifi_forcefield_loop": _scifi_forcefield_loop,
    "ui_hover": _ui_hover,
    "footstep_grass": _footstep_grass,
    "gun_reload": _gun_reload,
    "item_pickup": _item_pickup,
}


def list_templates() -> list[dict[str, str]]:
    out = []
    for key, fn in TEMPLATE_BUILDERS.items():
        p = fn()
        out.append({"id": key, "name": p.name, "description": p.description, "layers": str(len(p.layers))})
    return out


def build_template(template_id: str) -> Project:
    if template_id not in TEMPLATE_BUILDERS:
        valid = ", ".join(sorted(TEMPLATE_BUILDERS.keys()))
        raise KeyError(f"Unknown template '{template_id}'. Available: {valid}")
    return TEMPLATE_BUILDERS[template_id]()
