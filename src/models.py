"""Data models for Technical Accent - CineSync AI."""

from __future__ import annotations

from .camera import Camera
from .visual import Visual
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple


ASPECT_RATIOS: Dict[str, Tuple[int, int]] = {
    "16:9": (16, 9),
    "9:16": (9, 16),
    "1:1": (1, 1),
    "4:5": (4, 5),
}

RESOLUTION_MAP: Dict[str, Dict[str, Tuple[int, int]]] = {
    "16:9": {
        "720p": (1280, 720),
        "1080p": (1920, 1080),
        "4K": (3840, 2160),
    },
    "9:16": {
        "720p": (720, 1280),
        "1080p": (1080, 1920),
        "4K": (2160, 3840),
    },
    "1:1": {
        "720p": (720, 720),
        "1080p": (1080, 1080),
        "4K": (2160, 2160),
    },
    "4:5": {
        "720p": (720, 900),
        "1080p": (1080, 1350),
        "4K": (2160, 2700),
    },
}

for _aspect,_dims in RESOLUTION_MAP.items():
    _dims["1440p"]=tuple(v*2 for v in _dims["720p"])

PREVIEW_RESOLUTION_MAP: Dict[str, Tuple[int, int]] = {
    "16:9": (640, 360),
    "9:16": (360, 640),
    "1:1": (480, 480),
    "4:5": (432, 540),
}

# Canonical IDs -> Human-readable labels
TRANSITION_LABELS: Dict[str, str] = {
    "auto": "Auto (Music-Based)",
    "random": "Random Mix",
    # Smooth transitions
    "cross_dissolve": "Cross Dissolve",
    "smooth_fade": "Smooth Fade",
    "dip_to_black": "Fade to Black",
    "fade_to_white": "Fade to White",
    "cinematic_blur": "Cinematic Blur",
    "dreamy_blur": "Dreamy Blur",
    "light_leak": "Light Leak",
    "film_burn": "Film Burn",
    "cross_zoom": "Cinematic Cross Zoom",
    "radial_blur": "Radial Blur",
    "tunnel_zoom": "Tunnel Zoom",
    "prism": "Prism",
    "rgb_glitch": "RGB Glitch",
    # Dynamic transitions
    "zoom_in": "Zoom In",
    "zoom_out": "Zoom Out",
    "slide_left": "Smooth Slide Left",
    "slide_right": "Smooth Slide Right",
    "spin": "Spin Zoom",
    "whip_pan": "Whip Pan",
    "motion_blur": "Motion Blur",
    # Hard cut
    "cut": "Hard Cut (None)",
}

TRANSITION_TYPES: List[str] = list(TRANSITION_LABELS.keys())

CONCRETE_TRANSITIONS: List[str] = [
    k for k in TRANSITION_TYPES if k not in ("auto", "random", "cut")
]

# Preserve the original random pool and its shipped thumbnail gallery.
from .cinema import TRANSITIONS as FINISH_TRANSITIONS
TRANSITION_LABELS.update({k:v for k,v in ((k,k.replace("_"," ").title()) for k in FINISH_TRANSITIONS)})
TRANSITION_TYPES.extend(FINISH_TRANSITIONS)

BEAT_EFFECT_TYPES: List[str] = [
    "beat_flash",
    "bass_zoom",
    "camera_shake",
    "speed_ramp",
    "rhythmic_pulse",
]

APPLY_TRANSITION_MODES: Dict[str, str] = {
    "every": "Every Clip",
    "selected": "Selected Clips Only",
}


def get_output_dimensions(aspect_ratio: str, resolution: str) -> Tuple[int, int]:
    """Return even (width, height) dimensions for the given aspect ratio and tier."""
    ratio_table = RESOLUTION_MAP.get(aspect_ratio, RESOLUTION_MAP["16:9"])
    w, h = ratio_table.get(resolution, ratio_table["1080p"])
    return (w - (w % 2), h - (h % 2))


@dataclass
class PresetConfig:
    """Editing style preset parameters."""

    name: str
    description: str
    # Beat spacing controls (beats per cut at calm / mid / high energy)
    beats_per_cut_calm: int
    beats_per_cut_mid: int
    beats_per_cut_high: int
    # Hard duration bounds per clip on the final timeline (seconds)
    min_clip_duration: float
    max_clip_duration: float
    # Transition settings
    preferred_transitions: List[str]
    transition_duration: float  # seconds (0.2 - 1.5s)
    transition_intensity: float  # 0.0 - 1.0
    # Beat effects palette
    preferred_beat_effects: List[str]
    beat_effects_default: bool
    # Slow motion settings
    allow_slow_motion: bool
    slow_motion_chance: float  # 0.0 - 1.0 probability on calm/mid clips
    slow_motion_factor: float  # e.g. 0.5 = half speed (clip plays 2x longer)
    # Pacing & selection weights
    prefer_high_motion_on_high_energy: bool = True
    color_grade_filter: str = ""  # optional subtle FFmpeg eq/color filter


@dataclass
class AudioAnalysis:
    """Results from analyzing an imported music track."""

    path: str
    duration: float
    sample_rate: int
    bpm: float
    beat_times: List[float]
    onset_times: List[float]
    energy_times: List[float]
    energy_values: List[float]
    waveform_peaks: List[float]
    channels: int = 2
    bit_depth_or_codec: str = ""

    bass_hits: List[float] = field(default_factory=list)
    strong_beats: List[float] = field(default_factory=list)

    tempo_map: list = field(default_factory=list)
    rhythm_changes: list = field(default_factory=list)
    downbeats: list = field(default_factory=list)
    kicks: list = field(default_factory=list)
    snares: list = field(default_factory=list)
    sections: list = field(default_factory=list)
    drops: list = field(default_factory=list)
    bass_scores: list = field(default_factory=list)
    accent_scores: list = field(default_factory=list)
    feature_step: float = 0.
    features: list = field(default_factory=list)  # RMS, bass, mid, treble, flux
    silence: list = field(default_factory=list)
    beat_confidence: list = field(default_factory=list)
    confidence: dict = field(default_factory=dict)

    def energy_at(self, t: float) -> float:
        """Return interpolated normalized energy (0..1) at timestamp t."""
        if not self.energy_times or not self.energy_values:
            return 0.5
        if t <= self.energy_times[0]:
            return self.energy_values[0]
        if t >= self.energy_times[-1]:
            return self.energy_values[-1]
        lo, hi = 0, len(self.energy_times) - 1
        while lo + 1 < hi:
            mid = (lo + hi) // 2
            if self.energy_times[mid] <= t:
                lo = mid
            else:
                hi = mid
        t0, t1 = self.energy_times[lo], self.energy_times[hi]
        e0, e1 = self.energy_values[lo], self.energy_values[hi]
        if t1 <= t0:
            return e0
        alpha = (t - t0) / (t1 - t0)
        return e0 + alpha * (e1 - e0)


@dataclass
class VideoInfo:
    """Technical metadata for an imported source video."""

    path: str
    duration: float
    width: int
    height: int
    fps: float
    codec: str
    has_audio: bool
    file_size_bytes: int = 0


@dataclass
class SceneClip:
    """A single detected scene within a source video."""

    clip_id: str
    source_path: str
    scene_index: int
    start_time: float
    end_time: float
    source_fps: float
    source_width: int
    source_height: int
    sharpness: float = 0.5
    brightness: float = 0.5
    motion_score: float = 0.5
    colorfulness: float = 0.5
    quality_score: float = 0.5
    thumbnail_path: Optional[str] = None
    track: list = field(default_factory=list)
    signature: tuple = ()
    camera_motion: float = 0.0
    analysis: dict = field(default_factory=dict)

    @property
    def duration(self) -> float:
        return max(0.0, self.end_time - self.start_time)


@dataclass
class EditSegment:
    """A planned segment on the final output timeline."""

    index: int
    clip_id: str
    source_path: str
    scene_index: int
    source_start: float
    source_duration: float
    timeline_start: float
    timeline_end: float
    speed_factor: float = 1.0
    transition_to_next: str = "cross_dissolve"
    transition_duration: float = 0.5
    energy_level: str = "mid"  # "calm", "mid", "high"
    energy_value: float = 0.5
    is_repeat: bool = False
    beat_effects: List[str] = field(default_factory=list)
    segment_beats: List[float] = field(default_factory=list)  # absolute beat times inside segment
    has_transition_enabled: bool = True  # toggled via Timeline when mode=="selected"

    bass_hits: List[float] = field(default_factory=list)
    strong_beats: List[float] = field(default_factory=list)

    section: str = ""
    tags: tuple = ()
    locked: bool = False
    protected: bool = False
    track: list = field(default_factory=list)
    source_ratio: float = 1.
    tempo: float = 0.
    edits: dict = field(default_factory=dict)
    user_edited: bool = False
    pinned: bool = False
    gap: bool = False
    vfx_times: List[float] = field(default_factory=list)
    vfx_energy: List[float] = field(default_factory=list)

    @property
    def timeline_duration(self) -> float:
        return max(0.0, self.timeline_end - self.timeline_start)


@dataclass
class EditPlan:
    """Complete beat-synchronized edit timeline."""

    preset_name: str
    music_path: str
    music_duration: float
    bpm: float
    segments: List[EditSegment] = field(default_factory=list)
    unique_clips_used: int = 0
    repeated_clips_count: int = 0
    slow_mo_segments_count: int = 0
    transition_mode: str = "auto"
    transition_duration: float = 0.5
    transition_intensity: float = 0.75
    beat_effects_enabled: bool = True
    apply_transitions_mode: str = "every"
    beat_effects_segments_count: int = 0
    intelligent: bool = False
    lyrics: tuple = ()
    subtitle_style: tuple = ()
    camera_marks: dict = field(default_factory=dict)
    visual_marks: dict = field(default_factory=dict)
    edited: bool = False
    layers: list = field(default_factory=list)
    track_flags: dict = field(default_factory=dict)
    mix: dict = field(default_factory=dict)
    profile: str = ""

    @property
    def total_duration(self) -> float:
        if not self.segments:
            return 0.0
        return self.segments[-1].timeline_end


@dataclass
class ExportSettings:
    """Render configuration for Preview or Final Export."""

    output_path: str
    aspect_ratio: str = "16:9"
    resolution: str = "1080p"
    fps: int = 30
    use_gpu: bool = True
    is_preview: bool = False
    audio_fade_out: float = 1.5
    apply_color_grade: bool = True
    transition_override: str = "auto"
    transition_duration: Optional[float] = None  # None = use plan/preset duration
    transition_intensity: float = 0.75  # 0.0 - 1.0
    beat_effects_enabled: bool = True
    apply_transitions_mode: str = "every"  # "every" | "selected"
    selected_transition_indices: Optional[Set[int]] = None
    allow_slow_motion: bool = True
    crf_or_cq: int = 21
    camera: Optional[Camera] = None
    visual: Optional[Visual] = None
    codec: str = "h264"
    bitrate: int = 0
    audio_kbps: int = 192
    proxy: float = 1.0
    cache_dir: str = ""
    region: Optional[Tuple[int,int]] = None
    bypass: bool = False
    processing: str = "Automatic"
    preview_size: str = ""
    threads: int = 0
    ram_mb: int = 4096
    vram_mb: int = 4096
    temp_mb: int = 32768
    cache_mb: int = 2048
    custom_width: int = 0
    custom_height: int = 0
    match_source: bool = False
    effort: str = "Balanced"
    sample_rate: int = 48000
    gain: int = 100
    lufs: float = 0.
    registry_root: str = ""
