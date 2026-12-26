"""Style-specific scoring and scheduling on the Studio director's editable shot grid."""
from copy import deepcopy
from dataclasses import dataclass, replace
from random import Random
from .director import build
from .presets import get_preset
from .timeline import problems


@dataclass(frozen=True)
class Style:
    base: str
    spacing: tuple
    minimum: float
    maximum: float
    transitions: int
    effects: int
    motion: int
    ramp: int
    priority: int
    moves: str
    blends: str
    slow: float


STYLES = {
    "Romantic": Style("Romantic Cinematic",(10,6,4),1.5,6,58,26,32,0,92,"in float out","cross_dissolve smooth_fade",.85),
    "Romantic Unplugged": Style("Romantic Unplugged",(14,8,6),2,9,32,12,16,0,84,"float out","smooth_fade cross_dissolve",.93),
    "Cinematic": Style("Hollywood Cinematic",(8,4,2),.9,6,48,52,54,28,40,"push arc_l pull","cinematic_blur cross_zoom",.88),
    "Emotional": Style("Emotional Slow Motion",(12,8,4),1.7,8,40,20,24,0,100,"focus in","dreamy_blur cross_dissolve",.72),
    "EDM": Style("DJ Beat Sync",(4,2,1),.32,3,65,83,68,60,0,"crash_in yoyo","zoom_in spin radial_blur",1),
    "DJ Mashup": Style("DJ Bass Reactive Pro",(6,3,1),.4,4,57,74,57,42,10,"whip push","whip_pan rgb_glitch cross_zoom",1),
    "Movie Trailer": Style("Cinematic Trailer",(14,5,1),.45,8,46,75,65,45,24,"in push vertigo","dip_to_black cross_zoom",.78),
    "Action": Style("DJ Energy VFX",(3,2,1),.35,2.8,40,76,72,84,0,"hand whip crash_in","whip_pan motion_blur",.8),
    "Luxury": Style("Luxury Film",(12,7,5),2,7,22,19,30,0,44,"arc_r float push","smooth_fade cross_dissolve",.9),
    "Social Media Reels": Style("Instagram Reels",(4,3,2),.45,2.5,52,62,58,40,30,"push pull yoyo","zoom_in slide_left",.93),
    "Custom": Style("Cinematic Music Director",(8,4,2),.6,6,50,45,45,25,50,"in out push","cross_dissolve cross_zoom",1),
}


def generate(audio, clips, name, options, seed, mix, previous=None, transition="auto",
             transition_duration=.45, slow=True, cancel=None):
    style = STYLES[name]
    if name=="Custom":
        style = replace(style,spacing=options.spacing or style.spacing,
                        moves=options.custom_move or style.moves,slow=options.custom_slow)
    if previous and previous.track_flags.get("V1",{}).get("lock"):
        raise ValueError("Unlock V1 before generating an edit.")
    fixed = [s for s in previous.segments if s.locked or s.pinned or
             (options.smart_weight and (s.user_edited or s.edits.get("stack") or s.edits.get("velocity")))] if previous else []
    tagged = {cid for cid,_,_,times in options.notes if times}
    keep = tagged | {s.clip_id for s in fixed}
    if options.smart_weight:
        if previous and any(s.gap for s in previous.segments):
            raise ValueError("Fill manual gaps before smart generation.")
        if not all(c.analysis for c in clips):
            raise ValueError("Run Smart Analysis on all imported footage first.")
        clips=[c for c in clips if c.clip_id in keep or c.analysis.get("review")!="Exclude"]
    sources = [c for c in clips if c.clip_id in keep or
               (options.smart_weight and c.analysis.get("review")=="Include") or
               (c.duration >= max(.18,options.minimum*.55) and c.quality_score>=options.quality)]
    if not fixed and audio.duration+.0001 < options.minimum:
        raise ValueError("The track is shorter than the minimum shot duration.")
    if not sources:
        raise ValueError("No suitable footage. Lower the quality threshold or minimum duration.")
    if cancel and cancel.is_set():
        raise RuntimeError("Cancelled")
    cfg = replace(options,enabled=True,profile=name,spacing=style.spacing,fixed=tuple(fixed),
                  shortage="slow" if slow else "reuse")
    plan = build(audio,sources,get_preset(style.base),cfg,seed,transition,transition_duration,
                 cfg.effects/100,True,"every",None,slow)
    rng = Random(seed)
    plan.edited = True
    plan.profile = name
    plan.mix = dict(mix)
    if previous:
        plan.layers = deepcopy(previous.layers)
        plan.track_flags = deepcopy(previous.track_flags)
    last_fx, last_motion, last_flash = "", -10., -10.
    frozen = {round(s.timeline_start,5):s for s in fixed}
    for i,s in enumerate(plan.segments):
        if cancel and cancel.is_set():
            raise RuntimeError("Cancelled")
        t = s.timeline_start
        if round(t,5) in frozen:
            old = frozen[round(t,5)]
            if abs(old.timeline_end-s.timeline_end)>.001:
                raise ValueError("Locked shot conflicts with duration limits.")
            plan.segments[i] = replace(deepcopy(old),index=i)
            continue
        impact = s.section in ("Drop","Climax") or s.energy_level=="high"
        calm = s.energy_level=="calm"
        power = min(.85, cfg.effects/100*(.45+.6*s.energy_value+.25*impact))
        s.beat_effects = []
        s.edits.update(camera="",vfx=[],intensity=round(min(78,cfg.motion*(.45+.55*s.energy_value))),
                       blur=0,transition_intensity=power,beat_strength=power)
        if name=="Custom":
            s.edits.pop("vfx")
        if slow and calm and style.slow<1 and not s.locked and not s.protected:
            s.speed_factor = min(s.speed_factor,style.slow)
            s.source_duration = s.speed_factor*s.timeline_duration
        if cfg.motion and t-last_motion>=max(.65,2.8-cfg.motion/32) and not s.protected:
            moves = style.moves.split()
            if len(moves)>1 and i:
                moves = [key for key in moves if key!=plan.segments[i-1].edits.get("camera")]
            move = "in" if calm and name=="Movie Trailer" else rng.choice(moves)
            s.edits.update(camera=move,blur=min(36,round(power*40)) if impact else 0)
            last_motion=t
        if not s.protected and not calm and (s.segment_beats or s.bass_hits):
            choices = []
            if name=="Action" and cfg.effects and impact and i%3==1:
                choices.append("camera_shake")
            if impact and cfg.ramp and s.timeline_duration>=.48 and rng.random()<cfg.ramp/100:
                choices.append("speed_ramp")
            if impact and cfg.effects and not cfg.reduced and t-last_flash>=4 and name in ("EDM","Movie Trailer","Custom"):
                choices.append("beat_flash")
            if cfg.effects and s.bass_hits:
                choices.append("bass_zoom")
            if cfg.effects and impact and name in ("Action","DJ Mashup","Custom"):
                choices.append("camera_shake")
            choices = [k for k in choices if k!=last_fx]
            if choices:
                key = choices[0]
                s.beat_effects = [key]
                s.edits["beat"] = False
                s.edits["beat_strength"] = cfg.ramp/100 if key=="speed_ramp" else power
                if key=="beat_flash":
                    last_flash=t
                last_fx = key
            else:
                last_fx = ""
    last = ""
    for i,s in enumerate(plan.segments):
        if i==len(plan.segments)-1:
            s.transition_to_next,s.transition_duration = "cut",0.
            continue
        nxt = plan.segments[i+1]
        if s.transition_to_next!="cut":
            if transition=="auto" and round(s.timeline_start,5) not in frozen:
                pool = style.blends.split()
                if nxt.energy_level=="calm" or s.protected or nxt.protected:
                    pool = ["cross_dissolve","smooth_fade"]
                s.transition_to_next = rng.choice([k for k in pool if k!=last] or pool)
            cap = .4*min(s.timeline_duration,nxt.timeline_duration)
            s.transition_duration = min(cap,s.transition_duration)
            if s.transition_duration < .09:
                s.transition_to_next,s.transition_duration = "cut",0.
        last = s.transition_to_next
    seen = set()
    for s in plan.segments:
        s.is_repeat = s.clip_id in seen
        seen.add(s.clip_id)
    plan.unique_clips_used = len(seen)
    plan.repeated_clips_count = len(plan.segments)-len(seen)
    plan.slow_mo_segments_count = sum(s.speed_factor<1 for s in plan.segments)
    plan.beat_effects_segments_count = sum(bool(s.beat_effects) for s in plan.segments)
    issues = problems(plan,sources)
    if issues or abs(plan.music_duration-audio.duration)>.001:
        raise ValueError(issues[0] if issues else "Incomplete music coverage")
    return plan
