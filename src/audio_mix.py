"""Stream the primary track to a temporary stereo stem without opening all sources at once."""
from pathlib import Path
import math
import subprocess
import numpy as np
import soundfile as sf
from .output import local
from .tracks import active

RATE = 48000


def parameters(mix):
    values = {}
    for key, default, limit in (("music",100,150),("original",0,100),("fade_in",0,10),
                                ("fade_out",0,10),("crossfade",0,.5)):
        number = float(mix.get(key,default))
        if not math.isfinite(number) or not 0<=number<=limit:
            raise ValueError("Invalid mix parameter "+key)
        values[key] = number
    return values


def ramp_delay(seconds, strength):
    """Peak timing shift. Bound the slope to keep the map increasing."""
    return min(.16,seconds*.12)*max(0.,min(1.,float(strength)))


def warped_block(reader, pos, n, count, delay):
    # Invert the video PTS map at sample resolution. Read only this block's source range.
    phase = np.linspace(0.,1.,2049)
    source = phase*count
    output = source + .5*delay*RATE*(1-np.cos(2*np.pi*phase))
    indices = np.interp(np.arange(pos,pos+n),output,source)
    start = int(indices[0])
    reader.seek(min(start,len(reader)))
    x = reader.read(int(indices[-1])-start+2,dtype="float32",fill_value=0)
    offsets = indices-start
    left = offsets.astype(int)
    return x[left]+(x[left+1]-x[left])*(offsets-left)[:,None]


def stem(plan, folder, run, cancel, log, beat_on=True):
    values = parameters(plan.mix)
    if not values["original"] or not active(plan,"V1"):
        return None
    dest = Path(folder)/"original.wav"
    shot = Path(folder)/"source.wav"
    has_audio = {}
    tail = np.empty((0,2),np.float32)
    first = plan.segments[0].timeline_start
    with sf.SoundFile(dest,"w",RATE,2,subtype="FLOAT",format="RF64") as out:
        for i,s in enumerate(plan.segments):
            if cancel and cancel.is_set():
                raise RuntimeError("Render cancelled")
            source = str(local(s.source_path))
            if source not in has_audio:
                has_audio[source] = bool(subprocess.check_output(
                    ["ffprobe","-v","error","-protocol_whitelist","file","-select_streams","a:0",
                     "-show_entries","stream=index","-of","csv=p=0",source],
                    timeout=15,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)).strip())
            count = round((s.timeline_end-first)*RATE)-out.tell()
            next_len = plan.segments[i+1].timeline_duration if i+1<len(plan.segments) else 0.
            overlap = round(RATE*min(values["crossfade"],s.timeline_duration*.4,next_len*.4))
            if count<=0:
                raise ValueError("Invalid audio timeline")
            # Use available post-cut handles for the overlap. Pad unavailable source ends.
            audible = has_audio[source] and s.edits.get("velocity",{}).get("mode","Normal")=="Normal"
            if audible:
                speed = min(2.,max(.25,float(s.speed_factor)))
                cmd = ["ffmpeg","-nostdin","-v","error","-y","-ss",str(s.source_start),
                       "-t",str((count+overlap)/RATE*speed+.1),"-protocol_whitelist","file",
                       "-i",source,"-map","0:a:0","-vn","-af",(f"atempo=0.5,atempo={2*speed},apad" if speed<.5 else f"atempo={speed},apad"),
                       "-ar",str(RATE),"-ac","2","-t",str((count+overlap)/RATE),
                       "-c:a","pcm_f32le",str(shot)]
                if run(cmd,cancel_event=cancel,log_cb=log)[0]:
                    raise RuntimeError("Source audio decode failed for "+Path(source).name)
            delay = 0.
            if "speed_ramp" in s.beat_effects and (beat_on or s.edits.get("beat")) and "beat_strength" in s.edits:
                delay = ramp_delay(s.timeline_duration,s.edits["beat_strength"])
            reader = sf.SoundFile(shot) if audible else None
            try:
                for pos in range(0,count,RATE):
                    if cancel and cancel.is_set():
                        raise RuntimeError("Render cancelled")
                    n = min(RATE,count-pos)
                    if not reader:
                        samples = np.zeros((n,2),np.float32)
                    elif delay:
                        samples = warped_block(reader,pos,n,count,delay)
                    else:
                        samples = reader.read(n,dtype="float32",fill_value=0)
                    if not pos and len(tail):
                        k = min(len(tail),n)
                        fade = np.linspace(0,1,k)[:,None]
                        samples[:k] = tail[:k]*(1-fade)+samples[:k]*fade
                    out.write(samples)
                if reader and delay:
                    reader.seek(min(len(reader),count))
                tail = reader.read(overlap,dtype="float32",fill_value=0) if reader else np.zeros((overlap,2),np.float32)
            finally:
                if reader:
                    reader.close()
    return str(dest)


def finish(cmd, sound, label, mix, duration, source):
    v = parameters(mix)
    # A1 volume is applied before the A2/A3 mix in tracks.compose.
    if source:
        index = cmd.count("-i")
        cmd.extend(["-protocol_whitelist","file","-i",source])
        sound.append(f"[{index}:a]volume={v['original']/100}[original]")
        dry = "original"
        if mix.get("duck"):
            # Let the detector drain beyond the final music block without extending V1.
            sound.extend(["[original]asplit=2[voice][detector]",
                          "[detector]apad=pad_dur=0.25[key]",
                          f"[{label}][key]sidechaincompress=threshold=0.035:ratio=6:attack=20:release=320[ducked]"])
            label,dry = "ducked","voice"
        sound.append(f"[{label}][{dry}]amix=inputs=2:duration=first:normalize=0[combined]")
        label = "combined"
    chain = []
    if mix.get("normalize"):
        chain.append("dynaudnorm=f=150:g=7:p=0.9:m=5")
    # Leave headroom for lossy AAC reconstruction and downstream resampling.
    chain.append("alimiter=limit=0.65:level=0:latency=1")
    for direction,key in (("in","fade_in"),("out","fade_out")):
        length = min(duration/2,v[key])
        if length:
            start = 0 if direction=="in" else duration-length
            chain.append(f"afade=t={direction}:st={start}:d={length}")
    # Buffered filters can return a short tail. Pin the mix to the export sample clock.
    samples = round(duration * RATE)
    chain.extend([f"aresample={RATE}", f"apad=whole_len={samples}",
                  f"atrim=end_sample={samples}", "asetpts=N/SR/TB"])
    sound.append(f"[{label}]"+",".join(chain)+"[master]")
    return "master"
