"""Clip-level overrides shared by the timeline, proxy and export pipelines."""
from dataclasses import replace
import cv2 as cv
import numpy as np
from .camera import Camera,choreography
from .visual import Visual,schedule
from .models import EditPlan


def resolve(plan,camera,visual):
    shots=choreography(plan,camera)
    layers=schedule(plan,visual)
    for s in plan.segments:
        e=s.edits
        i=s.index
        if "camera" in e or (i in shots and any(k in e for k in ("duration","sync","start","end"))):
            key=e.get("camera") or (shots[i][0] if "camera" not in e else "")
            if key:
                start=e.get("start",0)
                end=min(e.get("end",s.timeline_duration),s.timeline_duration)
                span=min(e.get("duration",end-start),end-start)
                mid=(start+end)/2
                events=[t-s.timeline_start for t in (s.bass_hits or s.strong_beats or s.segment_beats) if start+.08<t-s.timeline_start<end-.08]
                if events and e.get("sync",True):mid=min(events,key=lambda t:abs(t-mid))
                shots[i]=(key,mid,min(mid-start,span/2),min(end-mid,span/2))
            else:shots.pop(i,None)
        if "vfx" in e:
            if e["vfx"]:layers[i]=tuple(e["vfx"])
            else:layers.pop(i,None)
        if s.protected and (plan.intelligent or plan.edited):
            if i in shots and shots[i][0] not in ("in","out","float","focus"):
                shots[i]=("in",*shots[i][1:])
            if i in layers:
                safe=tuple(k for k in layers[i] if k in ("soft","bloom","sun","pink","vignette","diffusion"))
                if safe:layers[i]=safe[:1]
                else:layers.pop(i)
    return shots,layers


def configs(s,settings):
    e=s.edits
    camera=settings.camera or Camera()
    visual=settings.visual or Visual()
    cam=replace(camera,**{k:e[k] for k in ("speed","intensity","duration","blur","sync") if k in e})
    vfx=replace(visual,**{k:e[k] for k in ("speed","intensity","duration","opacity","density","position","color","sync") if k in e})
    return cam,vfx


def curve(p,mode):
    p=min(1.,max(0.,p))
    if mode=="Smooth":return p*p*(3-2*p)
    if mode=="Ease in":return p*p
    if mode=="Ease out":return 1-(1-p)**2
    return p


class Animate:
    def __init__(self,inner,segment):
        self.inner=inner
        self.s=segment

    def render(self,frame,t):
        e=self.s.edits
        a=e.get("start",0)
        b=e.get("end",self.s.timeline_duration)
        if t<a or t>b:return frame
        p=curve((t-a)/max(.001,b-a),e.get("ease","Smooth"))
        def value(k,default):
            first=e.get(k,default)
            return first+(e.get("end_"+k,first)-first)*p
        scale=value("scale",100)/100
        angle=value("rotation",0)
        x, y = e.get("pan_x", 0), e.get("pan_y", 0)
        if angle or scale!=1 or x or y:
            h,w=frame.shape[:2]
            matrix=cv.getRotationMatrix2D((w/2,h/2),angle,scale)
            matrix[:,2] += (w*x/100, h*y/100)
            frame=cv.warpAffine(frame,matrix,(w,h),borderMode=cv.BORDER_CONSTANT if x or y else cv.BORDER_REFLECT_101)
        if e.get("alpha",100) != 100:
            frame=cv.convertScaleAbs(frame,alpha=e["alpha"]/100)
        if self.inner:
            result=self.inner.render(frame,t)
        else:result=frame
        glow=value("glow",0)/100
        if glow:
            h,w=result.shape[:2]
            proxy=cv.resize(result,(max(1,w//6),max(1,h//6)))
            light=cv.GaussianBlur(cv.subtract(proxy,(95,95,95,0)),(0,0),4)
            result=cv.addWeighted(result,1,cv.resize(light,(w,h)),glow,0)
        if "mix" in e or "end_mix" in e:
            mix=value("mix",100)/100
            result=cv.addWeighted(frame,1-mix,result,mix,0)
        return result


def bypass(plan):
    return replace(plan,segments=[replace(s,edits={},transition_to_next="cut",beat_effects=[]) for s in plan.segments],intelligent=False)
