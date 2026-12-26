"""Optional music-driven finishing passes. Explicitly applied after a plan exists."""
from copy import deepcopy
from random import Random
from .cinema import node
from .structure import window

# Grade, camera, overlay, transition, seconds, blend probability, movement, velocity.
PACKS = {
    "Romantic Cinema": ("Romantic warm","Floating push","Warm leak","cross_dissolve",.84,.75,.35,"Normal"),
    "Romantic Unplugged": ("Natural cinema","Slow zoom","Grain","smooth_fade",1.25,.44,.24,"Normal"),
    "Love Story": ("Soft pink","Romantic drift","Vignette","dreamy_blur",.94,.58,.36,"Normal"),
    "Hollywood Trailer": ("Studio contrast","Trailer impact","Radial streak","shutter",.36,.53,.75,"Slow entry"),
    "DJ Energy": ("Neon cyberpunk","Snap zoom","RGB offset","whip_right",.27,.73,.68,"Normal"),
    "Action Cinema": ("High contrast action","Handheld","Analog noise","motion_blur",.29,.6,.73,"Impact acceleration"),
    "Luxury Film": ("Luxury gold","Arc glide","Soft light","soft_glow",.72,.38,.45,"Normal"),
    "Dream Cinema": ("Dreamy pastel","Breathing","Bokeh field","soft_glow",.98,.64,.53,"Normal"),
    "Retro Film": ("Vintage cinema","Micro shake","Scratches","film_burn",.55,.57,.3,"Normal"),
    "Social Media Viral": ("Teal and orange","Crash zoom","Lens star","zoom_blur",.32,.78,.62,"Accelerate"),
}


def finish(plan,audio,name,seed=42,frequency=.65,cooldown=1.5,amount=.7,reduced=True):
    if plan.track_flags.get("V1",{}).get("lock"):
        raise ValueError("Unlock V1 before applying a pack.")
    look,move,overlay,transition,duration,rate,motion,speed=PACKS[name]
    result=deepcopy(plan)
    if amount<=0:return result
    result.edited=True
    rng=Random(seed)
    last=-100.
    prior=""
    previous_transition=""
    confidence=dict(zip(audio.beat_times,audio.beat_confidence))
    def supported(t):
        return any(confidence.get(v,0)>=.6 for v in window(audio.beat_times,t-.11,t+.11))
    for i,s in enumerate(result.segments):
        if s.locked or s.pinned or s.protected or s.gap:continue
        t=s.timeline_start
        strength=amount*min(1.,.52+.4*s.energy_value+.22*(s.section in ("Chorus?","Climax","Drop")))
        stack=[n for n in s.edits.get("stack",[]) if not n.get("pack")]
        stack.append(node("grade/"+look,strength=amount,pack=name,seed=seed+i))
        stack.append(node("move/"+move,strength=motion*strength,pack=name))
        stack.append(node("overlay/"+overlay,strength=.42*strength,pack=name,seed=seed+i))
        beats=[v for v in window(audio.beat_times,t+.18,s.timeline_end-.18) if confidence.get(v,0)>=.65]
        kicks=[v for v in window(audio.kicks,t+.18,s.timeline_end-.18) if supported(v)]
        bass=[v for v in s.bass_hits if t+.18<=v<=s.timeline_end-.18 and supported(v)]
        candidates=[]
        if kicks:candidates.append(("move/Impact shake",kicks[0]))
        if bass:candidates.append(("move/Snap zoom",bass[0]))
        if beats and s.section in ("Drop","Climax"):
            candidates.append(("move/Trailer impact",beats[0]))
            if not reduced:candidates.append(("overlay/Impact light",beats[0]))
        rng.shuffle(candidates)
        if rng.random()<frequency:
            for uid,event in candidates:
                if uid==prior or event-last<max(cooldown,1. if reduced else 2.):continue
                flash=uid=="overlay/Impact light"
                start=max(0.,event-t-(0 if flash else .18))
                stack.append(node(uid,start=start,duration=.36,strength=strength*.65,
                                  keys=[[0,1],[1,0]] if flash else [[0,0],[.5,1],[1,0]],pack=name))
                last,prior=event,uid
                break
        if len(stack)>12:raise ValueError("Remove some nodes before applying a pack.")
        s.edits["stack"]=stack
        if s.edits.get("velocity",{}).get("pack"):
            s.edits.pop("velocity")
        if speed!="Normal" and s.section in ("Build","Drop","Climax") and "velocity" not in s.edits:
            spec={"mode":speed,"ease":"Smoothstep","pack":name}
            if speed=="Impact acceleration" and beats:
                # Raise the slope of source position around the strongest central pulse.
                center=min(beats,key=lambda b:abs(b-t-s.timeline_duration*.5))
                u=(center-t)/s.timeline_duration
                span=min(.12,u*.45,(1-u)*.45)
                reach=span*(1+strength)
                spec.update(mode="Custom velocity",ease="Linear",keys=[
                    [0.,0.],[u-span,u-reach],[u+span,u+reach],[1.,1.]])
            s.edits["velocity"]=spec
        if i+1==len(result.segments):continue
        nxt=result.segments[i+1]
        if nxt.locked or nxt.protected or nxt.pinned:continue
        cut=s.timeline_end
        snare=bool(window(audio.snares,cut-.105,cut+.105)) and supported(cut)
        if rng.random()<rate*frequency or (snare and frequency>0):
            key="cross_dissolve" if nxt.energy_level=="calm" else transition
            if key==previous_transition:key="smooth_fade" if key=="cross_dissolve" else "cross_dissolve"
            if snare and nxt.energy_level!="calm" and previous_transition!="whip_left":key="whip_left"
            span=min(duration*(.7 if snare else 1),.4*min(s.timeline_duration,nxt.timeline_duration),
                     (60/max(35,s.tempo or audio.bpm))*(.8 if snare else 2.3))
            if span>=.09:
                s.transition_to_next=key
                s.transition_duration=span
                s.edits["transition_intensity"]=strength
                s.has_transition_enabled=True
                previous_transition=key
    return result
