"""Clip-local nodes, geometry and centered transition envelopes."""
from math import cos, sin, pi, exp, isfinite
import cv2 as cv
import numpy as np
from .grading import grade, LOOKS, cube, signature

CAMERAS = ("Snap zoom","Tilt up","Tilt down","Micro shake","Impact shake","Breathing",
           "Romantic drift","Suspense creep","Trailer impact","Orbit sweep","Arc glide",
           "Floating push","Push in","Pull out","Dolly stretch","Slow zoom","Crash zoom",
           "Pan horizontal","Pan vertical","Dutch roll","Handheld","Layered parallax","Curtain reveal")
OVERLAYS = ("Letterbox","Analog noise","Scanlines","Radial streak","RGB offset","Soft light",
            "Film dust","Warm leak","Edge burn","Lens star","Bokeh field","Scratches","Haze",
            "Barrel distortion","Afterimage","Impact light","Grain","Vignette","Bloom")
EASING = ("Linear","Ease in","Ease out","Ease in-out","Smoothstep","Bezier")
REGISTRY = {"grade/"+name:"Grade" for name in (*LOOKS,"Manual","Cube LUT")}
REGISTRY.update({"move/"+name:"Camera" for name in CAMERAS})
REGISTRY.update({"overlay/"+name:"Overlay" for name in OVERLAYS})

# IDs are stable project keys. The xfade names below run on both frame-aligned handles.
TRANSITIONS = {
    "whip_right":"slideright", "whip_up":"slideup","whip_down":"slidedown",
    "whip_left":"slideleft","spin_cw":"fade","spin_ccw":"fade","roll":"smoothright",
    "push":"fade","pull":"fade","zoom_blur":"fade","soft_glow":"fade","flare":"fade",
    "shutter":"fade","luma":"custom:expr='A*clip(9*P-8*a0(X,Y)/255,0,1)+B*(1-clip(9*P-8*a0(X,Y)/255,0,1))'",
    "rgb_split":"fade","chromatic":"fade","scanlines":"fade","pixelation":"pixelize",
    "blocks":"hlslice","wave":"fade","tape":"fade","circle":"circleopen",
    "mask":"custom:expr='if(lt(abs(X/W-0.5)+abs(Y/H-0.5),1-P),B,A)'",
    "wipe_vertical":"wipeup","wipe_horizontal":"wipeleft","wipe_diagonal":"diagtl",
    "split_screen":"vertopen","mirror":"fade","kaleidoscope":"fade",
    "white_dip":"fadewhite","black_fade":"fadeblack",
}
PULSE = set(TRANSITIONS)-set("luma circle mask wipe_vertical wipe_horizontal wipe_diagonal split_screen white_dip black_fade".split())


def ease(t, kind):
    t = min(1.,max(0.,t))
    if kind=="Ease in": return t*t
    if kind=="Ease out": return 1-(1-t)**2
    if kind=="Ease in-out": return (1-cos(pi*t))/2
    if kind=="Smoothstep": return t*t*(3-2*t)
    if kind=="Bezier": return 3*(1-t)*t*((1-t)*.08+t*.83)+t**3
    return t


def curve(points, u, kind):
    if not points or len(points)>128:
        raise ValueError("Use 1–128 keyframes.")
    previous = -1.
    for t,v in points:
        if not (0<=t<=1 and 0<=v<=1 and t>previous):
            raise ValueError("Keyframe times must increase. Use 0–1 values.")
        previous=t
    for (x,a),(y,b) in zip(points,points[1:]):
        if u<=y:
            return a+(b-a)*ease((u-x)/(y-x),kind)
    return points[-1][1]


def node(uid, **kwargs):
    if uid not in REGISTRY:
        raise ValueError("Unknown node "+uid)
    return dict({"id":uid,"enabled":True,"strength":.8,"opacity":1.,"start":0.,
                 "duration":0.,"ease":"Smoothstep","keys":[[0.,1.],[1.,1.]],"blend":"Normal",
                 "seed":42,"direction":1,"speed":1.,"rotation":0.,"scale":1.,"params":{}},**kwargs)


def validate(nodes):
    if not isinstance(nodes,list) or len(nodes)>12:
        raise ValueError("Use up to twelve finishing nodes per shot.")
    for n in nodes:
        if n["id"] not in REGISTRY or n["ease"] not in EASING or n["blend"] not in ("Normal","Screen","Multiply","Add"):
            raise ValueError("Unknown node, easing or blend mode.")
        for key,lo,hi in [("start",0,86400),("duration",0,86400),("strength",0,1),
                          ("opacity",0,1),("scale",1,2),("speed",.1,5),("rotation",-45,45),
                          ("seed",0,2147483647)]:
            if not lo<=n[key]<=hi:
                raise ValueError("Invalid "+key)
        if n["direction"] not in (-1,1) or any(not -100<=v<=100 for v in n["params"].values()):
            raise ValueError("Invalid adjustment")
        curve(n["keys"],0,n["ease"])


def warp(a,zoom=1,angle=0,dx=0,dy=0):
    h,w=a.shape[:2]
    rad=angle*pi/180
    cover=abs(cos(rad))+abs(sin(rad))*max(w/h,h/w)
    matrix=cv.getRotationMatrix2D((w/2,h/2),angle,max(zoom,cover*(1+2*max(abs(dx),abs(dy)))))
    matrix[:,2]+=(dx*w,dy*h)
    return cv.warpAffine(a,matrix,(w,h),borderMode=cv.BORDER_REFLECT_101)


def move(a,name,u,t,n,k):
    d=n["direction"]
    x=y=angle=z=0.
    hit=exp(-((u-.5)/.115)**2)
    if name=="Snap zoom": z=.62*ease((u-.37)*4,"Smoothstep")
    elif name=="Tilt up": y=.14*(u-.5); angle=4*u
    elif name=="Tilt down": y=-.14*(u-.5); angle=-4*u
    elif name=="Micro shake": x=.009*sin(35*t); y=.007*cos(43*t)
    elif name=="Impact shake": x=.08*hit*cos(43*t); y=.05*hit*sin(61*t); z=.15*hit
    elif name=="Breathing": z=.045*(1+sin(4*t))
    elif name=="Romantic drift": x=.035*sin(pi*u); y=-.025*u; z=.12*u
    elif name=="Suspense creep": z=.36*u*u; angle=-4*u
    elif name=="Trailer impact": z=.47*hit; angle=8*hit*sin(26*t)
    elif name=="Orbit sweep": x=.095*cos(2*pi*u); y=.06*sin(2*pi*u); angle=6*sin(pi*u)
    elif name=="Arc glide": x=.15*(u-.5); y=.07*sin(pi*u); angle=5*(u-.5)
    elif name=="Floating push": z=.24*u; y=.026*sin(4*t)
    elif name=="Push in": z=.32*u
    elif name=="Pull out": z=.42*(1-u)
    elif name=="Slow zoom": z=.115*u
    elif name=="Crash zoom": z=.85*(1-exp(-8*u))
    elif name=="Pan horizontal": x=.28*(u-.5); z=.32
    elif name=="Pan vertical": y=.28*(u-.5); z=.32
    elif name=="Dutch roll": angle=15*u
    elif name=="Handheld": x=.021*sin(11*t); y=.018*sin(7*t); angle=2*cos(5*t)
    elif name=="Curtain reveal": x=.23*(1-u); z=.62*(1-u)
    elif name in ("Dolly stretch","Layered parallax"):
        a=distort(a,"stretch" if name=="Dolly stretch" else "parallax",u,d*k)
        z=.16*u
    return warp(a,1+k*(n["scale"]-1+z),d*k*(angle+n["rotation"]*u),d*k*x,d*k*y)


def distort(a,kind,t,k):
    h,w=a.shape[:2]
    out=np.empty_like(a)
    for row in range(0,h,128):
        y,x=np.mgrid[row:min(row+128,h),:w].astype(np.float32)
        nx=x/w-.5
        ny=y/h-.5
        if kind=="parallax": x+=w*.12*k*(t-.3)*(ny+1)**2
        elif kind=="wave": x+=w*.055*k*np.sin(29*ny+6*t)
        elif kind=="blocks": x+=w*.09*k*np.sin(np.floor(15*ny)*17+int(t*10))
        elif kind=="mirror": x=np.abs(nx)*w
        elif kind=="kaleidoscope":
            angle=np.abs((np.arctan2(ny,nx)+t)%(pi/3)-pi/6)
            r=np.hypot(nx,ny)
            x=w*(.5+r*np.cos(angle)); y=h*(.5+r*np.sin(angle))
        else:
            factor=1+(nx*nx+ny*ny)*k*(1.4*t if kind=="stretch" else -.65)
            x=w*(.5+nx*factor); y=h*(.5+ny*factor)
        out[row:row+len(y)] = cv.remap(a,x,y,cv.INTER_LINEAR,borderMode=cv.BORDER_REFLECT_101)
    return out


def overlay(a,name,t,seed,reduced):
    h,w=a.shape[:2]
    rng=np.random.default_rng(seed)
    b=a.copy()
    if name=="Letterbox":
        edge=max(1,round(h*.095)); b[:edge]=0; b[-edge:]=0
    elif name=="Analog noise":
        noise=rng.normal(0,23,(min(540,h),min(960,w),3)).astype(np.float32)
        b=cv.add(a,cv.resize(noise,(w,h)),dtype=cv.CV_8U)
    elif name=="Scanlines": b[::3]//=2
    elif name=="Radial streak":
        for i in range(1,7):
            b=cv.addWeighted(b,i/(i+1),warp(a,1+i*.035),1/(i+1),0)
    elif name=="RGB offset":
        gap=max(2,w//42)
        b[:,:,0]=np.roll(a[:,:,0],gap,1); b[:,:,2]=np.roll(a[:,:,2],-gap,1)
    elif name=="Barrel distortion": b=distort(a,"barrel",t,1.)
    elif name=="Impact light":
        if not reduced:
            b=cv.add(a,(65,65,65,0))
    elif name in ("Soft light","Grain","Vignette","Bloom","Haze"):
        p={"Soft light":{"glow":45},"Grain":{"grain":62},"Vignette":{"vignette":95},
           "Bloom":{"bloom":85},"Haze":{"fade":52,"glow":22}}[name]
        b=grade(a,p,seed)
    else:
        # Small synthetic light buffer; no imported textures.
        field=np.zeros((180,320,3),np.uint8)
        if name in ("Film dust","Bokeh field","Scratches"):
            for i in range(55):
                x,y=rng.integers([0,0],[320,180])
                if name=="Scratches":
                    if i<6: cv.line(field,(x,y),(x+1,(y+80)%180),(110,120,130),1)
                else:
                    cv.circle(field,(x,int(y-t*12)%180),1 if name=="Film dust" else int(rng.integers(3,14)),
                              (80,125,165),-1,cv.LINE_AA)
            if name=="Bokeh field": field=cv.GaussianBlur(field,(0,0),4)
        else:
            y,x=np.mgrid[:180,:320]
            if name=="Lens star":
                dx=x-150-70*sin(t); dy=y-62
                mask=np.exp(-(dx**2+dy**2)/420)+.65*np.exp(-abs(dy)/2-abs(dx)/120)
            elif name=="Edge burn":
                mask=np.exp(-abs(x-40-23*sin(4*t)-13*np.sin(y/14))/40)
            else: mask=np.exp(-((x+35-y*.52-100*sin(t))/85)**2)
            field=np.clip(mask[...,None]*[40,125,230],0,255).astype(np.uint8)
        b=cv.add(a,cv.resize(field,(w,h)))
    return b

def blend(a,b,k,mode):
    if mode=="Screen": b=255-cv.multiply(255-a,255-b,scale=1/255)
    if mode=="Multiply": b=cv.multiply(a,b,scale=1/255)
    if mode=="Add": b=cv.add(a,b)
    return cv.addWeighted(a,1-k,b,k,0)


def boundary(a,key,t,amount,kind):
    u=ease(t,kind)
    k=sin(pi*u)**2*amount
    if k<.001:return a
    if key.startswith("whip"):
        span=max(3,int(a.shape[1]*.08*k))
        return cv.blur(a,(span,1) if key in ("whip_left","whip_right") else (1,span))
    if key in ("spin_cw","spin_ccw","roll"):
        return warp(a,angle=k*(32 if key=="spin_ccw" else -32 if key=="spin_cw" else 12))
    if key in ("push","pull","zoom_blur"):
        b=warp(a,1+k*((.17+.63*(1-u)) if key=="pull" else (.17+.63*u) if key=="push" else .63))
        return cv.GaussianBlur(b,(0,0),.25+k*5) if key=="zoom_blur" else b
    if key=="shutter":
        b=a.copy()
        band=int(len(a)*k*.47)
        if band:b[:band]=12; b[-band:]=12
        return b
    if key in ("blocks","wave","mirror","kaleidoscope"):
        b=distort(a,key,u,k)
    elif key=="chromatic":
        b=a.copy()
        b[:,:,2]=warp(a,1+.1*k)[:,:,2]
    elif key=="tape":
        b=overlay(distort(a,"wave",u,k*.22),"Scanlines",t,0,True)
    else:
        b=overlay(a,{"soft_glow":"Soft light","flare":"Lens star","rgb_split":"RGB offset",
                     "scanlines":"Scanlines","pixelation":"Analog noise"}[key],u,42,True)
    return blend(a,b,k,"Normal")


def check_flashes(plan):
    events=sorted(s.timeline_start+n["start"] for s in plan.segments for n in s.edits.get("stack",[])
                  if n["enabled"] and n["id"]=="overlay/Impact light" and n["strength"]*n["opacity"]>0)
    if any(b-a<2.-1e-6 for a,b in zip(events,events[1:])):
        raise ValueError("Space Impact light nodes at least two seconds apart or enable Reduced flash.")


class Stack:
    def __init__(self,inner,shot,previous=None,left=0,right=0,reduced=True):
        self.inner,self.shot,self.previous=inner,shot,previous
        self.left,self.right,self.reduced=left,right,reduced
        self.nodes=shot.edits.get("stack",[])
        validate(self.nodes)
        self.history={}
        self.tables={i:cube(*signature(n["lut"])) for i,n in enumerate(self.nodes)
                     if n["enabled"] and n["id"]=="grade/Cube LUT"}

    def render(self,frame,t):
        a=self.inner.render(frame,t) if self.inner else frame
        total=self.shot.timeline_duration
        for i,n in enumerate(self.nodes):
            elapsed=min(total,max(0.,t))-n["start"]
            span=n["duration"] or total-n["start"]
            if not n["enabled"] or span<=0 or elapsed<0 or elapsed>span:continue
            key,name=n["id"].split("/",1)
            u=elapsed/span
            k=n["strength"]*curve(n["keys"],u,n["ease"])
            opacity=n["opacity"]
            if not k or not opacity:continue
            clock=elapsed*n["speed"]
            seed=int(n["seed"])+int(clock*24)
            if key=="grade":
                b=grade(a,{**LOOKS.get(name,{}),**n["params"]},seed,self.tables.get(i))
            elif key=="move":
                b=move(a,name,ease(u*n["speed"],n["ease"]),clock,n,k)
                k=1
            elif name=="Afterimage":
                b=cv.addWeighted(a,.46,self.history.get(i,a),.54,0)
                self.history[i]=b
            else:
                if name=="Impact light":
                    if self.reduced or t<0 or elapsed>.19:continue
                    k*=exp(-elapsed*20)
                b=overlay(a,name,clock,int(n["seed"]) if name=="Bokeh field" else seed,self.reduced)
            a=blend(a,b,k*opacity,n["blend"])
        for s,handle,phase in ((self.previous,self.left,t+self.left),
                               (self.shot,self.right,t-total+self.right)):
            if s and handle>0 and s.transition_to_next in PULSE and 0<=phase<=2*handle:
                a=boundary(a,s.transition_to_next,phase/(2*handle),s.edits.get("transition_intensity",.8),
                           s.edits.get("transition_ease","Smoothstep"))
        return np.ascontiguousarray(a)

