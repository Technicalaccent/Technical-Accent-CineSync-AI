"""Original display-referred BGR grading, tiled for large frames. No vendor LUTs."""
from functools import lru_cache
from pathlib import Path
import cv2 as cv
import numpy as np
from .output import local

LOOKS = {
    "Teal and orange": dict(split=74, contrast=14, saturation=10),
    "Romantic warm": dict(temperature=28, bloom=28, shadows=12, fade=6),
    "Soft pink": dict(tint=26, red=15, bloom=26, highlights=-10),
    "Golden hour": dict(temperature=45, red=14, highlights=20, glow=22),
    "Vintage cinema": dict(fade=32, grain=38, saturation=-27, temperature=20),
    "Amber negative": dict(contrast=22, red=12, green=4, grain=25, highlights=-22),
    "Soft green print": dict(green=12, blue=8, saturation=-18, shadows=20, fade=12),
    "Dark cinema": dict(exposure=-32, contrast=22, vignette=52, saturation=-15),
    "Studio contrast": dict(contrast=31, split=27, highlights=-16, sharpen=18),
    "Moody blue": dict(blue=34, temperature=-22, gamma=-15, fade=12),
    "Dreamy pastel": dict(bloom=48, saturation=-25, fade=18, exposure=14),
    "Luxury gold": dict(temperature=27, green=6, contrast=18, vibrance=23, vignette=20),
    "Retro tape": dict(grain=53, fade=23, tint=14, saturation=-30, lines=52),
    "Black and white": dict(saturation=-100, contrast=18),
    "Neon cyberpunk": dict(tint=32, blue=32, saturation=40, split=30, bloom=37),
    "Natural cinema": dict(vibrance=24, contrast=10, highlights=-18, sharpen=16),
    "Desaturated drama": dict(saturation=-65, contrast=25, gamma=-12, grain=13),
    "High contrast action": dict(contrast=48, sharpen=54, shadows=-12, saturation=10),
}
SIGNED = "brightness contrast exposure saturation temperature tint gamma highlights shadows red green blue".split()
POSITIVE = "balance sharpen vibrance vignette grain fade bloom glow split lines".split()


def signature(path):
    p = local(path)
    if p.suffix.lower()!=".cube" or not p.is_file() or p.stat().st_size>24*1024**2:
        raise ValueError("Select a local 3D .cube LUT under 24 MiB.")
    return str(p),p.stat().st_size,p.stat().st_mtime_ns


@lru_cache(maxsize=3)
def cube(path, size, modified):
    n = 0
    lo,hi = np.zeros(3),np.ones(3)
    rows = []
    with Path(path).open(encoding="utf-8-sig") as stream:
        for line in stream:
            parts = line.partition("#")[0].split()
            if not parts or parts[0]=="TITLE":
                continue
            if parts[0]=="LUT_3D_SIZE":
                n = int(parts[1])
                if not 2<=n<=65:
                    raise ValueError("Supported 3D LUT sizes are 2 to 65.")
            elif parts[0]=="DOMAIN_MIN":
                lo = np.asarray(parts[1:],dtype=np.float32)
            elif parts[0]=="DOMAIN_MAX":
                hi = np.asarray(parts[1:],dtype=np.float32)
            elif len(parts)==3 and len(rows)<n**3:
                rows.append(tuple(map(float,parts)))
            else:
                raise ValueError("Unsupported .cube line or incorrect data length.")
    table = np.array(rows,np.float32)
    if not n or len(rows)!=n**3 or lo.shape!=(3,) or hi.shape!=(3,) or not np.all(hi>lo) or not all(np.isfinite(x).all() for x in (table,lo,hi)):
        raise ValueError("Invalid LUT domain or data.")
    # .cube red index varies fastest, so BGR coordinates directly index this array.
    return table.reshape(n,n,n,3)[...,::-1],lo[::-1],hi[::-1]


def interpolate(x,lut):
    table,lo,hi = lut
    v = np.clip((x-lo)/(hi-lo),0,1)*(len(table)-1)
    base = np.minimum(v.astype(np.int32),len(table)-2)
    out = np.zeros_like(x)
    for corner in np.ndindex(2,2,2):
        idx = base+corner
        weight = np.prod(1-np.abs(v-idx),axis=2)
        out += table[tuple(idx.transpose(2,0,1))]*weight[...,None]
    return out


def grade(frame, values, seed=0, lut=None):
    h,w = frame.shape[:2]
    p = {key:float(v)/100 for key,v in values.items() if key in SIGNED+POSITIVE}
    get = lambda k:p.get(k,0.)
    gain = np.array([1+get("blue")*.5-get("temperature")*.35,
                     1+get("green")*.5-get("tint")*.28,
                     1+get("red")*.5+get("temperature")*.35],np.float32)
    if get("balance"):
        mean = np.maximum(1,np.array(cv.mean(frame)[:3]))
        gain *= 1+get("balance")*(np.clip(mean.mean()/mean,.65,1.5)-1)
    result = np.empty_like(frame)
    rng = np.random.default_rng(seed)
    for y in range(0,h,96):
        chunk = frame[y:y+96]
        x = chunk.astype(np.float32)/255
        x *= gain*2**(2*get("exposure"))
        x = (x-.45)*(1+get("contrast"))+.45+get("brightness")*.5
        lum = np.clip(cv.cvtColor(x,cv.COLOR_BGR2GRAY),0,1)[...,None]
        x += .36*(get("shadows")*(1-lum)**2+get("highlights")*lum**2)
        if get("split"):
            x += get("split")*((1-lum)*np.array([.18,.09,-.12])-lum*np.array([.16,.01,-.19]))
        sat = 1+get("saturation")
        if get("vibrance"):
            sat += get("vibrance")*(1-np.clip(np.ptp(x,axis=2),0,1))[...,None]
        x = lum+(x-lum)*sat
        if get("gamma"):
            x = np.maximum(x,0)**(2**(-get("gamma")))
        if lut is not None:
            x = interpolate(x,lut)
        x = x*(1-.6*get("fade"))+.28*get("fade")
        if get("vignette"):
            yy,xx = np.ogrid[y:y+len(chunk),:w]
            x *= 1-np.clip(((xx/w-.5)**2+(yy/h-.5)**2)*2*get("vignette"),0,.9)[...,None]
        if get("grain"):
            x += rng.normal(0,.085*get("grain"),(*x.shape[:2],1))
        x[::2] *= 1-.26*get("lines")
        result[y:y+len(chunk)] = np.clip(x*255+.5,0,255).astype(np.uint8)
    if get("sharpen"):
        k = get("sharpen")*2
        result = cv.addWeighted(result,1+k,cv.GaussianBlur(result,(0,0),1.5),-k,0)
    for name in ("bloom","glow"):
        if get(name):
            proxy = cv.resize(result,(max(2,w//5),max(2,h//5)),interpolation=cv.INTER_AREA)
            if name=="bloom":
                proxy = cv.subtract(proxy,(115,115,115,0))
            soft = cv.resize(cv.GaussianBlur(proxy,(0,0),3),(w,h))
            result = cv.addWeighted(result,1,soft,get(name)*.85,0)
    return result
