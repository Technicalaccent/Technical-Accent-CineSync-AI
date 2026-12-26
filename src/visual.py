"""Offline 2D compositing, procedural assets and music-driven shot selection."""
from dataclasses import dataclass
from functools import lru_cache
from collections import deque
from math import sin, cos, pi, ceil, exp
import random

import cv2 as cv
import numpy as np

LIBRARY = {
    "Romantic": {
        "gold": "Golden floating particles", "rose": "Falling rose petals",
        "heart": "Floating hearts", "spark": "Romantic sparkles", "magic": "Magical dust",
        "butterfly": "Butterflies", "bokeh": "Dreamy bokeh", "soft": "Soft romantic glow",
        "sun": "Golden hour lighting", "fantasy": "Fantasy atmosphere", "mist": "Dreamy mist",
        "flower": "Floating flower petals", "star": "Star sparkle", "pink": "Soft pink lighting",
        "rays": "Romantic light rays"},
    "Lighting & lens": {
        "anamorphic": "Anamorphic lens flare", "flare": "Cinematic lens flare",
        "burn": "Film burn", "leak": "Light leaks", "bloom": "Soft bloom",
        "halation": "Film halation", "volume": "Volumetric rays (2D)",
        "prism": "Prism refraction", "aberration": "Chromatic aberration", "rgb": "RGB split",
        "lens": "Lens distortion", "vignette": "Cinematic vignette", "focus": "Soft focus",
        "diffusion": "Dreamy diffusion", "highlight": "Highlight glow", "rainbow": "Rainbow lens reflections"},
    "Environment": {
        "fog": "Cinematic fog", "rain": "Rain", "snow": "Snow", "dust": "Floating dust",
        "smoke": "Smoke", "embers": "Floating embers", "wind": "Wind particles",
        "flies": "Fireflies", "ocean": "Ocean light reflections", "haze": "Atmospheric haze"},
    "Advanced • 2D": {
        "echo": "Motion echo", "ghost": "Ghost trails", "freeze": "Freeze-frame motion",
        "bullet": "Bullet Time (2D)", "trail": "Motion trails", "time": "Time distortion",
        "wave": "Radial energy waves", "dream": "Dream warp", "ripple": "Ripple distortion",
        "tunnel": "Cinematic tunnel", "kaleido": "Kaleidoscope", "glitch": "Glitch distortion",
        "vhs": "VHS distortion", "scratches": "Film scratches", "grain": "Film grain",
        "double": "Double exposure", "bg": "Background blur (2D)", "speed": "Speed lines",
        "streak": "Light streaks", "pulse": "Energy pulses"}
}
LABELS = {k:v for group in LIBRARY.values() for k,v in group.items()}
PARTICLES = set("gold rose heart spark magic butterfly bokeh flower star rain snow dust embers wind flies speed streak scratches".split())
TEMPORAL = set("echo ghost freeze bullet trail time double".split())
GEOMETRY = TEMPORAL | set("dream ripple tunnel kaleido glitch vhs prism aberration rgb lens".split())
ACCENTS = set("wave pulse glitch freeze bullet rgb burn streak speed echo".split())

# Base edit, camera palette, preferred layers, transitions, grade, strength, coverage.
STYLES = {
    "Higgsfield Cinematic VFX": ("Cinematic Trailer","orbit push reveal","anamorphic dust","cross_zoom light_leak","cool",60,65),
    "Romantic Fantasy": ("Romantic Cinematic","float push in","butterfly fantasy","dreamy_blur light_leak","rose",62,65),
    "Dreamy Love Story Pro": ("Romantic Unplugged","float focus out","bokeh diffusion","dreamy_blur cross_dissolve","pastel",48,60),
    "Golden Romance": ("Romantic Cinematic","arc_l in float","gold sun","light_leak cross_dissolve","warm",64,70),
    "Rose Petal Romance": ("Romantic Cinematic","pull float arc_r","rose soft","dreamy_blur smooth_fade","rose",68,72),
    "Magical Love": ("Romantic Unplugged","orbit float depth","magic rays","light_leak dreamy_blur","pastel",66,62),
    "Wedding Cinematic Pro": ("Romantic Cinematic","crane_down push arc_l","flower bloom","smooth_fade light_leak","warm",52,55),
    "Luxury Film": ("Romantic Unplugged","pan_l push orbit","dust vignette","cross_dissolve dip_to_black","rich",46,58),
    "Hollywood Cinematic": ("Cinematic Trailer","reveal super_out crane_up","flare haze","dip_to_black cross_zoom","rich",65,63),
    "Vintage Romance": ("Emotional Slow Motion","out float rotate","grain halation","film_burn cross_dissolve","vintage",58,74),
    "DJ Energy VFX": ("DJ Beat Sync","crash_in whip hand yoyo","pulse speed","whip_pan spin zoom_in","pop",67,60),
    "Neon Music Video": ("Instagram Reels","yoyo arc_r crash_out","rgb streak","prism cross_zoom","neon",61,56),
    "Dark Cinematic": ("Cinematic Trailer","dutch pull reveal","smoke embers","dip_to_black motion_blur","dark",62,64),
    "Bollywood Romantic": ("Romantic Cinematic","arc_r crane_up push","spark pink","light_leak smooth_fade","rose",60,68),
    "Custom VFX": ("Romantic Cinematic","in out pan_l","gold bloom","cross_dissolve smooth_fade","neutral",55,75)
}
GRADES = {
    "cool":"colorbalance=bs=.06:rs=-.03,eq=contrast=1.06",
    "rose":"colorbalance=rm=.05:gm=-.02,eq=saturation=1.08",
    "pastel":"eq=contrast=.94:brightness=.035:saturation=.92",
    "warm":"colorbalance=rh=.08:bh=-.06,eq=saturation=1.04",
    "rich":"eq=contrast=1.12:saturation=.94",
    "vintage":"colorbalance=rs=.06:bh=-.09,eq=saturation=.8:contrast=.96",
    "pop":"eq=contrast=1.1:saturation=1.17",
    "neon":"colorbalance=bs=.1:rm=.05,eq=saturation=1.19",
    "dark":"eq=brightness=-.055:contrast=1.1:saturation=.85",
    "neutral":"eq=contrast=1.02"
}


@dataclass(frozen=True)
class Visual:
    enabled: bool = False
    mode: str = "auto"
    layers: tuple = ()
    intensity: int = 65
    opacity: int = 80
    duration: float = 4.
    speed: float = 1.
    density: int = 55
    position: str = "Auto"
    color: str = ""
    frequency: int = 65
    sync: bool = True
    reduced: bool = True
    seed: int = 42
    category: str = "All"


def compatible(keys, key):
    return (key not in keys and len(keys)<3 and
            not (key in GEOMETRY and GEOMETRY.intersection(keys)) and
            not (key in PARTICLES and PARTICLES.intersection(keys)))


def schedule(plan, cfg):
    if not cfg or not cfg.enabled or not cfg.intensity or not cfg.opacity:
        return {}
    rng = random.Random(cfg.seed)
    segments = plan.segments
    count = ceil(len(segments)*cfg.frequency/100)
    style = STYLES.get(plan.preset_name)
    palette = list(LIBRARY.get(cfg.category,LABELS))
    results = {}
    last = None
    for i in range(count):
        group = segments[i*len(segments)//count:(i+1)*len(segments)//count]
        def rank(s):
            if not cfg.sync:
                return rng.random()
            return rng.random()*.35 + .4*bool(s.strong_beats)+.25*bool(s.bass_hits)+.3*s.energy_value
        s = max(group,key=rank)
        delta = s.energy_value - (segments[s.index-1].energy_value if s.index else s.energy_value)
        drop = cfg.sync and delta>.23 and s.energy_value>.62 and bool(s.bass_hits or s.strong_beats)
        if cfg.mode == "random":
            keys = [rng.choice([k for k in palette if k!=last] or palette)]
        elif cfg.mode != "auto":
            keys = [cfg.mode]
        else:
            upbeat = plan.preset_name.startswith(("DJ","Neon","Instagram","Cinematic Trailer"))
            if style:
                keys = style[2].split()
            elif upbeat:
                keys = ["pulse","streak"] if s.energy_level=="high" else ["anamorphic","dust"]
            else:
                keys = [rng.choice(["gold","flower","bokeh"]),rng.choice(["soft","sun","diffusion"])]
            if drop and upbeat:
                keys = [rng.choice(["wave","pulse"]), "speed"]
            keys = [k for k in keys if k in palette] or [rng.choice(palette)]
        if plan.intelligent and cfg.mode=="auto" and cfg.category=="All":
            if s.section=="Build":
                keys=["gold","bloom"]
            elif s.section in ("Drop","Climax"):
                keys=["streak","pulse"] if cfg.reduced else ["rgb","flare"]
            elif s.section in ("Quiet","Intro","Outro"):
                keys=["soft"] if s.section=="Outro" else ["gold","soft"]
        for key in cfg.layers:
            if compatible(keys,key):
                keys.append(key)
        if plan.intelligent and s.protected:
            keys = [k for k in keys if k in ("soft","vignette","bloom","sun","pink","diffusion")][:1]
            if not keys:
                continue
        last = keys[0]
        results[s.index] = tuple(keys)
    return results


@lru_cache(maxsize=8)
def grids(w,h):
    y,x = np.mgrid[0:h,0:w].astype(np.float32)
    return x/w,y/h


@lru_cache(maxsize=16)
def texture(w,h,seed):
    rng = np.random.default_rng(seed)
    data = np.zeros((h,w),np.float32)
    for i in range(5):
        n = 4<<i
        data += cv.resize(rng.random((n,n),dtype=np.float32),(w,h),interpolation=cv.INTER_CUBIC)*(.56**i)
    return cv.normalize(data,None,0,1,cv.NORM_MINMAX)


@lru_cache(maxsize=80)
def field(key):
    return np.random.default_rng(157+list(LABELS).index(key)).random((600,6)).tolist()


def smooth(x):
    u = min(1.,max(0.,x))
    return u*u*(3-2*u)


def u8(a):
    return np.clip(a,0,255).astype(np.uint8)


def screen(base, light):
    return cv.bitwise_not(cv.multiply(255-base,255-light,scale=1/255))


def mix(a,b,k):
    return cv.addWeighted(a,1-k,b,k,0)


def blur(a,sigma):
    return cv.GaussianBlur(a,(0,0),sigma)


def remap(a,x,y,wrap=False):
    h,w = a.shape[:2]
    return cv.remap(a,np.float32(x*w),np.float32(y*h),cv.INTER_LINEAR,borderMode=cv.BORDER_WRAP if wrap else cv.BORDER_REFLECT_101)


def tint(mask,color):
    return u8(mask[:,:,None]*np.asarray(color,np.float32))


# Vector silhouettes in local sprite coordinates.
def sprite(canvas,key,x,y,r,phase,col):
    def pt(a,b):
        return round(x+a*r), round(y+b*r)
    def polygon(points,c):
        cv.fillPoly(canvas,[np.array([pt(a,b) for a,b in points],np.int32)],c,cv.LINE_AA)
    def oval(a,b,rx,ry,angle,c):
        cv.ellipse(canvas,pt(a,b),(max(1,round(rx*r)),max(1,round(ry*r))),angle,0,360,c,-1,cv.LINE_AA)
    bright = tuple(min(255,v+54) for v in col)
    dark = tuple(v*.52 for v in col)
    if key in ("rose","flower"):
        angle = phase*65
        oval(0,0,.2+.5*abs(cos(phase)),1,angle,col)
        oval(.1,-.1,.18,.73,angle+18,bright)
        if key=="flower":
            oval(-.35,.12,.46,.7,angle-28,col)
            oval(.14,.12,.15,.18,0,(50,185,255))
    elif key=="heart":
        for d in (-1,1):
            oval(.39*d,-.23,.5,.5,0,col)
        polygon([(-.86,-.05),(0,.94),(.86,-.05)],col)
        oval(-.45,-.4,.16,.09,-38,bright)
    elif key=="butterfly":
        flap = .2+.8*abs(sin(phase*3))
        for d in (-1,1):
            u = flap*d
            oval(.5*u,-.4,.56*flap,.63,22*d,dark)
            oval(.5*u,-.4,.46*flap,.5,22*d,col)
            oval(.39*u,.41,.4*flap,.39,-24*d,col)
            oval(.68*u,-.6,.12,.12,0,bright)
            cv.line(canvas,pt(0,-.4),pt(.24*d,-.89),dark,1,cv.LINE_AA)
        oval(0,0,.08,.57,0,dark)
    elif key in ("star","spark","magic"):
        n = 6 if key=="star" else 4
        polygon([(cos(i*pi/n+phase*.25)*(.22 if i%2 else 1),
                  sin(i*pi/n+phase*.25)*(.22 if i%2 else 1)) for i in range(2*n)],col)
        oval(0,0,.17,.17,0,bright)
    else:
        cv.circle(canvas,pt(0,0),max(1,round(r)),col,-1,cv.LINE_AA)


COLORS = {"rose":(72,38,221),"heart":(122,70,253),"flower":(201,185,255),
          "butterfly":(245,127,226),"rain":(235,212,180),"snow":(255,250,239),
          "wind":(206,227,245),"spark":(220,189,255),"magic":(255,180,230),
          "star":(247,251,255),"embers":(33,113,255),"flies":(85,255,218),
          "streak":(255,185,93),"dust":(197,221,255),"scratches":(212,222,224)}
COUNTS = dict(rose=31,flower=34,heart=27,butterfly=10,bokeh=26,magic=200,
              rain=380,snow=156,dust=220,wind=90,streak=15,scratches=7,
              spark=48,star=33,flies=42,speed=85)
SIZES = dict(rose=12,flower=10,heart=11,butterfly=19,bokeh=33,magic=4,
             snow=3,dust=2,spark=10,star=12,flies=3)


def particles(a,key,t,cfg,origin,color,seed):
    h,w = a.shape[:2]
    canvas = np.zeros_like(a)
    unit = min(h,w)/360
    count = round(COUNTS.get(key,110)*cfg.density/55)
    ox,oy = origin
    for i,(u,v,d,f,g,z) in enumerate(field(key)[:count]):
        p = t*(1.1+f)+g*6.28+seed*.32
        drift = .03*sin(p)
        x,y = u+drift,v-t*(.055+.11*d)
        if key in ("rose","flower","snow"):
            y = v+t*(.1+.12*d)
            x = u+drift*1.7+.035*t
        elif key=="rain":
            x,y = u-.18*t,v+(1.1+d)*t
        elif key in ("wind","streak","butterfly"):
            x,y = u+t*(.1+d*.2)*(1 if key=="butterfly" else 3),v+.055*sin(p*1.4)
        elif key in ("flies","dust","bokeh"):
            x,y = u+.06*cos(p),v+.06*sin(1.3*p)-.017*t
        elif key=="magic":
            x,y = u+.05*t,.51+.24*sin(6*x+t)+.18*(v-.5)
        elif key in ("star","spark"):
            y = v-.024*t
        if cfg.position!="Auto" and key!="speed":
            x,y = ox+.57*((x%1)-.5),oy+.57*((y%1)-.5)
        x,y = round(((x+.075)%1.15-.075)*w),round(((y+.075)%1.15-.075)*h)
        lum = (.5+.5*z)*(.65+.35*sin(p*2))
        if key in ("star","spark","flies","magic"):
            lum = .18+.82*(.5+.5*sin(2*p))**2
        col = tuple(float(c*lum) for c in color)
        r = unit*(.46+.79*d)*SIZES.get(key,3)
        if key=="speed":
            theta = 2*pi*g
            radius = .16+.6*((u+t*.64)%1)
            def point(s):
                return round(w*(ox+cos(theta)*s)),round(h*(oy+sin(theta)*s))
            cv.line(canvas,point(radius),point(radius+.07+.21*d),col,1,cv.LINE_AA)
        elif key in ("wind","rain","streak","scratches"):
            dx,dy = {"wind":(35,-5),"rain":(-4,27),"streak":(145,7),"scratches":(1,h)}[key]
            if key=="scratches":
                x,y = round(u*w+4*sin(p)),0
            cv.line(canvas,(x,y),(x+int(dx*unit),y+int(dy*unit)),col,
                    2 if key=="streak" else 1,cv.LINE_AA)
        elif key=="bokeh":
            cv.circle(canvas,(x,y),int(r),tuple(c*.42 for c in col),-1,cv.LINE_AA)
            cv.circle(canvas,(x,y),int(r),col,2,cv.LINE_AA)
        else:
            sprite(canvas,key,x,y,r,p,col)
    if key in ("rose","heart","flower","butterfly"):
        mask = cv.cvtColor(canvas,cv.COLOR_BGR2GRAY)
        alpha = np.minimum(1.,mask.astype(np.float32)/22)[:,:,None]
        return u8(a*(1-alpha)+canvas*alpha)
    if key=="bokeh":
        canvas = blur(canvas,2.4)
    if key in ("star","magic","spark","flies","gold","embers","streak"):
        canvas = cv.addWeighted(canvas,1.45,blur(canvas,4),2.7,0)
    return screen(a,canvas)

def optics(a,key,t,x,y,ox,oy,color,k,pulse,seed,soft):
    h,w = a.shape[:2]
    dx,dy = (x-ox)*w/min(w,h),(y-oy)*h/min(w,h)
    r = cv.magnitude(dx,dy)
    phase = sin(t*1.6)
    def light(mask,c=None):
        return screen(a,tint(mask,color if c is None else c))
    if key in ("fog","mist","haze","smoke","fantasy","ocean","volume","rays"):
        noise = texture(w,h,seed%5)
        n = remap(noise,x+.051*t+.028*np.sin(y*11+t),y+.033*t,True)
        if key=="fog":
            return light((.16+.85*y)*n)
        if key=="mist":
            return light(np.exp(-16*(dy-.14-.09*np.sin(x*7+t))**2)*n)
        if key=="haze":
            return light((.23+.23*n)*np.exp(-1.8*r*r))
        if key=="smoke":
            plume = np.exp(-21*(dx+.12*np.sin(9*dy+t))**2)
            return light(plume*remap(noise,x+.14*n,y+.19*t,True)**1.5)
        if key=="fantasy":
            return screen(light(n*.56),tint((1-n)*(.3+.22*np.sin(x*6+t)),(245,86,168)))
        if key=="ocean":
            waves = np.sin(y*67+n*17+t*3)+np.cos(x*24-y*11+n*9-t*2)
            return light(np.exp(-5*waves**2)*(.24+.6*n))
        theta = np.arctan2(dx,dy+.03)
        shafts = (.5+.5*np.sin(23*theta+phase+2*np.sin(theta*9+t)))**3
        return light((.15+.77*shafts)*np.exp(-1.2*r)*(n*1.6 if key=="volume" else 1))
    if key in ("bloom","soft","diffusion","highlight","halation","focus"):
        if key=="focus":
            return blur(a,2.6+phase)
        if key=="diffusion":
            return screen(mix(a,blur(a,4),.38),cv.convertScaleAbs(blur(a,12),alpha=.33))
        if key=="soft":
            return screen(mix(a,blur(a,2),.32),tint(.47*blur(cv.cvtColor(a,cv.COLOR_BGR2GRAY),9)/255,color))
        lum = cv.cvtColor(a,cv.COLOR_BGR2GRAY).astype(np.float32)
        high = np.clip((lum-(119 if key=="bloom" else 164))/66,0,1)
        if key=="halation":
            return light(np.maximum(0,blur(high,4)-high)*1.75)
        if key=="highlight":
            return light(blur(high,7)*1.55)
        return screen(a,blur(u8(a*high[:,:,None]),11))
    if key=="vignette":
        return u8(a*(1-.79*np.clip((r-.24)*1.55,0,1)[:,:,None]**1.4))
    if key in ("sun","pink"):
        return light((.23+.6*np.exp(-3*r*r))*(.9+.1*phase))
    if key in ("leak","burn"):
        edge = dx+.5*sin(t*1.6)+(.06*np.sin(18*y+t) if key=="burn" else .32*dy)
        mask = np.exp(-13*edge**2)
        if key=="burn":
            return screen(light(mask),tint(mask**4,(130,227,255)))
        return light(.8*mask)
    if key=="rainbow":
        return screen(a,u8(np.stack([np.exp(-1800*(r-.46-j*.029-phase*.042)**2)
                                      for j in range(3)],axis=2)*175))
    if key in ("flare","anamorphic"):
        u,v = dx-.1*phase,dy-.045*cos(t)
        corona = np.exp(-22*(u*u+v*v))*.65 + np.exp(-410*(u*u+v*v))
        if key=="anamorphic":
            return light(corona+np.exp(-4200*v*v-2*u*u))
        for i in range(1,6):
            d = cv.magnitude(u+(ox-.5)*i*.52,v+(oy-.5)*i*.36)
            corona += np.exp(-2400*(d-.027*i)**2)*.37
        return light(corona)
    if key=="pulse":
        return light((.23+.77*pulse)*np.exp(-3*r*r))
    if key=="wave":
        return light(np.exp(-430*(r-(t*.65)%1.1)**2)*(.54+.46*pulse))
    if key=="bg":
        blurred = cv.blur(a,(37,3))
        weight = np.clip((r-.15)*4,0,1)[:,:,None]
        return u8(a*(1-weight)+blurred*weight)
    if key=="grain":
        rng = np.random.default_rng(seed+int(max(0,t)*24))
        grain = rng.normal(0,20,(h,w,1)).astype(np.float32)
        return u8(a+grain)
    if key in ("rgb","aberration","prism"):
        b,g,red = cv.split(a)
        offset = (.012+.008*phase)*k
        if key=="rgb":
            return cv.merge((remap(b,x+offset,y),g,remap(red,x-offset,y)))
        if key=="aberration":
            d = .036*k*r*r
            return cv.merge((remap(b,x+dx*d,y+dy*d),g,remap(red,x-dx*d,y-dy*d)))
        facet = np.sin(9*x+6*y+t)
        u = x+.037*k*np.sign(facet)
        return cv.merge((remap(b,u+offset,y),remap(g,u,y+offset),remap(red,u-offset,y)))
    if key=="lens":
        factor = 1-.23*k*(1-np.minimum(r,1)**2)*(.85+.15*phase)
        return remap(a,ox+(x-ox)*factor,oy+(y-oy)*factor)
    if key=="dream":
        return remap(a,x+.019*k*np.sin(8*y+2*t),y+.023*k*np.cos(9*x+t))
    if key=="ripple":
        wave = .027*k*np.sin(47*r-t*6)
        return remap(a,x+dx*wave,y+dy*wave)
    if key=="tunnel":
        zoom = 1-.32*k*(.5+.5*np.cos(23*r-t*5))
        return remap(a,ox+(x-ox)*zoom,oy+(y-oy)*zoom)
    if key=="kaleido":
        angle = np.abs((np.arctan2(dy,dx)+.32*t)%(pi/3)-pi/6)
        return remap(a,ox+r*np.cos(angle+t*.13)*min(w,h)/w,oy+r*np.sin(angle+t*.13)*min(w,h)/h)
    if key in ("glitch","vhs"):
        if key=="glitch":
            block = np.sin(np.floor(y*19)*77+np.floor(t*(2 if soft else 6))*8)
            return remap(a,x+.088*k*block*(block>.54),y,True)
        wobble = .007*k*np.sin(62*y+t*6)+.04*k*np.exp(-700*(y-(t*.29)%1)**2)
        tape = remap(a,x+wobble,y)
        tape[:,:,2] = np.roll(tape[:,:,2],3,axis=1)
        tape[::3] = cv.convertScaleAbs(tape[::3],alpha=.81)
        return tape
    raise ValueError(key)


def temporal(a,key,t,history,x,y):
    def past(delay):
        return min(history,key=lambda item:abs(item[0]-(t-delay)))[1]
    older = past(.24)
    if key=="echo":
        return mix(mix(a,remap(older,x-.045,y),.48),remap(past(.45),x-.09,y),.31)
    if key=="ghost":
        return screen(a,cv.convertScaleAbs(remap(older,x+.05,y-.03),alpha=.67))
    if key=="trail":
        out = a
        for i in range(1,6):
            out = mix(out,remap(past(i*.065),x-i*.008,y),1/(i+1))
        return out
    if key=="time":
        out = a.copy()
        for rows in np.array_split(np.arange(len(a)),32):
            delay = .46*(.5+.5*sin(rows[0]/len(a)*6+t*3))
            out[rows] = past(delay)[rows]
        return out
    if key=="double":
        return screen(a,cv.convertScaleAbs(cv.flip(past(.4),1),alpha=.72))
    raise ValueError(key)


PALETTE = dict(soft=(190,175,255),pink=(182,100,255),sun=(41,153,255),mist=(244,212,244),
    fog=(231,225,211),haze=(225,231,255),smoke=(211,203,192),ocean=(250,207,92),
    fantasy=(235,124,249),halation=(14,58,255),burn=(23,82,255),leak=(48,76,255),
    anamorphic=(255,174,80),pulse=(254,124,189),wave=(255,231,146),**COLORS)


POSITIONS = {"Left":(.19,.47),"Right":(.81,.47),"Top":(.5,.18),"Bottom":(.5,.82),
             "Centre":(.5,.5)}


class Composite:
    """One bounded camera/VFX stream per segment; cache no original media on disk."""
    def __init__(self,motion,keys,cfg,seg,plan):
        self.motion,self.keys,self.cfg,self.seg = motion,keys,cfg,seg
        self.seed = cfg.seed+seg.index*131
        self.end = plan.music_duration
        self.history = deque(maxlen=18)
        self.hold = None
        self.next_scan = -1
        self.protection = None
        self.closeup = False

    def protect(self,a,t,x,y):
        # Subject-safe centre and skin-colour region heuristic, no recognition model.
        if t >= self.next_scan:
            self.next_scan = t+.48
            mini = cv.resize(a,(a.shape[1]//2,a.shape[0]//2))
            skin = cv.inRange(cv.cvtColor(mini,cv.COLOR_BGR2YCrCb),(30,133,77),(245,177,128))
            skin = cv.morphologyEx(skin,cv.MORPH_OPEN,np.ones((5,5),np.uint8))
            regions,_ = cv.findContours(skin,cv.RETR_EXTERNAL,cv.CHAIN_APPROX_SIMPLE)
            mask = 1-.32*np.exp(-16*((x-.5)**2+(y-.42)**2))
            large = False
            for region in sorted(regions,key=cv.contourArea,reverse=True)[:5]:
                l,top,w,h = cv.boundingRect(region)
                if h<mini.shape[0]*.13 or not .46<w/h<1.28 or cv.contourArea(region)<w*h*.34:
                    continue
                d = ((x*mini.shape[1]-l-w*.5)/w)**2+((y*mini.shape[0]-top-h*.5)/h)**2
                mask = np.minimum(mask,1-.9*np.exp(-3*d))
                large |= h>mini.shape[0]*.34
            self.target = mask
            self.closeup = large
        self.protection = self.target if self.protection is None else mix(self.protection,self.target,.24)
        return self.protection

    def stop_time(self,frame,key,elapsed,span,cue,clock,envelope):
        # One native-resolution hold keeps hair and fine detail still at export.
        cfg = self.cfg
        half = min(span*.44,span*(.12+.26*cfg.intensity/100)/cfg.speed**.4)
        distance = abs(elapsed-cue)
        if distance>half:
            return frame
        if self.hold is None:
            self.hold = frame.copy()
        held = self.hold
        h,w = frame.shape[:2]
        if key=="bullet":
            progress = (elapsed-cue+half)/(2*half)
            angle = 5*sin(clock*2)*cfg.intensity/100
            ox,oy = POSITIONS.get(cfg.position,(.5,.5))
            matrix = cv.getRotationMatrix2D((w*ox,h*oy),angle,1.14+.23*progress)
            held = cv.warpAffine(held,matrix,(w,h),borderMode=cv.BORDER_REFLECT_101)
        weight = cfg.opacity/100*smooth((half-distance)/(.32*half))*envelope
        if cfg.color:
            color = tuple(bytes.fromhex(cfg.color.lstrip("#"))[::-1])
            held = mix(held,tint(cv.cvtColor(held,cv.COLOR_BGR2GRAY)/255,color),.18)
        return mix(frame,held,weight)

    def render(self,frame,local):
        if self.motion:
            frame = self.motion.render(frame,local)
        cfg,s = self.cfg,self.seg
        H,W = frame.shape[:2]
        ratio = min(1,640/max(H,W))
        w,h = round(W*ratio),round(H*ratio)
        x,y = grids(w,h)
        absolute = s.timeline_start+local
        begin=s.edits.get("start",0.)
        finish=min(s.timeline_duration,s.edits.get("end",s.timeline_duration))
        middle = (begin+finish)/2
        cues = (s.strong_beats or s.segment_beats) if cfg.sync else []
        bass = s.bass_hits if cfg.sync else []
        events = bass or cues
        def peak(times):
            return max((exp(-((absolute-b)/(.25 if cfg.reduced else .12))**2) for b in times),default=0.)
        span = min(finish-begin,cfg.duration)
        center = middle
        if events:
            cue = min(events,key=lambda b:abs(b-s.timeline_start-middle))-s.timeline_start
            center = max(begin+span/2,min(finish-span/2,cue))
        elapsed = local-center+span/2
        fade = min(.42,span*.24)
        envelope = smooth(elapsed/fade)*smooth((span-elapsed)/fade)
        envelope *= smooth((self.end-absolute)/min(1.8,self.end*.2))
        clock = (absolute if cfg.sync else local)*cfg.speed
        hold = next((k for k in self.keys if k in ("freeze","bullet")),None)
        if hold:
            anchor = span/2
            if events:
                anchor = min(.65*span,max(.35*span,cue-center+span/2))
            frame = self.stop_time(frame,hold,elapsed,span,anchor,clock,envelope)
            if len(self.keys)==1:
                return frame
        base = frame if ratio==1 else cv.resize(frame,(w,h),interpolation=cv.INTER_AREA)
        if not hold and TEMPORAL.intersection(self.keys):
            self.history.append((clock,base))
        if envelope<=0:
            return frame
        mask = self.protect(base,local,x,y)
        strength = cfg.intensity/100
        if cfg.sync:
            energy = np.interp(local,s.vfx_times,s.vfx_energy) if s.vfx_times else s.energy_value
            envelope *= .60+.4*energy
            if s.section:
                def response(events):
                    return max((exp(-abs(absolute-t)/(.065 if absolute<t else .29)) for t in events),default=0.)
                accent = max(response(cues),response(bass))
                envelope *= (.34 if s.protected else .76+.24*accent)
                from dataclasses import replace
                cfg = replace(cfg,density=max(1,round(cfg.density*(.55+.45*energy))))
        if self.closeup:
            envelope *= .48
        image = base
        detail = None
        for layer,key in enumerate(self.keys):
            if key==hold:
                continue
            origin = POSITIONS.get(cfg.position)
            if not origin:
                origin = (.24,.15) if key in ("sun","flare","anamorphic","volume","rays","pink") else (.5,.5)
            ox,oy = origin
            color = PALETTE.get(key,(99,194,255))
            if cfg.color:
                color = tuple(bytes.fromhex(cfg.color.lstrip("#"))[::-1])
            hit = peak(bass or cues) if key=="pulse" else peak(cues or bass)
            if not events:
                hit = .5+.5*cos(clock*3)
            weight = envelope*cfg.opacity/100*(.78**layer)
            if s.section and cfg.sync and key in ("gold","soft","highlight","flare","anamorphic","bloom","streak","rgb","pulse"):
                weight *= .55+.45*accent
            if key in ACCENTS:
                weight *= .48+.52*hit
            if cfg.reduced and key in ("glitch","burn","pulse","vhs","wave","rgb"):
                weight *= .53
            if key in PARTICLES:
                fx = particles(image,key,clock,cfg,origin,color,self.seed)
            elif key in TEMPORAL:
                fx = temporal(image,key,clock,self.history,x,y)
            else:
                fx = optics(image,key,clock,x,y,ox,oy,color,strength,hit,self.seed,cfg.reduced)
            if cfg.color and key not in PARTICLES:
                fx = mix(fx,tint(cv.cvtColor(fx,cv.COLOR_BGR2GRAY)/255,color),.23)
            if cfg.position!="Auto":
                loc = np.exp(-3*((x-ox)**2+(y-oy)**2))
            else:
                loc = 1.
            if key=="time":
                # Switch the entire time plane together, including the subject.
                alpha = np.full_like(x,min(1.,weight*strength))*loc
            else:
                alpha = np.minimum(1.,mask*loc*weight*strength)
            if ratio<1 and key in GEOMETRY | {"focus","bg"}:
                # Do not reintroduce the original sharp edges over warped pixels.
                detail = alpha if detail is None else np.maximum(detail,alpha)
            alpha = alpha[:,:,None]
            image = u8(image+(fx.astype(np.float32)-image)*alpha)
        if ratio==1:
            return image
        # Preserve high-frequency source detail under the effect layer.
        delta = cv.subtract(image,base,dtype=cv.CV_16S)
        if detail is not None:
            low = cv.resize(base,(W,H))
            blend = cv.resize(detail,(W,H))
            frame = cv.blendLinear(low,frame,blend,1-blend)
        return cv.add(frame,cv.resize(delta,(W,H)),dtype=cv.CV_8U)
