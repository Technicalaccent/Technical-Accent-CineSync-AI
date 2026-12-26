"""Unified catalog. IDs are qualified by track to avoid collisions."""
from .models import TRANSITION_LABELS, CONCRETE_TRANSITIONS, BEAT_EFFECT_TYPES
from .camera import MOVES, PROFILES
from .visual import LABELS, LIBRARY, PARTICLES, GRADES, STYLES
from .presets import get_preset

CATEGORIES = ("Cinematic Transitions","Higgsfield-Inspired Camera Motion","Romantic Effects",
              "Particles","Lighting Effects","Lens Effects","Environmental Effects","DJ Effects",
              "Music-Reactive Effects","Slow Motion","Color Grading","Special VFX")
TRACKS = {"transition":1,"camera":2,"vfx":3,"grade":0,"speed":0,"beat":0}
CATALOG = {}


def register(track, entries, group):
    for key,name in entries.items():
        groups = {group}
        if track=="vfx":
            if key in PARTICLES:
                groups.add(3)
            if key in ("lens","flare","anamorphic","rgb","rainbow","aberration","focus","prism","vignette"):
                groups.add(5)
            if key in ("pulse","wave","flare","streak","gold","bloom","highlight","rgb"):
                groups.add(8)
        if key in ("whip","whip_pan","spin","crash_in","rgb_glitch","glitch","streak","speed","pulse","wave","yoyo","bass_zoom"):
            groups.add(7)
        if key=="speed_ramp":
            groups.add(9)
        CATALOG[track+"-"+key]=(name,groups)


register("transition",{k:TRANSITION_LABELS[k] for k in CONCRETE_TRANSITIONS},0)
register("camera",MOVES,1)
for g,entries in zip((2,4,6,11),LIBRARY.values()):
    register("vfx",entries,g)
register("beat",{k:k.replace("_"," ").title() for k in BEAT_EFFECT_TYPES},8)
register("speed",{"half":"Half speed","gentle":"Slow motion 75%"},9)
register("grade",{k:k.title()+" grade" for k in GRADES},10)


def recommended(preset):
    base=get_preset(preset)
    keys=["transition-"+k for k in base.preferred_transitions]
    keys+=["camera-"+k for k in PROFILES[preset][1].split()]
    keys+=["beat-"+k for k in base.preferred_beat_effects]
    if preset in STYLES:
        style=STYLES[preset]
        keys+=["vfx-"+k for k in style[2].split()]+["grade-"+style[4]]
    return keys


def description(uid):
    track,key=uid.split("-",1)
    intro={"transition":"Blends this shot into the next at the cut.",
           "camera":"Simulates camera travel in 2D using the existing image.",
           "vfx":"Composites a local 2D layer over the clip.",
           "beat":"Triggers the video effect from the clip's beat grid.",
           "speed":"Slows the source within its music slot.",
           "grade":"Replaces the clip's color grade."}[track]
    return CATALOG[uid][0]+"  |  "+intro+"  Drop on "+["Video","Transitions","Camera","VFX"][TRACKS[track]]+"."
