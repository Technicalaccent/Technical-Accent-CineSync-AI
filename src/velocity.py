"""Fixed-slot resampling. The optional interpolation callback receives two BGR frames and a fraction."""
import tempfile
import shutil
import numpy as np
from .cinema import curve, ease

MODES = ("Normal","Accelerate","Decelerate","Freeze","Reverse","Boomerang",
         "Slow entry","Impact acceleration","Custom velocity")


def validate(settings):
    from .cinema import EASING
    if settings.get("mode","Normal") not in MODES or settings.get("ease","Linear") not in EASING:
        raise ValueError("Unknown velocity mode or easing.")
    if not 0<=settings.get("hold",.5)<=1:
        raise ValueError("Hold position must be between zero and one.")
    if settings.get("mode")=="Custom velocity":
        curve(settings.get("keys"),0,settings.get("ease","Linear"))


def position(mode,t,settings):
    u=min(1,max(0,t))
    if mode=="Normal":return u
    if mode=="Freeze":return settings.get("hold",.5)
    if mode=="Reverse":return 1-u
    if mode=="Boomerang":return ease(1-abs(2*u-1),settings.get("ease","Linear"))
    if mode=="Custom velocity":return curve(settings["keys"],u,settings.get("ease","Linear"))
    if mode=="Accelerate":return u*u
    if mode=="Decelerate":return 1-(1-u)**2
    if mode=="Slow entry":return .2*u+.8*u**3
    if mode=="Impact acceleration":return .2*u+.8*ease((u-.25)*2,"Smoothstep")
    raise ValueError("Unknown velocity mode")


def frames(stream,count,width,height,fps,pad,motion,cancel,interpolate=None):
    size=width*height*3
    shot=getattr(motion,"shot",None)
    settings=shot.edits.get("velocity",{}) if shot else {}
    validate(settings)
    mode=settings.get("mode","Normal")
    def read(source):
        if cancel and cancel.is_set():raise RuntimeError("Render cancelled.")
        data=source.read(size)
        if len(data)!=size:raise RuntimeError("Decoder ended before the requested frame.")
        return np.frombuffer(data,np.uint8).reshape(height,width,3)
    if mode=="Normal":
        for _ in range(count):yield read(stream)
        return
    # Only non-linear clips need random access. Store one normalized shot, never a full movie.
    from .performance import space
    space(size*count)
    if shutil.disk_usage(tempfile.gettempdir()).free < size*count+128*1024**2:
        raise OSError("Insufficient temporary space for velocity processing. Reduce the shot length or proxy size.")
    with tempfile.TemporaryFile() as spool:
        for _ in range(count):spool.write(read(stream))
        start=round(pad*fps)
        length=max(1,min(count-start,round(shot.timeline_duration*fps)))
        for i in range(count):
            u=(i-start)/max(1,length-1)
            p=start+position(mode,u,settings)*(length-1)
            base=int(p) if interpolate else round(p)
            spool.seek(base*size)
            a=read(spool)
            if interpolate and p>base:
                a=interpolate(a,read(spool),p-base)
            yield a
