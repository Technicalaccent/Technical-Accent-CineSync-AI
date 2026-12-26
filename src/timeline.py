"""Timeline operations on copies of the existing beat-synchronized EditPlan."""
from copy import deepcopy
from dataclasses import replace
import random

from .models import EditPlan,EditSegment
from .structure import window
from .visual import compatible
from .director import INTIMATE


def snap(t,plan,audio,beats=True,edges=True,tolerance=.095):
    values=[t]
    if beats:
        values+=window(audio.beat_times,t-tolerance,t+tolerance)
    if edges:
        values.extend(s.timeline_start for s in plan.segments if abs(t-s.timeline_start)<=tolerance)
        for c in plan.layers:
            values.extend(edge for edge in (c["start"],c["start"]+c["length"]) if abs(t-edge)<=tolerance)
    return min(values[1:],key=lambda v:abs(v-t),default=t)


def retime(plan,audio):
    for i,s in enumerate(plan.segments):
        s.index=i
        a,b=s.timeline_start,s.timeline_end
        if b-a<.08 or abs(a-(plan.segments[i-1].timeline_end if i else 0))>.0001:
            raise ValueError("The edit leaves a gap, overlap or shot shorter than 80 ms.")
        for attr,key in (("segment_beats","beat_times"),("bass_hits","bass_hits"),("strong_beats","strong_beats")):
            setattr(s,attr,window(getattr(audio,key),a,b))
        s.energy_value=audio.energy_at((a+b)/2)
        if "end" in s.edits:s.edits["end"]=min(b-a,s.edits["end"])
        if s.edits.get("start",0)>=s.edits.get("end",b-a):
            raise ValueError("Animation starts after the new clip end. Adjust its timing first.")
        s.vfx_times=[j*.1 for j in range(int((b-a)*10)+2)]
        s.vfx_energy=[audio.energy_at(a+t) for t in s.vfx_times]
        if s.transition_to_next!="cut" and i+1<len(plan.segments):
            s.transition_duration=min(s.transition_duration,.8*min(b-a,plan.segments[i+1].timeline_duration))
    if abs(plan.total_duration-plan.music_duration)>.0001:
        raise ValueError("This edit would change music duration.")
    plan.beat_effects_segments_count=sum(bool(s.beat_effects) for s in plan.segments)
    plan.slow_mo_segments_count=sum(s.speed_factor<1 for s in plan.segments)
    plan.unique_clips_used=len({s.clip_id for s in plan.segments if not s.gap})
    plan.edited=True
    return plan


def assign(s,scene,notes):
    s.clip_id=scene.clip_id
    s.source_path=scene.source_path
    s.scene_index=scene.scene_index
    s.source_start=scene.start_time
    s.source_duration=min(scene.duration,s.timeline_duration)
    s.speed_factor=1.
    s.source_ratio=scene.source_width/max(scene.source_height,1)
    s.track=scene.track
    s.tags=notes.get(scene.clip_id,((),False,()))[0]
    s.protected=bool(INTIMATE.intersection(s.tags) or any(b[-1] for b in scene.track))
    s.gap=False


def manual(audio,scenes,preset,notes):
    plan=EditPlan(preset,audio.path,audio.duration,audio.bpm)
    start=0.
    for c in scenes:
        end=min(start+c.duration,audio.duration)
        if end-start<.08:continue
        s=EditSegment(len(plan.segments),c.clip_id,c.source_path,c.scene_index,c.start_time,end-start,start,end,transition_to_next="cut")
        assign(s,c,notes)
        plan.segments.append(s)
        start=end
        if start>=audio.duration:break
    if start<audio.duration:
        if audio.duration-start<.08 and plan.segments:
            plan.segments[-1].timeline_end=audio.duration
        else:
            plan.segments.append(EditSegment(len(plan.segments),"","",0,0,0,start,audio.duration,gap=True,transition_to_next="cut"))
    return retime(plan,audio)


def problems(plan,scenes):
    bounds={c.clip_id:c.end_time for c in scenes}
    issues=[]
    for s in plan.segments:
        if s.gap:
            issues.append(f"Gap at clip {s.index+1}. Replace or split it.")
        elif (s.source_start+s.timeline_duration*s.speed_factor>bounds.get(s.clip_id,float("inf"))+.045
              or s.source_duration+.045<s.timeline_duration*s.speed_factor):
            issues.append(f"Clip {s.index+1} needs more footage. Trim, slow down or replace it.")
    return issues


def change(original,audio,indices,op,value=None,scenes=(),notes=None):
    """Never mutate the current plan when an operation fails validation."""
    plan=deepcopy(original)
    rows=plan.segments
    ids=sorted(set(indices))
    if not ids:raise ValueError("Select a timeline clip first.")
    notes=notes or {}
    def allowed(s):
        if s.locked or s.pinned:
            raise ValueError(f"Unlock clip {s.index+1} first.")
    if op in ("lock","pin"):
        attr="locked" if op=="lock" else "pinned"
        for i in ids:
            setattr(rows[i],attr,not getattr(rows[i],attr))
        return retime(plan,audio)
    if op=="move":
        if value in ids:return plan
        order=[i for i in range(len(rows)) if i not in ids]
        dest=order.index(value)+(value>ids[0])
        order[dest:dest]=ids
        old=deepcopy(rows)
        for i,j in enumerate(order):
            if i==j:continue
            allowed(rows[i])
            a,b=rows[i].timeline_start,rows[i].timeline_end
            if old[j].protected and abs(old[j].timeline_duration-(b-a))>.001:
                raise ValueError("Moving this protected scene would change its length.")
            rows[i]=replace(old[j],timeline_start=a,timeline_end=b)
            rows[i].source_duration=(b-a)*rows[i].speed_factor
    elif op=="boundary":
        i=ids[0]
        if i+1>=len(rows):raise ValueError("The end of the music is fixed.")
        left,right=rows[i:i+2]
        allowed(left);allowed(right)
        if left.protected or right.protected:raise ValueError("Protected action. Unprotect before trimming.")
        left.timeline_end=right.timeline_start=value
        for shot in (left,right):
            shot.source_duration=shot.timeline_duration*shot.speed_factor
    else:
        for i in reversed(ids):
            s=rows[i]
            if op=="regenerate" and (s.protected or s.locked or s.pinned):continue
            allowed(s)
            if s.gap and op not in ("split","replace","regenerate"):raise ValueError("Fill this gap first.")
            if s.protected and op in ("delete","split","duplicate","trim","replace"):
                raise ValueError("Protected action. Use Toggle protection before cutting or replacing it.")
            if op=="effect" and s.protected:
                kind,key=value.split("-",1)
                if ((kind=="camera" and key not in ("in","out","float","focus")) or
                    (kind=="vfx" and key not in ("soft","bloom","sun","pink","vignette","diffusion")) or
                    kind in ("beat","speed")):
                    raise ValueError("This effect is restricted on protected scenes. Choose a gentle move or soft lighting.")
            if op=="protect":
                s.protected=not s.protected
                if s.protected:
                    s.beat_effects=[]
                    for k in (i-1,i):
                        if k>=0 and not rows[k].locked and not rows[k].pinned and rows[k].transition_to_next!="cut":rows[k].transition_to_next="cross_dissolve"
            elif op=="delete":
                s.gap=True
                s.edits={}
                s.transition_to_next="cut"
            elif op in ("duplicate","split"):
                cut=(s.timeline_start+s.timeline_end)/2 if op=="duplicate" else value
                if not s.timeline_start+.079<cut<s.timeline_end-.079:
                    raise ValueError("Seek inside the selected clip before splitting.")
                right=deepcopy(s)
                right.timeline_start=cut
                s.timeline_end=cut
                s.source_duration=s.timeline_duration*s.speed_factor
                if op=="split":right.source_start+=s.source_duration
                right.source_duration=right.timeline_duration*right.speed_factor
                s.transition_to_next="cut"
                rows.insert(i+1,right)
            elif op=="trim":
                a,b=value
                if a<0 or b<=a:raise ValueError("Choose an increasing source range.")
                speed=(b-a)/s.timeline_duration
                if not .25<=speed<=2:raise ValueError("Fitting that trim requires speed outside 25–200%. Move a boundary first.")
                s.source_start=a;s.source_duration=b-a;s.speed_factor=speed
            elif op=="regenerate":
                choices=[c for c in scenes if c.clip_id!=s.clip_id and c.duration>=s.timeline_duration and not notes.get(c.clip_id,((),False,()))[2]]
                if not choices:continue
                assign(s,max(choices,key=lambda c:c.quality_score+.4*notes.get(c.clip_id,((),False,()))[1]+random.random()*.35),notes)
            elif op=="replace":
                assign(s,value,notes)
            elif op=="settings":
                s.edits=deepcopy(value)
            elif op=="paste":
                s.edits,s.transition_to_next,s.transition_duration,s.beat_effects=deepcopy(value)
                s.has_transition_enabled=s.transition_to_next!="cut"
            elif op=="effect":
                kind,key=value.split("-",1)
                if kind=="transition":
                    if key not in ("cut","cross_dissolve") and (s.protected or (i+1<len(rows) and rows[i+1].protected)):raise ValueError("Use a dissolve or cut beside protected footage.")
                    if i==len(rows)-1 and key!="cut":raise ValueError("A transition needs a following shot.")
                    s.transition_to_next=key
                    s.has_transition_enabled=key!="cut"
                    s.transition_duration=s.transition_duration or plan.transition_duration or .5
                elif kind=="vfx":
                    layers=list(s.edits.get("vfx",plan.visual_marks.get(i,())))
                    if not compatible(layers,key):raise ValueError("Choose distinct compatible layers. Limit three, one particle field and one distortion.")
                    s.edits["vfx"]=layers+[key]
                elif kind=="speed":
                    s.speed_factor=.5 if key=="half" else .75
                    s.source_duration=s.timeline_duration*s.speed_factor
                elif kind=="beat":
                    s.beat_effects=list(dict.fromkeys(s.beat_effects+[key]))
                    s.edits["beat"]=True
                else:s.edits[kind]=key
            elif op=="transition":
                s.transition_duration=value
            else:raise ValueError(op)
    for i,row in enumerate(rows):
        if i>=len(original.segments) or row!=original.segments[i]:
            row.user_edited=True
    return retime(plan,audio)
