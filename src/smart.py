"""Sampled scene evidence, source-local cache and optional editorial ranking."""
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import re
import cv2 as cv
import numpy as np
from .models import SceneClip
from .tracking import detector, subjects
from .project import write_json


def observe(frame, gray, previous, time):
    h,w=gray.shape
    boxes=detector().boxes(gray)
    faces=[[x/w,y/h,(x+a)/w,(y+b)/h] for x,y,a,b in boxes]
    bounds=subjects(frame,gray,boxes)
    delta=float(cv.absdiff(previous,gray).mean()) if previous is not None else None
    return dict(time=time,faces=faces,bounds=bounds,light=float(gray.mean()/255),
                contrast=float(gray.std()/255),delta=delta,
                fingerprint=cv.resize(gray,(6,4),interpolation=cv.INTER_AREA).ravel().tolist())


def measure(c):
    d=c.analysis
    rows=d["samples"]
    lights=[x["light"] for x in rows]
    points=[((b[0]+b[2])/2,(b[1]+b[3])/2) for x in rows if (b:=x["bounds"])]
    shifts=[(x-a,y-b) for (a,b),(x,y) in zip(points,points[1:])]
    boxes=[max((f[3]-f[1] for f in x["faces"]),default=0) for x in rows]
    d.update(contrast=float(np.mean([x["contrast"] for x in rows])),
             black=sum(y<.035 for y in lights)/len(rows),
             exposure=float(np.mean([max(0,1-2*abs(y-.5)) for y in lights])),
             frozen=sum(x["delta"]<1.2 for x in rows[1:])/max(1,len(rows)-1),
             stability=1-min(1,c.camera_motion),visibility=sum(x>0 for x in boxes)/len(rows),
             face_size=float(np.median(boxes)),composition=float(np.mean(
                 [1-min(1,np.hypot(x-.5,y-.45)*1.5) for x,y in points])) if points else .35,
             dx=float(np.mean([x for x,y in shifts])) if shifts else 0.,
             travel=float(np.mean([np.hypot(x,y) for x,y in shifts])) if shifts else 0.)
    warnings=[]
    for flag,condition in [("Blur / low detail",c.sharpness<.12),("Black",d["black"]>0),
                            ("Dark",min(lights)<.12),("Bright",max(lights)>.9),
                            ("Static / frozen",d["frozen"]>.65)]:
        if condition:warnings.append(flag)
    d["warnings"]=warnings


def quality(c,detail=.35):
    d=c.analysis
    tech=min(1,c.source_height/720,c.source_width/720)*min(1,c.source_fps/24)
    base=.32*d["exposure"]+.24*min(1,d["contrast"]*5)+.24*d["stability"]+.2*tech
    score=detail*c.sharpness+(1-detail)*base-.4*d["black"]-.13*d["frozen"]
    return round(min(1,max(0,score)),4)


def duplicates(clips):
    # Coarse temporal fingerprint, then compare all 72 cells before flagging.
    groups={}
    for c in clips:
        d=c.analysis
        if not d:continue
        d.pop("duplicate",None)
        rows=d["samples"]
        sig=np.array([rows[i]["fingerprint"] for i in (0,len(rows)//2,-1)],np.float32)
        key=tuple((sig.mean(axis=1)//8).astype(int))
        group=groups.setdefault(key,[])
        for other,ref in group:
            if abs(other.duration-c.duration)<.25 and np.abs(sig-ref).mean()<3:
                d["duplicate"]=other.clip_id
                break
        else:
            if len(group)<32:group.append((c,sig))


def scan(videos,root,threshold,minimum,cancel,progress):
    from .video_analyzer import detect_scenes_for_video
    root=Path(root)
    root.mkdir(parents=True,exist_ok=True)
    result={}
    for i,v in enumerate(videos):
        if cancel.is_set():raise RuntimeError("Analysis cancelled.")
        stat=Path(v.path).stat()
        stamp=(3,v.path,stat.st_size,stat.st_mtime_ns,threshold,minimum,detector().status)
        key=hashlib.sha256(repr(stamp).encode()).hexdigest()
        entry=root/key
        meta=entry/"scenes.json"
        def report(f):
            progress("Analyzing "+Path(v.path).name,(i+f)/len(videos))
        report(0)
        try:
            clips=[SceneClip(**row) for row in json.loads(meta.read_text(encoding="utf8"))]
            if not clips or any(c.source_path!=v.path or not c.thumbnail_path or
                    Path(c.thumbnail_path).parent!=entry or not Path(c.thumbnail_path).is_file()
                    or not c.analysis.get("samples") for c in clips):
                raise ValueError("Stale analysis")
        except (OSError,ValueError,TypeError,KeyError):
            clips=detect_scenes_for_video(v,str(entry),threshold,minimum,cancel,True,report)
            for c in clips:
                measure(c)
                c.quality_score=quality(c)
            if cancel.is_set():raise RuntimeError("Analysis cancelled.")
            write_json(meta,[asdict(c) for c in clips])
        result[v.path]=clips
        report(1)
    duplicates([c for group in result.values() for c in group])
    return result


def clear(root,cancel):
    count=0
    for folder in Path(root).glob("*"):
        if not re.fullmatch("[0-9a-f]{64}",folder.name) or not folder.is_dir() or folder.resolve().parent!=Path(root).resolve():continue
        for file in folder.iterdir():
            if cancel.is_set():raise RuntimeError("Cancelled.")
            if re.fullmatch(r"scenes\.json|[a-f0-9]{8}_s\d+\.jpg",file.name) and file.is_file() and not file.is_symlink():
                file.unlink()
                count+=1
    return count


def tracking(c,mode="Group",response=.6,margin=.08,x=.5,y=.5):
    if mode=="Center":return []
    if mode=="Manual":return [(c.start_time,x,y,0.,0.,0)]
    track=[]
    last=None
    for row in c.analysis["samples"]:
        b=row["bounds"]
        if mode=="Primary" and row["faces"]:
            def rank(f):
                area=(f[2]-f[0])*(f[3]-f[1])
                return area if last is None else area-.4*np.hypot((f[2]+f[0])/2-last[0],(f[3]+f[1])/2-last[1])
            b=(*max(row["faces"],key=rank),1)
        if not b:continue
        l,u,r,v,n=b
        center=np.array([(l+r)/2,(u+v)/2])
        if last is not None:
            step=center-last
            filtered=last+np.where(abs(step)<.012,0,response*step)
            # Limit lag so a moving face does not force an avoidable full-frame fit.
            center=center+np.clip(filtered-center,-.025,.025)
        last=center
        cx,cy=map(float,center)
        # framing() uses an existing 1.08 safety factor.
        factor=(1+margin)/1.08
        track.append((row["time"],cx,cy,2*max(cx-l,r-cx)*factor,2*max(cy-u,v-cy)*factor,n))
    return track


def crop_rect(track,ratio,target,t):
    fw,fh=min(1,target/ratio),min(1,ratio/target)
    if any(p[3]*1.08>fw or p[4]*1.08>fh for p in track):return None
    def edge(axis,span):
        center=np.interp(t,[p[0] for p in track],[p[axis] for p in track]) if track else .5
        return max(0,min(1-span,center-span/2))
    return edge(1,fw),edge(2,fh),fw,fh


def bonus(c,style,energy,previous):
    d=c.analysis
    if not d:return 0
    m=c.motion_score
    value=d["composition"]-abs(m-energy)*.7
    if d.get("duplicate") and d.get("review")!="Include":value-=3
    if style.startswith("Romantic") or style=="Emotional":
        value+=2*d["stability"]+d["visibility"]*(3 if style=="Emotional" else 2)-1.6*m
    elif style in ("Action","DJ Mashup","EDM","Social Media Reels"):
        value+=m*(3 if style=="Action" else 4)+c.sharpness*(2 if style=="Action" else .7)
    elif style=="Movie Trailer":
        value+=2.5*(m if energy>.55 else d["stability"]-m)
    elif style=="Cinematic" and previous and previous.analysis:
        def size(a):
            return sum(a["face_size"]>v for v in (.12,.32))
        if d["visibility"]>.4 and previous.analysis["visibility"]>.4:
            value+=1.6*(size(d)!=size(previous.analysis))
    return value


def suggestions(c,s):
    d=c.analysis
    picks=[("grade","Moody blue" if c.brightness>.7 else "Natural cinema" if d["contrast"]>.18 else "Studio contrast")]
    if d["face_size"]>.25 and d["stability"]>.68:picks.append(("move","Slow zoom"))
    if c.motion_score<.28:picks.append(("cut","smooth_fade"))
    if abs(d["dx"])>.012:picks.append(("cut","whip_right" if d["dx"]>0 else "whip_left"))
    if s.energy_value>.65 and (s.bass_hits or s.strong_beats):picks.append(("move","Impact shake"))
    if c.motion_score>.48 and c.source_fps>=30:picks.append(("time","Impact acceleration"))
    return picks
