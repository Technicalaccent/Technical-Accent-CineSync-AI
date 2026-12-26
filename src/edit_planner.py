"""Beat-synchronized automatic timeline planner for Technical Accent - CineSync AI."""

from __future__ import annotations

import random
from typing import Dict, List, Optional, Set, Tuple

from .models import (
    CONCRETE_TRANSITIONS,
    AudioAnalysis,
    EditPlan,
    EditSegment,
    PresetConfig,
    SceneClip,
)
from .presets import get_preset


def _classify_energy(energy: float) -> str:
    if energy < 0.35:
        return "calm"
    if energy < 0.68:
        return "mid"
    return "high"


def _frange(start: float, stop: float, step: float):
    val = start
    while val < stop:
        yield val
        val += step


def _build_cut_points(
    audio: AudioAnalysis,
    preset: PresetConfig,
) -> List[Tuple[float, float, str, float]]:
    """Build contiguous (start, end, energy_level, energy_value) slots covering 0..duration."""
    duration = audio.duration
    if duration <= 0.1:
        return []

    beats = sorted(t for t in audio.beat_times if 0.0 < t < duration)
    if len(beats) < 2:
        step = max(0.3, 60.0 / max(audio.bpm, 40.0))
        beats = [round(t, 4) for t in _frange(step, duration, step)]

    cut_times: List[float] = [0.0]
    cur_t = 0.0
    beat_idx = 0

    while cur_t < duration - 0.05:
        e_val = audio.energy_at(cur_t)
        level = _classify_energy(e_val)
        if level == "calm":
            beat_step = preset.beats_per_cut_calm
        elif level == "mid":
            beat_step = preset.beats_per_cut_mid
        else:
            beat_step = preset.beats_per_cut_high

        while beat_idx < len(beats) and beats[beat_idx] <= cur_t + 0.05:
            beat_idx += 1

        target_idx = beat_idx + max(0, beat_step - 1)
        if target_idx < len(beats):
            candidate = beats[target_idx]
        else:
            candidate = duration

        seg_len = candidate - cur_t
        while seg_len < preset.min_clip_duration and target_idx + 1 < len(beats):
            target_idx += 1
            candidate = beats[target_idx]
            seg_len = candidate - cur_t

        if seg_len > preset.max_clip_duration:
            valid_beats = [
                b for b in beats if (cur_t + preset.min_clip_duration) <= b <= (cur_t + preset.max_clip_duration)
            ]
            if valid_beats:
                candidate = valid_beats[-1]
                for k in range(beat_idx, len(beats)):
                    if beats[k] >= candidate - 1e-4:
                        target_idx = k
                        break
            else:
                candidate = min(duration, cur_t + preset.max_clip_duration)

        remaining = duration - candidate
        if 0.0 < remaining < max(0.45, preset.min_clip_duration * 0.65):
            if (duration - cur_t) <= preset.max_clip_duration * 1.25:
                candidate = duration
            else:
                candidate = cur_t + (duration - cur_t) / 2.0

        candidate = min(duration, max(cur_t + 0.30, candidate))
        if candidate >= duration - 0.05:
            candidate = duration

        cut_times.append(round(candidate, 4))
        cur_t = candidate
        beat_idx = max(beat_idx + 1, target_idx + 1)

    if cut_times[-1] < duration:
        cut_times[-1] = round(duration, 4)

    slots: List[Tuple[float, float, str, float]] = []
    for i in range(len(cut_times) - 1):
        s, e = cut_times[i], cut_times[i + 1]
        if e - s <= 0.05:
            continue
        mid_e = audio.energy_at((s + e) / 2.0)
        slots.append((s, e, _classify_energy(mid_e), round(float(mid_e), 3)))

    if slots:
        last_s, _, last_lvl, last_e = slots[-1]
        slots[-1] = (last_s, round(duration, 4), last_lvl, last_e)
    return slots


def choose_transition(
    preset: PresetConfig,
    prev_energy: str,
    next_energy: str,
    seg_dur: float,
    next_dur: float,
    transition_override: str,
    requested_duration: Optional[float],
    rng: random.Random,
    prev_transition: str,
) -> Tuple[str, float]:
    """Select transition ID and safe overlap duration for the boundary between two clips."""
    mode = (transition_override or "auto").strip()
    if mode == "cut":
        return "cut", 0.0

    if mode == "random":
        pool = [t for t in CONCRETE_TRANSITIONS if t != prev_transition] or CONCRETE_TRANSITIONS
        trans = rng.choice(pool)
    elif mode == "auto":
        options = [t for t in (preset.preferred_transitions or ["cross_dissolve"]) if t != "cut"]
        if not options:
            options = ["cross_dissolve"]
        # Music-energy-aware automatic transition selection
        if next_energy == "high" and prev_energy != "high":
            # Drop / energy surge: pick punchy transition if preset allows
            high_candidates = [t for t in options if t in ("zoom_in", "whip_pan", "fade_to_white", "spin", "dip_to_black")]
            trans = rng.choice(high_candidates) if high_candidates else options[0]
        elif next_energy == "calm":
            calm_candidates = [t for t in options if t in ("smooth_fade", "cross_dissolve", "cinematic_blur", "zoom_out", "dip_to_black")]
            filtered = [t for t in calm_candidates if t != prev_transition] or calm_candidates or options
            trans = rng.choice(filtered)
        else:
            filtered = [t for t in options if t != prev_transition] or options
            trans = rng.choice(filtered)
    else:
        trans = mode

    base_dur = requested_duration if (requested_duration is not None and requested_duration > 0) else preset.transition_duration
    base_dur = max(0.20, min(1.50, float(base_dur)))
    # Allow up to 80% of shorter adjacent clip so transitions are always clearly visible
    max_safe = min(seg_dur, next_dur) * 0.80
    dur = round(min(base_dur, max_safe), 3)
    if dur < 0.08:
        return "cut", 0.0
    return trans, dur


def _select_beat_effects_for_segment(
    preset: PresetConfig,
    energy_lvl: str,
    enabled: bool,
    rng: random.Random,
) -> List[str]:
    """Select subtle or energetic music-beat effects matching preset and section energy."""
    if not enabled or not preset.preferred_beat_effects:
        return []

    palette = list(preset.preferred_beat_effects)
    chosen: List[str] = []

    if energy_lvl == "high":
        # Energetic sections get punchier stacked effects for DJ / Trailer / Reels
        for eff in ("bass_zoom", "beat_flash", "camera_shake", "speed_ramp", "rhythmic_pulse"):
            if eff in palette:
                if eff in ("bass_zoom", "beat_flash"):
                    chosen.append(eff)
                elif eff == "camera_shake" and rng.random() < 0.55:
                    chosen.append(eff)
                elif eff == "speed_ramp" and rng.random() < 0.45:
                    chosen.append(eff)
                elif eff == "rhythmic_pulse" and not chosen:
                    chosen.append(eff)
    elif energy_lvl == "mid":
        for eff in palette:
            if eff in ("bass_zoom", "rhythmic_pulse", "speed_ramp") and rng.random() < 0.65:
                chosen.append(eff)
            elif eff == "beat_flash" and rng.random() < 0.35:
                chosen.append(eff)
        if not chosen and palette:
            chosen.append(palette[0])
    else:
        # Calm sections keep effects gentle and tasteful
        calm_pool = [e for e in palette if e in ("rhythmic_pulse", "speed_ramp")]
        if calm_pool:
            chosen.append(rng.choice(calm_pool))

    # Cap at 2 simultaneous effects per segment for clean visuals & fast rendering
    return chosen[:2]


def create_edit_plan(
    audio: AudioAnalysis,
    clips: List[SceneClip],
    preset_name: str = "Romantic Cinematic",
    allow_slow_motion: bool = True,
    transition_override: str = "auto",
    transition_duration: Optional[float] = None,
    transition_intensity: float = 0.75,
    beat_effects_enabled: bool = True,
    apply_transitions_mode: str = "every",
    selected_transition_indices: Optional[Set[int]] = None,
    seed: int = 42,
    director=None,
) -> EditPlan:
    """Create a complete beat-synchronized EditPlan with real transitions and beat effects."""
    if not clips:
        raise ValueError("No video scenes available. Please import at least one video.")
    if audio.duration <= 0.1:
        raise ValueError("Music duration is too short to build an edit plan.")

    preset = get_preset(preset_name)
    if director and director.enabled:
        from .director import build
        return build(audio,clips,preset,director,seed,transition_override,transition_duration,
                     transition_intensity,beat_effects_enabled,apply_transitions_mode,
                     selected_transition_indices,allow_slow_motion)
    rng = random.Random(seed)
    slots = _build_cut_points(audio, preset)
    if not slots:
        raise ValueError("Could not build timeline slots from the music track.")

    eff_trans_dur = (
        max(0.20, min(1.50, float(transition_duration)))
        if transition_duration is not None
        else preset.transition_duration
    )
    eff_intensity = max(0.0, min(1.0, float(transition_intensity)))

    usable_clips = [c for c in clips if c.duration >= 0.35] or list(clips)
    unique_sources = len({c.source_path for c in usable_clips})

    usage_count: Dict[str, int] = {c.clip_id: 0 for c in usable_clips}
    last_used_idx: Dict[str, int] = {c.clip_id: -999 for c in usable_clips}
    used_offsets: Dict[str, List[Tuple[float, float]]] = {c.clip_id: [] for c in usable_clips}

    segments: List[EditSegment] = []
    prev_clip_id: Optional[str] = None
    prev_source_path: Optional[str] = None
    prev_transition = ""

    enable_slow_mo = bool(allow_slow_motion and preset.allow_slow_motion)
    all_beats = sorted(float(b) for b in audio.beat_times if 0.0 <= b <= audio.duration)

    for idx, (slot_s, slot_e, energy_lvl, energy_val) in enumerate(slots):
        slot_dur = slot_e - slot_s
        min_uses = min(usage_count.values())
        fresh_pool = [c for c in usable_clips if usage_count[c.clip_id] == min_uses]

        best_clip: Optional[SceneClip] = None
        best_score = -1e9
        for clip in fresh_pool:
            score = clip.quality_score * 2.0
            if preset.prefer_high_motion_on_high_energy:
                if energy_lvl == "high":
                    score += clip.motion_score * 2.2
                elif energy_lvl == "calm":
                    score += (1.0 - clip.motion_score) * 1.2
                else:
                    score += (1.0 - abs(clip.motion_score - 0.5)) * 0.8
            else:
                if energy_lvl == "calm":
                    score += (1.0 - clip.motion_score) * 1.5
                else:
                    score += (1.0 - abs(clip.motion_score - 0.35)) * 1.0

            if clip.duration >= slot_dur:
                score += 1.5
            elif enable_slow_mo and (clip.duration / max(preset.slow_motion_factor, 0.35)) >= slot_dur:
                score += 0.9
            else:
                shortfall_ratio = clip.duration / max(slot_dur, 0.01)
                score -= (1.0 - shortfall_ratio) * 2.0

            if len(usable_clips) > 1 and clip.clip_id == prev_clip_id:
                score -= 100.0
            if unique_sources > 1 and clip.source_path == prev_source_path:
                score -= 2.5

            age = idx - last_used_idx[clip.clip_id]
            score += min(age, 12) * 0.12
            score += rng.uniform(0.0, 0.25)

            if score > best_score:
                best_score = score
                best_clip = clip

        assert best_clip is not None

        speed_factor = 1.0
        if enable_slow_mo:
            should_slow = False
            if energy_lvl in ("calm", "mid") and rng.random() < preset.slow_motion_chance:
                should_slow = True
            elif best_clip.duration < slot_dur * 0.98 and (
                best_clip.duration / max(preset.slow_motion_factor, 0.4)
            ) >= slot_dur * 0.85:
                should_slow = True
            if should_slow:
                speed_factor = round(preset.slow_motion_factor, 3)

        needed_src = slot_dur * speed_factor
        if best_clip.duration <= needed_src:
            src_start = best_clip.start_time
            src_dur = best_clip.duration
        else:
            slack = best_clip.duration - needed_src
            is_reuse = usage_count[best_clip.clip_id] > 0
            if not is_reuse:
                src_start = best_clip.start_time + slack * 0.15
            else:
                candidates = [best_clip.start_time + slack * f for f in (0.0, 0.33, 0.66, 1.0)]
                prev_wins = used_offsets[best_clip.clip_id]
                src_start = max(
                    candidates,
                    key=lambda st: min(abs(st - ps) for ps, _ in prev_wins) if prev_wins else 1.0,
                )
            src_dur = needed_src

        is_repeat = usage_count[best_clip.clip_id] > 0
        usage_count[best_clip.clip_id] += 1
        last_used_idx[best_clip.clip_id] = idx
        used_offsets[best_clip.clip_id].append((src_start, src_start + src_dur))

        seg_beats = [round(b, 4) for b in all_beats if slot_s <= b < slot_e]
        beat_effects = _select_beat_effects_for_segment(preset, energy_lvl, beat_effects_enabled, rng)

        segments.append(
            EditSegment(
                index=idx,
                clip_id=best_clip.clip_id,
                source_path=best_clip.source_path,
                scene_index=best_clip.scene_index,
                source_start=round(src_start, 3),
                source_duration=round(src_dur, 3),
                timeline_start=round(slot_s, 4),
                timeline_end=round(slot_e, 4),
                speed_factor=speed_factor,
                transition_to_next="cut",
                transition_duration=0.0,
                energy_level=energy_lvl,
                energy_value=energy_val,
                is_repeat=is_repeat,
                beat_effects=beat_effects,
                segment_beats=seg_beats,
                vfx_times=[j*.1 for j in range(int((slot_e-slot_s)*10)+2)],
                vfx_energy=[audio.energy_at(slot_s+j*.1) for j in range(int((slot_e-slot_s)*10)+2)],
                bass_hits=[t for t in audio.bass_hits if slot_s <= t < slot_e],
                strong_beats=[t for t in audio.strong_beats if slot_s <= t < slot_e],
                has_transition_enabled=True,
            )
        )
        prev_clip_id = best_clip.clip_id
        prev_source_path = best_clip.source_path

    # Populate transitions between adjacent segments
    for i in range(len(segments) - 1):
        seg = segments[i]
        nxt = segments[i + 1]
        if apply_transitions_mode == "selected":
            if selected_transition_indices is not None:
                enabled_here = i in selected_transition_indices
            else:
                # Default smart selection when user first toggles "Selected Clips Only":
                # place transitions on energy shifts and every second cut.
                enabled_here = (seg.energy_level != nxt.energy_level) or (i % 2 == 0)
        else:
            enabled_here = True

        seg.has_transition_enabled = enabled_here
        if not enabled_here:
            seg.transition_to_next = "cut"
            seg.transition_duration = 0.0
            continue

        trans, t_dur = choose_transition(
            preset=preset,
            prev_energy=seg.energy_level,
            next_energy=nxt.energy_level,
            seg_dur=seg.timeline_duration,
            next_dur=nxt.timeline_duration,
            transition_override=transition_override,
            requested_duration=eff_trans_dur,
            rng=rng,
            prev_transition=prev_transition,
        )
        seg.transition_to_next = trans
        seg.transition_duration = t_dur
        prev_transition = trans

    unique_used: Set[str] = {s.clip_id for s in segments}
    repeated_count = sum(1 for s in segments if s.is_repeat)
    slow_mo_count = sum(1 for s in segments if s.speed_factor < 0.999)
    fx_count = sum(1 for s in segments if s.beat_effects)

    return EditPlan(
        preset_name=preset.name,
        music_path=audio.path,
        lyrics=director.lyrics if director else (), subtitle_style=director.style if director else (),
        music_duration=round(audio.duration, 4),
        bpm=audio.bpm,
        segments=segments,
        unique_clips_used=len(unique_used),
        repeated_clips_count=repeated_count,
        slow_mo_segments_count=slow_mo_count,
        transition_mode=transition_override,
        transition_duration=round(eff_trans_dur, 3),
        transition_intensity=round(eff_intensity, 3),
        beat_effects_enabled=beat_effects_enabled,
        apply_transitions_mode=apply_transitions_mode,
        beat_effects_segments_count=fx_count,
    )
