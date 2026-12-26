"""Music-length composition. Layer times are in project seconds, including for proxies."""
from copy import deepcopy
from math import isfinite
from .output import local

LANES = ("V1", "V2", "V3", "A1", "A2", "A3", "FX")
EFFECTS = ("Monochrome", "Exposure", "Blur", "Contrast", "Vignette")


def active(plan, lane):
    flags = plan.track_flags
    group = [k for k in LANES if k[0] == lane[0]]
    return not flags.get(lane, {}).get("mute") and (
        flags.get(lane, {}).get("solo") or not any(flags.get(k, {}).get("solo") for k in group))


def validate(plan):
    for lane, flags in plan.track_flags.items():
        if lane not in LANES or not set(flags) <= {"mute", "solo", "lock"}:
            raise ValueError("Invalid track state")
    for c in plan.layers:
        lane = c["lane"]
        if lane not in ("V2", "V3", "A2", "A3", "FX"):
            raise ValueError("Invalid overlay track")
        if lane == "FX":
            if c["effect"] not in EFFECTS:
                raise ValueError("Unknown adjustment")
        else:
            local(c["path"])
        for key, low, high in [
            ("start", 0, plan.music_duration), ("length", .04, plan.music_duration),
            ("in", 0, 1e7), ("speed", .5, 2), ("scale", 5, 200),
            ("x", -100, 100), ("y", -100, 100), ("rotation", -180, 180),
            ("amount", 0, 100)
        ]:
            if key in c and not (isfinite(c[key]) and low <= c[key] <= high):
                raise ValueError("Invalid layer " + key)
        if c["start"] + c["length"] > plan.music_duration + .0001:
            raise ValueError("Clip extends beyond the music")
        if lane != "FX" and c.get("in", 0) + c["length"] * c.get("speed", 1) > c["duration"] + .001:
            raise ValueError("Clip exceeds available source. Reduce speed or trim first.")


def change(plan, index, op, value=None):
    result = deepcopy(plan)
    result.edited = True
    if op == "flag":
        lane, key = value
        flags = result.track_flags.setdefault(lane, {})
        flags[key] = not flags.get(key)
    else:
        c = value if op == "add" else result.layers[index]
        if result.track_flags.get(c["lane"], {}).get("lock"):
            raise ValueError("Unlock the track first")
        if op == "add":
            result.layers.append(dict(c))
        elif op == "remove":
            result.layers.pop(index)
        elif op == "update":
            c.update(value)
        elif op == "split":
            left = value - c["start"]
            right = dict(c, start=value, length=c["length"]-left)
            right["in"] = c.get("in", 0) + left*c.get("speed", 1)
            c["length"] = left
            result.layers.insert(index+1, right)
        else:
            raise ValueError("Unknown track edit")
    validate(result)
    return result


def compose(cmd, plan, offset, duration, width, height, fps, bypass):
    """Append bounded local inputs and return a filter graph for the final encode."""
    validate(plan)
    graph, sound = [], []
    video, audio = "0:v", "1:a"
    if not active(plan, "V1"):
        graph.append("[0:v]drawbox=color=black:t=fill[black]")
        video = "black"
    if not active(plan, "A1"):
        sound.append("[1:a]volume=0[silent]")
        audio = "silent"
    if plan.mix:
        from .audio_mix import parameters
        gain = parameters(plan.mix)["music"]/100
        sound.append(f"[{audio}]volume={gain}[music]")
        audio = "music"
    inputs = 2
    mix = [audio]
    for i, c in sorted(enumerate(plan.layers), key=lambda pair: LANES.index(pair[1]["lane"])):
        lane = c["lane"]
        start = max(offset, c["start"])
        end = min(offset+duration, c["start"]+c["length"])
        if not active(plan, lane) or end <= start:
            continue
        at = start-offset
        strength = c.get("amount", 100)/100
        span = end-start
        if lane == "FX":
            if bypass or not strength:
                continue
            effect = {
                "Monochrome": f"hue=s={1-strength}",
                "Exposure": f"eq=brightness={strength*.3}",
                "Blur": f"gblur=sigma={strength*12}",
                "Contrast": f"eq=contrast={1+strength}",
                "Vignette": f"vignette=angle={strength*1.35}",
            }[c["effect"]]
            graph.append(f"[{video}]{effect}:enable='gte(t,{at})*lt(t,{at+span})'[v{i}]")
        else:
            speed = c.get("speed", 1)
            seek = c.get("in", 0)+(start-c["start"])*speed
            is_audio = lane.startswith("A")
            cmd.extend(["-ss", str(seek), "-t", str(span*speed),
                        "-protocol_whitelist", "file", "-i", str(local(c["path"]))])
            n = inputs
            inputs += 1
            if is_audio:
                sound.append(f"[{n}:a]asetpts=PTS-STARTPTS,atempo={speed},atrim=duration={span},"
                             f"volume={strength},adelay={round(at*1000)}:all=1,apad=whole_dur={duration}[a{i}]")
                mix.append(f"a{i}")
                continue
            scale = c.get("scale", 50)/100
            w, h = 2*round(width*scale/2), 2*round(height*scale/2)
            x, y = c.get("x", 0)/100, c.get("y", 0)/100
            angle = c.get("rotation", 0)
            graph.append(f"[{n}:v]setpts=(PTS-STARTPTS)/{speed},fps={fps},scale={w}:{h}:"
                         f"force_original_aspect_ratio=decrease,setsar=1,format=rgba,"
                         f"rotate={angle}*PI/180:ow=rotw({angle}*PI/180):oh=roth({angle}*PI/180):c=none,"
                         f"colorchannelmixer=aa={strength},setpts=PTS+{at}/TB[ov{i}]")
            graph.append(f"[{video}][ov{i}]overlay=x=(W-w)/2+W*{x}:y=(H-h)/2+H*{y}:"
                         f"eof_action=pass:repeatlast=0:enable='gte(t,{at})*lt(t,{at+span})'[v{i}]")
        video = f"v{i}"
    if len(mix) > 1:
        sound.append("".join(f"[{k}]" for k in mix) +
                     f"amix=inputs={len(mix)}:duration=first:normalize=0,alimiter=latency=1[mix]")
        audio = "mix"
    return graph, sound, video, audio
