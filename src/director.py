"""Music-directed scheduling. Locks are exact shot starts, in seconds."""
from collections import Counter,defaultdict
from dataclasses import dataclass,replace
from math import ceil,floor
import random

from .models import EditPlan, EditSegment
from .structure import section_at, tune, window

TAGS = ("Eye contact","Smiling","Emotional expression","Romantic close-up","Hugging",
        "Forehead kiss","Kissing / lip-lock","Dancing","Walking together","Establishing shot")
INTIMATE = set(TAGS[:7])
# Base style, quiet/regular/high beat spacing, intensity, transition coverage, romantic weighting.
RULES = {
    "AI Romantic Music Director":("Golden Romance",(8,4,2),44,76,85),
    "Higgsfield Music Reactive":("Higgsfield Cinematic VFX",(4,2,1),78,87,25),
    "Romantic Lyrics Sync":("Rose Petal Romance",(8,4,4),40,72,95),
    "Emotional Love Story":("Dreamy Love Story Pro",(8,8,4),34,58,92),
    "Cinematic Music Director":("Hollywood Cinematic",(8,4,2),56,70,45),
    "DJ Bass Reactive Pro":("DJ Energy VFX",(4,2,1),90,85,10),
    "Bollywood Romantic Pro":("Bollywood Romantic",(8,4,2),62,82,80),
    "Wedding Music Director":("Wedding Cinematic Pro",(8,4,4),48,69,82),
    "Viral Reels Beat Sync":("Neon Music Video",(4,2,1),96,68,20),
    "Adaptive Cinematic VFX":("Luxury Film",(8,2,2),66,78,40),
    "Slow Romantic Unplugged Pro":("Magical Love",(8,8,4),22,55,99),
    "Intelligent Music Mashup":("Dark Cinematic",(8,2,1),81,73,30),
}


@dataclass(frozen=True)
class Options:
    enabled: bool = False
    beat: int = 50
    energy: int = 50
    bass: int = 50
    intensity: int = 55
    repeats: int = -1   # 0 = no repeats, -1 = unlimited
    minimum: float = .75
    maximum: float = 7.
    interval: int = 0
    transitions: int = 80
    romantic: int = 65
    crop: bool = True
    protect: bool = True
    reduced: bool = True
    shortage: str = "reuse"
    notes: tuple = ()   # (clip_id,tags,favourite,lock times)
    lyrics: tuple = ()
    style: tuple = ()
    profile: str = ""
    spacing: tuple = ()
    fixed: tuple = ()
    ordered: bool = False
    quality: float = .2
    smart_weight: float = 0.
    effects: int = 50
    motion: int = 50
    ramp: int = 25
    custom_slow: float = 1.
    custom_move: str = ""


def phase(audio,t):
    info = section_at(audio,t)
    if window(audio.drops,t-.08,t+.12):
        return "Drop"
    if info.get("kind")=="Drop" and not window(audio.drops,t-.60,t+.12):
        return "Rhythm"
    if info.get("climax") and info.get("kind")!="Drop":
        return "Climax"
    return info.get("kind","Rhythm")


def boundaries(audio,cfg,preset,locks):
    low,high = cfg.minimum,cfg.maximum
    if high<low:
        raise ValueError("Maximum clip length must be at least the minimum.")
    grid = cfg.spacing or RULES.get(preset,(None,(8,4,2)))[1]
    builds = [s["start"] for s in audio.sections if s["kind"]=="Build"]
    words = [a for a,_,_ in cfg.lyrics]
    evidence = dict(zip(audio.beat_times,audio.beat_confidence))
    phrases = audio.downbeats[::2]
    result = [0.]
    spans = {round(s.timeline_start,5):s.timeline_end for s in cfg.fixed}
    for stop in sorted(set(locks)|set(spans)|set(spans.values())|{audio.duration}):
        if stop==0:
            continue
        if stop<0 or stop>audio.duration:
            raise ValueError("A scene lock is outside the music duration.")
        while stop-result[-1]>.00005:
            t = result[-1]
            if round(t,5) in spans:
                if abs(spans[round(t,5)]-stop)>.00005:
                    raise ValueError("A scene lock falls inside a fixed clip.")
                result.append(stop)
                break
            remain = stop-t
            if remain<low-.0001:
                if len(result)==1 and stop==audio.duration:
                    result.append(stop)
                    break
                raise ValueError(f"Lock or track end at {stop:.3f}s conflicts with minimum duration. Reduce the minimum.")
            nmin,nmax = ceil((remain-.00001)/high),floor((remain+.00001)/low)
            if nmin>nmax:
                raise ValueError("Clip length bounds cannot fit between locks. Widen the duration range.")
            energy = audio.energy_at(t+.18)
            kind = phase(audio,t)
            level = 0 if energy<.33 else 2 if energy>.65 else 1
            if kind in ("Intro","Quiet","Outro"):
                level = 0
            if kind in ("Drop","Climax"):
                level = 2
            if cfg.profile and kind not in ("Intro","Outro","Quiet","Climax","Drop"):
                intensity = section_at(audio,t).get("intensity",energy)
                level = 2 if .6*energy+.4*intensity>.62 else 0 if .6*energy+.4*intensity<.3 else 1
            step = cfg.interval or grid[level]
            if not cfg.interval and not (cfg.profile=="Custom" and cfg.spacing):
                if kind=="Build":
                    step = 4 if energy<.45 else 2
                if cfg.intensity>72 and step>1 and kind!="Outro":
                    step //= 2
                elif cfg.intensity<36:
                    step = min(8,step*2)
                if kind=="Outro":
                    step = 8
            beats = window(audio.beat_times,t+.06,min(stop,t+high)+.001)
            target = beats[step-1] if len(beats)>=step else min(stop,t+high)
            if cfg.profile!="Custom" and not cfg.interval and (t in locks or kind in ("Quiet","Outro")):
                target = min(stop,t+high,max(target,t+min(high,3.5)))
            if cfg.profile!="Custom" and not cfg.interval and stop==audio.duration and remain<=high and kind in ("Quiet","Outro"):
                target=stop
            if cfg.profile:
                strength = cfg.beat/100*evidence.get(target,1.)
                nominal = min(stop,t+min(high,max(low,step*60/max(40,audio.bpm))))
                target = strength*target+(1-strength)*nominal
            candidates = [stop,target,t+low,t+high,*beats]
            if nmin:
                candidates.append(t+remain/nmin)
            if not cfg.interval:
                candidates += window(audio.drops,t+low,t+high+.001)
                candidates += window(builds,t+low,t+high+.001)
                if preset=="Romantic Lyrics Sync":
                    candidates += window(words,t+low,t+high+.001)
            def feasible(b):
                d = stop-b
                return (low-.00001<=b-t<=high+.00001 and d>=-.00001 and
                        (abs(d)<.00001 or ceil((d-.00001)/high)<=floor((d+.00001)/low)))
            def cost(b):
                value = abs(b-target)
                if cfg.profile:
                    confidence = evidence.get(b,0. if evidence else .5)
                    phrase = bool(window(phrases,b-.035,b+.035))
                    value -= cfg.beat/100*confidence*(.32+.45*phrase)
                    if b in audio.drops:
                        value -= .55
                    return value
                if cfg.interval:
                    return value
                if b in audio.drops and b<=target+.85:
                    value -= high
                if b<=target and phase(audio,b)=="Build" and kind!="Build":
                    value-=high*.6
                if window(audio.downbeats,b-.001,b+.001):
                    value -= .16
                if window(audio.strong_beats,b-.001,b+.001):
                    value -= cfg.beat*.004
                if preset=="Romantic Lyrics Sync" and window(words,b-.01,b+.01):
                    value -= .9
                return value
            result.append(round(min(filter(feasible,candidates),key=cost),5))
    return result


def build(audio,clips,preset,cfg,seed,mode,duration,intensity,beat_fx,apply_mode,selected,slow):
    from .edit_planner import choose_transition
    audio = tune(audio,cfg)
    rng = random.Random(seed)
    notes = {cid:(set(tags),fav) for cid,tags,fav,_ in cfg.notes}
    locks = {}
    lookup = {c.clip_id:c for c in clips}
    for cid,_,_,times in cfg.notes:
        for t in times:
            if cid not in lookup or t in locks or t>=audio.duration:
                raise ValueError(f"Invalid or conflicting scene lock at {t:.3f}s. Check the scene editor.")
            locks[t]=cid
    for shot in cfg.fixed:
        key = round(shot.timeline_start,5)
        if shot.clip_id not in lookup or (key in locks and locks[key]!=shot.clip_id):
            raise ValueError("A fixed clip is missing or conflicts with a scene lock.")
        locks[key] = shot.clip_id
    available = max(c.duration for c in clips)
    ceiling = available/(.55 if cfg.shortage=="slow" else 1.)
    if ceiling<cfg.minimum and cfg.shortage!="shorten":
        raise ValueError("Scenes are shorter than the minimum. Lower the minimum, enable slow motion or choose Shorten.")
    if ceiling>=cfg.minimum:
        cfg = replace(cfg,maximum=min(cfg.maximum,ceiling))
    cuts = boundaries(audio,cfg,preset.name,locks)
    # For locked actions prefer playing the complete source when it can fit.
    for i,start in enumerate(cuts[:-2]):
        if cfg.profile or start not in locks or cuts[i+1] in locks:
            continue
        natural = start+lookup[locks[start]].duration
        if (cfg.minimum<=natural-start<=cfg.maximum and
                cfg.minimum<=cuts[i+2]-natural<=cfg.maximum):
            cuts[i+1]=round(natural,5)
    reserved = Counter(locks.values())
    cap = cfg.repeats+1 if cfg.repeats>=0 else len(cuts)
    if any(count>cap for count in reserved.values()):
        raise ValueError("Locked shots exceed the repetition limit.")
    uses,starts = Counter(),defaultdict(list)
    segs = []
    order = {c.clip_id:i for i,c in enumerate(clips)}
    previous = None
    for start,end in zip(cuts,cuts[1:]):
        length = end-start
        idx = len(segs)
        kind = phase(audio,start)
        if end==audio.duration and kind not in ("Drop","Climax"):
            kind="Outro"
        energy = audio.energy_at((start+end)/2)
        highlight = kind in ("Drop","Climax","Chorus?")
        level = "calm" if kind in ("Intro","Outro","Quiet") else "high" if highlight or energy>.67 else "calm" if energy<.32 else "mid"
        emotional = level=="calm" or preset.name=="Romantic Lyrics Sync"
        locked = start in locks
        if locked:
            choice = lookup[locks[start]]
            reserved[choice.clip_id]-=1
        else:
            candidates = [c for c in clips if uses[c.clip_id]+reserved[c.clip_id]<cap]
            if not candidates:
                if cfg.shortage=="shorten" and not sum(reserved.values()):
                    break
                raise ValueError("Not enough scenes within the repeat limit. Allow more repeats, shorten output or add footage.")
            unreserved=[c for c in candidates if not reserved[c.clip_id]]
            candidates=unreserved or candidates
            enough=[c for c in candidates if c.duration+.001>=length*(.55 if cfg.shortage=="slow" else 1.)]
            candidates=enough or candidates
            def score(c):
                tags,fav = notes.get(c.clip_id,(set(),False))
                fit = min(1.,c.duration/length)
                val = (4.5 if highlight else 2.1)*c.quality_score + fit*3
                if cfg.smart_weight and c.analysis:
                    from .smart import bonus
                    val += cfg.smart_weight*bonus(c,cfg.profile,energy,previous)
                val += .6*c.sharpness-abs(c.brightness-.48)
                val += (c.motion_score+c.camera_motion*.5)*(1.4 if level=="high" else -.85)
                val += 1.3*fav + .35*any(a[-1] for a in c.track)
                if emotional and INTIMATE & tags:
                    val += 4*cfg.romantic/100
                if "Dancing" in tags and level=="high":
                    val += 2
                if "Establishing shot" in tags and kind in ("Intro","Outro"):
                    val += 2.8
                if "Walking together" in tags and kind=="Build":
                    val += 1.6
                if previous:
                    if previous.clip_id==c.clip_id:
                        val -= 20
                    elif previous.source_path==c.source_path:
                        val -= .45
                    if previous.signature and c.signature:
                        diff = sum(abs(a-b) for a,b in zip(previous.signature,c.signature))/len(c.signature)
                        val -= max(0.,2.4-diff*.1)
                    val -= abs(previous.brightness-c.brightness)*.5
                return val-uses[c.clip_id]*3+rng.random()*.28
            if cfg.ordered:
                cursor = order[previous.clip_id]+1 if previous else 0
                choice = min(candidates,key=lambda c:(order[c.clip_id]-cursor)%len(clips))
            else:
                choice = max(candidates,key=score)
        cid = choice.clip_id
        tags,fav = notes.get(cid,(set(),False))
        important = bool(tags & INTIMATE or locked)
        faces = any(b[-1] for b in choice.track)
        protected = important or (cfg.protect and faces)
        speed = 1.
        if cfg.shortage=="slow" or (slow and preset.allow_slow_motion and emotional):
            speed = max(.55,min(1.,choice.duration/length))
        if length*speed>choice.duration+.001:
            if cfg.shortage=="shorten" and not locked and not sum(reserved.values()):
                end = start+choice.duration
                length = choice.duration
                cuts = []
            else:
                raise ValueError(f"Scene at {start:.2f}s cannot cover its shot. Reduce maximum clip duration, allow more repeats or choose slow motion.")
        slack = max(0,choice.duration-length*speed)
        source = choice.start_time
        if starts[cid]:
            source = max([source+slack*f for f in (0,.25,.5,.75,1)],
                         key=lambda x:min(abs(x-v) for v in starts[cid]))
        elif not important:
            source += slack*.18
        starts[cid].append(source)
        bass = [max(start,v) for v in window(audio.bass_hits,start-.00001,end-.00001)]
        strong = [max(start,v) for v in window(audio.strong_beats,start-.00001,end-.00001)]
        fx = ["bass_zoom"] if beat_fx and bass and level=="high" and not protected and kind!="Drop" else []
        times = [j*.1 for j in range(int(length*10)+2)]
        segs.append(EditSegment(idx,cid,choice.source_path,choice.scene_index,source,
            min(choice.duration,length*speed),start,end,speed,"cut",0,level,energy,bool(uses[cid]),
            beat_effects=fx,segment_beats=window(audio.beat_times,start,end),bass_hits=bass,
            strong_beats=strong,section=kind,tags=tuple(sorted(tags)),locked=locked,protected=protected,
            track=choice.track if cfg.crop else [],source_ratio=choice.source_width/max(1,choice.source_height),
            tempo=section_at(audio,start).get("bpm",audio.bpm),vfx_times=times,
            vfx_energy=[audio.energy_at(start+j) for j in times]))
        previous=choice
        uses[cid]+=1
        if not cuts:
            break
    if not segs:
        raise ValueError("No usable scenes.")
    last=""
    for i,(s,n) in enumerate(zip(segs,segs[1:])):
        enabled = apply_mode!="selected" or (i in selected if selected is not None else i%2==0)
        freq = cfg.transitions/100
        if cfg.transitions not in (0,100):
            freq *= 1.65 if n.section in ("Drop","Climax") else .6+.8*n.energy_value
        if not enabled or rng.random()>=freq:
            s.has_transition_enabled=False
            continue
        requested = mode
        if mode=="auto":
            if n.section in ("Drop","Climax"):
                requested = rng.choice(["cross_zoom","whip_pan","spin","radial_blur"])
            elif n.section=="Build":
                requested = "zoom_in"
            elif n.energy_level=="calm" or s.energy_level=="calm":
                requested = "cross_dissolve"
        if (s.protected or n.protected) and requested!="cut" and cfg.protect:
            requested = "cross_dissolve"
        trans,d = choose_transition(preset,s.energy_level,n.energy_level,s.timeline_duration,
                                     n.timeline_duration,requested,duration,rng,last)
        if cfg.reduced and trans=="fade_to_white":
            trans="cross_dissolve"
        s.transition_to_next,s.transition_duration = trans,d
        last=trans
    return EditPlan(preset.name,audio.path,segs[-1].timeline_end,audio.bpm,segs,len(uses),
        sum(s.is_repeat for s in segs),sum(s.speed_factor<1 for s in segs),mode,
        duration or preset.transition_duration,intensity,beat_fx,apply_mode,sum(bool(s.beat_effects) for s in segs),
        intelligent=True,lyrics=cfg.lyrics,subtitle_style=cfg.style)
