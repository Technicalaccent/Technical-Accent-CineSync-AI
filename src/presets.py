"""Editing style presets for Technical Accent - CineSync AI."""

from __future__ import annotations

from dataclasses import replace
from .visual import STYLES, LABELS, GRADES
from .camera import PROFILES, MOVES
from typing import Dict, List

from .models import PresetConfig


PRESETS: Dict[str, PresetConfig] = {
    "Romantic Cinematic": PresetConfig(
        name="Romantic Cinematic",
        description="Dreamy pacing with cross dissolves, soft cinematic blur, gentle zoom-outs, and emotional slow motion.",
        beats_per_cut_calm=8,
        beats_per_cut_mid=6,
        beats_per_cut_high=4,
        min_clip_duration=2.4,
        max_clip_duration=6.5,
        preferred_transitions=[
            "cross_dissolve",
            "smooth_fade",
            "cinematic_blur",
            "zoom_out",
            "dip_to_black",
        ],
        transition_duration=0.90,
        transition_intensity=0.70,
        preferred_beat_effects=["rhythmic_pulse", "speed_ramp"],
        beat_effects_default=True,
        allow_slow_motion=True,
        slow_motion_chance=0.60,
        slow_motion_factor=0.60,
        prefer_high_motion_on_high_energy=False,
        color_grade_filter="eq=contrast=1.05:saturation=1.06:brightness=0.01",
    ),
    "Romantic Unplugged": PresetConfig(
        name="Romantic Unplugged",
        description="Warm acoustic intimacy with long smooth fades, soft dissolves, gentle blur, and breathing slow motion.",
        beats_per_cut_calm=10,
        beats_per_cut_mid=8,
        beats_per_cut_high=6,
        min_clip_duration=3.0,
        max_clip_duration=7.5,
        preferred_transitions=[
            "smooth_fade",
            "cross_dissolve",
            "cinematic_blur",
            "zoom_out",
        ],
        transition_duration=1.05,
        transition_intensity=0.60,
        preferred_beat_effects=["rhythmic_pulse"],
        beat_effects_default=True,
        allow_slow_motion=True,
        slow_motion_chance=0.50,
        slow_motion_factor=0.65,
        prefer_high_motion_on_high_energy=False,
        color_grade_filter="eq=contrast=1.03:saturation=0.95:gamma=1.03",
    ),
    "DJ Beat Sync": PresetConfig(
        name="DJ Beat Sync",
        description="High-energy club cuts with bass-hit zooms, flashes, whip pans, spins, speed ramps, and fast transitions.",
        beats_per_cut_calm=2,
        beats_per_cut_mid=2,
        beats_per_cut_high=1,
        min_clip_duration=0.55,
        max_clip_duration=1.8,
        preferred_transitions=[
            "zoom_in",
            "whip_pan",
            "spin",
            "fade_to_white",
            "slide_left",
            "slide_right",
            "motion_blur",
        ],
        transition_duration=0.32,
        transition_intensity=0.90,
        preferred_beat_effects=[
            "bass_zoom",
            "beat_flash",
            "camera_shake",
            "speed_ramp",
            "rhythmic_pulse",
        ],
        beat_effects_default=True,
        allow_slow_motion=False,
        slow_motion_chance=0.0,
        slow_motion_factor=1.0,
        prefer_high_motion_on_high_energy=True,
        color_grade_filter="eq=contrast=1.09:saturation=1.12",
    ),
    "Emotional Slow Motion": PresetConfig(
        name="Emotional Slow Motion",
        description="Lyrical slow-motion storytelling with silky dissolves, dip to black, cinematic blur, and soft speed ramps.",
        beats_per_cut_calm=10,
        beats_per_cut_mid=8,
        beats_per_cut_high=6,
        min_clip_duration=2.8,
        max_clip_duration=7.0,
        preferred_transitions=[
            "smooth_fade",
            "cross_dissolve",
            "cinematic_blur",
            "dip_to_black",
            "zoom_out",
        ],
        transition_duration=1.00,
        transition_intensity=0.72,
        preferred_beat_effects=["speed_ramp", "rhythmic_pulse"],
        beat_effects_default=True,
        allow_slow_motion=True,
        slow_motion_chance=0.85,
        slow_motion_factor=0.50,
        prefer_high_motion_on_high_energy=False,
        color_grade_filter="eq=contrast=1.06:saturation=0.92:brightness=-0.01",
    ),
    "Cinematic Trailer": PresetConfig(
        name="Cinematic Trailer",
        description="Dynamic tension build: dip to black, punchy zoom-ins, motion blur, whip pans, flashes, and impact shake.",
        beats_per_cut_calm=6,
        beats_per_cut_mid=3,
        beats_per_cut_high=2,
        min_clip_duration=0.75,
        max_clip_duration=4.5,
        preferred_transitions=[
            "dip_to_black",
            "zoom_in",
            "motion_blur",
            "whip_pan",
            "fade_to_white",
            "cinematic_blur",
        ],
        transition_duration=0.50,
        transition_intensity=0.85,
        preferred_beat_effects=["bass_zoom", "camera_shake", "beat_flash", "speed_ramp"],
        beat_effects_default=True,
        allow_slow_motion=True,
        slow_motion_chance=0.35,
        slow_motion_factor=0.55,
        prefer_high_motion_on_high_energy=True,
        color_grade_filter="eq=contrast=1.12:saturation=1.05:brightness=-0.02",
    ),
    "Instagram Reels": PresetConfig(
        name="Instagram Reels",
        description="Modern social-ready edits with whip pans, slides, spins, zoom punches, beat flashes, and lively pacing.",
        beats_per_cut_calm=4,
        beats_per_cut_mid=2,
        beats_per_cut_high=2,
        min_clip_duration=0.70,
        max_clip_duration=2.5,
        preferred_transitions=[
            "whip_pan",
            "zoom_in",
            "zoom_out",
            "slide_left",
            "slide_right",
            "spin",
            "fade_to_white",
        ],
        transition_duration=0.38,
        transition_intensity=0.82,
        preferred_beat_effects=["bass_zoom", "beat_flash", "speed_ramp", "rhythmic_pulse"],
        beat_effects_default=True,
        allow_slow_motion=True,
        slow_motion_chance=0.20,
        slow_motion_factor=0.70,
        prefer_high_motion_on_high_energy=True,
        color_grade_filter="eq=contrast=1.08:saturation=1.14:brightness=0.01",
    ),
}

for name, (base, moves, strength, speed, frequency) in PROFILES.items():
    if base:
        description = ", ".join(MOVES[key] for key in moves.split())
        PRESETS[name] = replace(PRESETS[base], name=name, description=description)

for name, (base, moves, layers, transitions, grade, power, frequency) in STYLES.items():
    style = PRESETS[base]
    fast = base in ("DJ Beat Sync", "Instagram Reels", "Cinematic Trailer")
    PROFILES[name] = (base,moves,round(power*.83),1.2 if fast else .85,frequency)
    PRESETS[name] = replace(style, name=name, preferred_transitions=transitions.split(),
                            preferred_beat_effects=[m for m in style.preferred_beat_effects if m!="beat_flash"],
                            description=" + ".join(LABELS[k] for k in layers.split()) + " ? " + grade.title(),
                            color_grade_filter=GRADES[grade])

from .director import RULES
for name,(base,spacing,intensity,frequency,romance) in RULES.items():
    original = PRESETS[base]
    PRESETS[name] = replace(original,name=name,beats_per_cut_calm=spacing[0],
        beats_per_cut_mid=spacing[1],beats_per_cut_high=spacing[2],
        description=f"Adaptive cuts {spacing[0]}/{spacing[1]}/{spacing[2]} beats | {original.description}")
    STYLES[name] = STYLES[base]
    parent,moves,k,speed,amount = PROFILES[base]
    PROFILES[name] = (parent,moves,k,speed,amount)

PRESET_NAMES: List[str] = list(PRESETS.keys())


def get_preset(name: str) -> PresetConfig:
    """Return preset config by name, defaulting to Romantic Cinematic."""
    return PRESETS.get(name, PRESETS["Romantic Cinematic"])
