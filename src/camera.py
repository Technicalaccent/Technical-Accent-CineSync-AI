"""Local, image-space camera choreography. No generated views or depth model."""
from dataclasses import dataclass
from math import cos, sin, pi, radians, ceil
import random

import cv2
import numpy as np

MOVES = {
    "in": "Slow Dolly In", "out": "Slow Dolly Out",
    "super_in": "Super Dolly In", "super_out": "Super Dolly Out",
    "crash_in": "Crash Zoom In", "crash_out": "Crash Zoom Out",
    "vertigo": "Dolly Zoom (simulated)", "arc_l": "Arc Left (simulated)",
    "arc_r": "Arc Right (simulated)", "pan_l": "Pan Left", "pan_r": "Pan Right",
    "up": "Tilt Up", "down": "Tilt Down", "dutch": "Dutch Angle",
    "whip": "Whip Pan", "hand": "Handheld Camera", "rotate": "Smooth Camera Rotation",
    "yoyo": "YoYo Zoom", "fish": "Fisheye Lens", "crane_up": "Crane Up (simulated)",
    "crane_down": "Crane Down (simulated)", "focus": "Focus Change (approx.)",
    "depth": "Parallax (approx.)", "freeze": "Bullet Time (freeze + zoom)",
    "push": "Cinematic Push In", "pull": "Cinematic Pull Back",
    "float": "Floating Camera", "reveal": "Dramatic Reveal", "orbit": "Smooth Orbit (simulated)",
}

# Base editing style, movement palette, strength, speed, percentage of clips.
PROFILES = {
    "Romantic Cinematic": (None, "in out float push depth rotate", 40, .85, 55),
    "Romantic Unplugged": (None, "float out focus in", 32, .75, 42),
    "DJ Beat Sync": (None, "crash_in whip yoyo hand rotate crash_out", 68, 1.45, 64),
    "Emotional Slow Motion": (None, "pull out crane_up float", 38, .72, 48),
    "Cinematic Trailer": (None, "reveal super_in dutch freeze", 62, 1.15, 60),
    "Instagram Reels": (None, "arc_l yoyo pan_r crash_in hand", 52, 1.3, 58),
    "Higgsfield Inspired Cinematic": ("Cinematic Trailer", "orbit reveal crane_up vertigo push", 63, 1.05, 68),
    "Romantic Cinematic Pro": ("Romantic Cinematic", "push pull float depth arc_l rotate", 45, .82, 62),
    "Dreamy Love Story": ("Romantic Unplugged", "float focus in depth out", 34, .68, 52),
    "Wedding Cinematic": ("Romantic Cinematic", "crane_down arc_r push float pull", 42, .88, 59),
    "Emotional Camera Motion": ("Emotional Slow Motion", "pull focus depth in crane_up", 37, .76, 46),
    "DJ Dynamic Camera": ("DJ Beat Sync", "crash_in crash_out whip yoyo hand rotate super_in", 74, 1.55, 72),
    "Luxury Cinematic": ("Romantic Unplugged", "pan_l pan_r orbit arc_l out", 39, .79, 50),
    "Hollywood Camera Motion": ("Cinematic Trailer", "reveal dutch super_out crane_down arc_r freeze", 66, 1.12, 65),
}


@dataclass(frozen=True)
class Camera:
    enabled: bool = False
    mode: str = "auto"
    intensity: int = 50
    speed: float = 1
    duration: float = 3
    frequency: int = 60
    blur: int = 30
    sync: bool = True
    selected: tuple = ()
    seed: int = 42


def choreography(plan, config):
    """Return one shot per eligible clip, stable between preview and export."""
    shots = {}
    if not config or not config.enabled or not config.intensity:
        return shots
    rng = random.Random(config.seed)
    profile = PROFILES.get(plan.preset_name, PROFILES["Romantic Cinematic"])
    palette = profile[1].split()
    previous = None
    eligible = [s for s in plan.segments if not config.selected or s.index in config.selected]
    count = ceil(len(eligible) * config.frequency / 100)
    # Spread moves over the timeline, favouring strong musical events in each bin.
    for j in range(count):
        group = eligible[j*len(eligible)//count:(j+1)*len(eligible)//count]
        def score(s):
            if not config.sync:
                return rng.random()
            return (bool(s.bass_hits)*.35 + bool(s.strong_beats)*.3 +
                    s.energy_value*.25 + rng.random()*.2)
        seg = max(group, key=score)
        dance = plan.preset_name.startswith("DJ ")
        energetic = (seg.energy_level == "high" or (plan.bpm >= 125 and seg.energy_value > .52)
                     or (dance and bool(seg.bass_hits) and seg.energy_level != "calm"))
        pool = palette
        if config.mode == "random":
            pool = list(MOVES)
        elif config.mode != "auto":
            pool = [config.mode]
        elif config.sync:
            fast = {"crash_in", "crash_out", "whip", "yoyo", "hand", "super_in", "rotate"}
            if energetic:
                accents = [m for m in palette if m in fast]
                pool = accents if dance else palette + accents
                if seg.bass_hits and "hand" in pool:
                    pool = pool + ["hand", "crash_in"]
            else:
                pool = [m for m in palette if m not in fast or m == "rotate" and not dance] or ["in", "out", "float"]
        if plan.intelligent:
            if seg.protected:
                pool = ["in","out"]
            elif config.mode=="auto":
                if seg.section in ("Intro","Quiet","Outro"):
                    pool = ["in","out","float"]
                elif seg.section=="Build":
                    pool = ["push","in"]
                elif seg.section in ("Drop","Climax"):
                    pool = ["crash_in"] if seg.section=="Drop" else ["rotate","hand","whip"]
                elif seg.energy_level=="high":
                    pool = palette + ["rotate","yoyo"]
        kind = rng.choice([m for m in pool if m != previous] or pool)
        previous = kind
        length = seg.timeline_duration
        span = min(length, config.duration)
        middle = length / 2
        if config.sync:
            for events in (seg.bass_hits, seg.strong_beats, seg.segment_beats):
                times = [t-seg.timeline_start for t in events if .15*length < t-seg.timeline_start < .85*length]
                if times:
                    middle = min(times, key=lambda t: abs(t-length/2))
                    break
            if kind in ("crash_in", "crash_out", "hand", "whip", "yoyo"):
                span = min(span, 120 / max(60, seg.tempo or plan.bpm))
        if plan.intelligent and seg.section=="Drop" and config.sync:
            middle = min(.12,length*.22)
        # Asymmetric handles allow the peak to stay on the chosen beat.
        shots[seg.index] = (kind, middle, min(span/2, middle), min(span/2, length-middle))
    return shots


def ease(t):
    t = max(0., min(1., t))
    return t*t*(3-2*t)


class Motion:
    """A bounded frame stream. Coordinates denote camera travel in frame units."""
    def __init__(self, shot, config, fps):
        self.kind, self.mid, self.left, self.right = shot
        self.cfg, self.fps = config, fps
        self.k = config.intensity / 100
        self.still = None
        self.maps = None

    def phase(self, t):
        half = self.left if t < self.mid else self.right
        u = max(-1., min(1., (t-self.mid)/max(1/self.fps, half)))
        # Speed changes the velocity profile without moving the beat anchor.
        return ease(.5 + .5*u*(1+(self.cfg.speed-1)*(1-u*u)*.48))

    def pose(self, p):
        m = self.kind
        x = y = a = z = 0.
        q = 2*p-1
        wave = sin(pi*p)
        if m in ("in", "out"):
            z = .16*(p if m == "in" else 1-p)
        elif m in ("super_in", "super_out"):
            z = .48*(p*p if m == "super_in" else (1-p)**2)
        elif m in ("crash_in", "crash_out"):
            jump = ease(.5+q*2.3)
            z = .42*(jump if m == "crash_in" else 1-jump)
        elif m in ("push", "pull"):
            f = p if m == "push" else 1-p
            z, y = .27*f, -.028*f
        elif m in ("arc_l", "arc_r"):
            sign = 1 if m == "arc_r" else -1
            x, y, a = sign*.063*q, -.026*wave, sign*3*wave
        elif m in ("pan_l", "pan_r"):
            x = .085*q*(1 if m == "pan_r" else -1)
        elif m in ("up", "down"):
            y = .077*q*(1 if m == "down" else -1)
        elif m == "dutch":
            a = 10*p
        elif m == "whip":
            x = .116*(2*ease(.5+q*1.9)-1)
        elif m == "hand":
            x = .024*wave*(sin(17*p)+.4*sin(41*p))
            y, a = .018*wave*cos(23*p), 1.7*wave*sin(19*p)
        elif m == "rotate":
            a = q*6
        elif m == "yoyo":
            z = .34*wave**2
        elif m in ("crane_up", "crane_down"):
            f = p if m == "crane_up" else 1-p
            y, z = .07*(1-2*f), .15*(1-f)
        elif m == "depth":
            x = .06*q
        elif m == "freeze":
            z, a = .32*p, 3*wave
        elif m == "float":
            x, y, a = .034*sin(2*pi*p), -.032*wave, 1.5*cos(pi*p)
        elif m == "reveal":
            z, y, a = .39*(1-p), .064*(1-p), -5*(1-p)
        elif m == "orbit":
            x, y, a, z = .052*sin(2*pi*p), .035*cos(2*pi*p), 3*sin(2*pi*p), .09*wave
        return x*self.k, y*self.k, a*self.k, z*self.k

    def render(self, frame, t):
        h, w = frame.shape[:2]
        m, p = self.kind, self.phase(t)
        if m == "focus":
            sigma = (1-p)*self.k*min(w,h)*.019
            if sigma <= .25:
                return frame
            scale = min(1., 3/sigma)
            small = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
            return cv2.resize(cv2.GaussianBlur(small, (0,0), sigma*scale), (w,h))
        if m == "freeze" and .32 <= p <= .87:
            if self.still is None:
                self.still = frame.copy()
            weight = 1-ease((p-.70)/.17)
            frame = cv2.addWeighted(self.still, weight, frame, 1-weight, 0)
        if m in ("fish", "vertigo", "depth"):
            return self.lens(frame, p)
        # Compute overscan over the entire path so pans never breathe at centre.
        if not hasattr(self, "cover"):
            self.cover = 1.
            for i in range(101):
                x,y,a,_ = self.pose(i/100)
                c,s = abs(cos(radians(a))), abs(sin(radians(a)))
                self.cover = max(self.cover, c+s*h/w+2*abs(x), c+s*w/h+2*abs(y))
        def sample(phase):
            x,y,a,z = self.pose(phase)
            scale = self.cover + z
            matrix = cv2.getRotationMatrix2D(((w-1)/2,(h-1)/2), a, scale)
            if hasattr(self,"anchor"):
                seg,aspect = self.anchor
                times = [v[0] for v in seg.track]
                now = seg.source_start+t*seg.speed_factor
                for axis,(size,fraction) in enumerate(((w,min(1.,aspect/seg.source_ratio)),(h,min(1.,seg.source_ratio/aspect)))):
                    value = np.interp(now,times,[v[axis+1] for v in seg.track])
                    centre = np.clip(value,fraction/2,1-fraction/2)
                    offset = np.clip((value-centre)/fraction,-.35,.35)
                    matrix[axis,2] -= offset*size*z
            matrix[:,2] -= (x*w,y*h)
            return cv2.warpAffine(frame, matrix, (w,h), flags=cv2.INTER_CUBIC,
                                  borderMode=cv2.BORDER_REFLECT_101)
        shutter = self.cfg.blur/100 / self.fps * .5
        if hasattr(self,"beats") and self.cfg.sync:
            distance = min((abs(t-b) for b in self.beats),default=1.)
            shutter *= .6+1.2*max(0,1-distance/.23)
        lo, hi = self.phase(t-shutter), self.phase(t+shutter)
        if not shutter or abs(hi-lo)*max(w,h)*self.k < 2:
            return sample(p)
        result = sample(p)
        for n, phase in enumerate((lo, hi), 2):
            result = cv2.addWeighted(result, 1-1/n, sample(phase), 1/n, 0)
        return result

    def lens(self, frame, p):
        h,w = frame.shape[:2]
        # A coarse UV mesh avoids retaining several full 4K float grids.
        if self.maps is None:
            y,x = np.mgrid[-1:1:145j,-1:1:257j].astype(np.float32)
            self.maps = x,y,np.minimum(1., (x*x+y*y)*.5)
        x,y,r = self.maps
        if self.kind == "depth":
            u = x*.89 + self.k*(2*p-1)*(.025+.08*(1-np.exp(-6*r)))
            v = y*.89
        else:
            if self.kind == "fish":
                scale = 1-.30*self.k*sin(pi*p)*(1-r)
            else:
                scale = 1-.24*self.k*p*r
            u,v = x*scale,y*scale
        # Align mesh nodes with pixel centres when upsampling.
        uv = np.dstack(((u+1)*(w-1)/2, (v+1)*(h-1)/2))
        coords = cv2.resize(uv, (w,h), interpolation=cv2.INTER_LINEAR)
        return cv2.remap(frame, coords, None, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT_101)
