"""File-to-file enhancement. Keep source timing, AI inference and encoding independent."""
from dataclasses import dataclass,asdict
from pathlib import Path
from contextlib import ExitStack
import os
import json
import hashlib
import shutil
import subprocess
import tempfile
import threading
import cv2 as cv
import numpy as np
from . import hardware,performance
from .capabilities import capabilities,require_tools
from .enhance_models import (SLOTS,Network,INFERENCE_LOCK,interpolate,faces,targets,tile_size,retry_tiles)
from .output import local
from .video_analyzer import probe_video_file


@dataclass(frozen=True)
class Settings:
    size:str="Original"
    width:int=1920
    height:int=1080
    rate:str="Source"
    fps:float=60
    slow:int=1
    interpolation:str="Off"
    quality:str="Balanced"
    upscale:str="Off"
    strength:int=75
    face:int=0
    spatial:int=0
    temporal:int=0
    block:int=0
    band:int=0
    sharp:int=0
    detail:int=0
    exposure:int=0
    contrast:int=0
    color:int=0
    deinterlace:bool=False
    flicker:bool=False
    stabilize:bool=False
    device:str="Automatic"
    tile:int=0
    threads:int=4
    half:bool=False


PRESETS={
    "Low quality to HD":dict(size="1080p",spatial=35,temporal=30,block=50,sharp=18),
    "4K Ultra HD":dict(size="4K",upscale="Real-ESRGAN 4x",strength=65,detail=10),
    "Romantic cinema":dict(spatial=15,temporal=12,sharp=8,color=4),
    "Cinematic restoration":dict(temporal=32,contrast=14,detail=22,band=24),
    "Old video restoration":dict(deinterlace=True,spatial=35,temporal=40,block=30,color=20,flicker=True),
    "Smooth 60 FPS":dict(rate="60",interpolation="FFmpeg motion"),
    "AI smooth 60 FPS":dict(rate="60",interpolation="RIFE midpoint"),
    "AI slow motion":dict(slow=2,interpolation="RIFE midpoint",quality="Fine"),
    "Anime enhancement":dict(upscale="Real-ESRGAN anime 4x",size="4x",block=25,band=24),
    "Low light recovery":dict(exposure=45,spatial=38,temporal=44,contrast=9),
    "Fast enhancement":dict(sharp=18,contrast=6),
    "Custom":{}
}


def layout(info,cfg):
    w,h=info.width,info.height
    if cfg.size=="Custom":w,h=cfg.width,cfg.height
    elif cfg.size!="Original":
        factor={"720p":720/min(w,h),"1080p":1080/min(w,h),"1440p":1440/min(w,h),
                "4K":2160/min(w,h),"2x":2,"4x":4}[cfg.size]
        w,h=w*factor,h*factor
        if cfg.size not in ("2x","4x") and abs(max(w,h)/min(w,h)-16/9)<.005:
            if w>=h:w=h*16/9
            else:h=w*16/9
    w,h=[round(n/2)*2 for n in (w,h)]
    fps={"Source":info.fps,"2x":info.fps*2,"4x":info.fps*4,"Custom":cfg.fps}.get(cfg.rate)
    if fps is None:fps=float(cfg.rate)
    if not (64<=min(w,h) and max(w,h)<=8192 and w*h<=33554432 and 1<=fps<=240):
        raise ValueError("Choose 64–8192 px, at most 32 megapixels, and 1–240 fps.")
    return w,h,fps


def filters(c,fps,count):
    seq=[]
    if c.deinterlace:seq.append("bwdif=mode=send_frame:parity=auto:deint=all")
    if c.flicker:seq.append("deflicker=size=5:mode=am")
    if c.stabilize:seq.append("deshake=edge=mirror")
    if c.block:seq.append(f"deblock=filter=weak:block=8:alpha={c.block*.002}:beta={c.block*.001}")
    if c.spatial or c.temporal:
        # hqdn3d interprets literal zero as auto. An epsilon effectively disables one axis.
        s,t=max(.001,c.spatial*.065),max(.001,c.temporal*.09)
        seq.append(f"hqdn3d={s}:{s*.75}:{t}:{t*.75}")
    if c.band:seq.append(f"deband=1thr={.001+c.band*.00035}:2thr={.001+c.band*.0003}:3thr={.001+c.band*.0003}")
    if c.exposure or c.contrast or c.color:
        seq.append(f"eq=gamma={1+c.exposure*.007}:contrast={1+c.contrast*.003}:saturation={1+c.color*.003}")
    if c.detail:seq.append(f"cas=strength={c.detail*.006}")
    if c.sharp:seq.append(f"unsharp=5:5:{c.sharp*.007}:3:3:0")
    if c.interpolation!="RIFE midpoint":
        seq.extend([f"setpts={c.slow}*(PTS-STARTPTS)","tpad=stop_mode=clone:stop_duration=1"])
        if c.interpolation=="FFmpeg motion":
            method="epzs" if c.quality=="Balanced" else "umh"
            seq.append(f"minterpolate=fps={fps}:mi_mode=mci:me={method}:scd=fdiff:scd_threshold=8")
        else:seq.append(f"fps={fps}")
        seq.extend([f"trim=end_frame={count}",f"setpts=N/({fps}*TB)"])
    return seq


def verify(path,w,h,fps,count,audio):
    raw=hardware.run("ffprobe","-v","error","-show_streams","-of","json",str(path))
    if not raw:raise ValueError("Unreadable enhanced file.")
    streams={s["codec_type"]:s for s in json.loads(raw)["streams"]}
    v=streams["video"]
    from fractions import Fraction
    if ((v["width"],v["height"])!=(w,h) or int(v["nb_frames"])!=count or
        abs(float(Fraction(v["avg_frame_rate"]))-fps)>.02 or
        abs(float(v["duration"])-count/fps)>.045 or ("audio" in streams)!=audio or
        (audio and abs(float(streams["audio"]["duration"])-count/fps)>.055)):
        raise ValueError("Enhanced output dimensions, rate, length or audio verification failed.")


def model_slots(c):
    return ([c.upscale] if c.upscale!="Off" and c.strength else [])+(
        ["RIFE midpoint"] if c.interpolation=="RIFE midpoint" else [])+(
        ["GFPGAN face"] if c.face else [])


def neural_frames(stream,c,info,models,free,fps,count,cancel,log):
    size=info.width*info.height*3
    def read():
        performance.cancelled(cancel)
        raw=stream.read(size)
        if len(raw)!=size:raise RuntimeError("Early end of the model input stream.")
        return np.frombuffer(raw,np.uint8).reshape(info.height,info.width,3)
    history={}
    rife=models.get("RIFE midpoint")
    if rife:
        a,b=read(),read()
        index=0
    scale=SLOTS.get(c.upscale,1)
    tile=tile_size(free,scale,c.tile)
    if c.upscale in models:log(f"Upscale tile core {tile}px, 12px context")
    for i in range(count):
        performance.cancelled(cancel)
        if rife:
            at=i*info.fps/(fps*c.slow)
            while index+1<=at:
                a,b=b,read()
                index+=1
            image=interpolate(a,b,at-index,rife,3 if c.quality=="Fine" else 2,cancel)
        else:image=read()
        if c.face:image=faces(image,models["GFPGAN face"],c.face/100,cancel,history)
        if c.upscale in models:
            result,tile=retry_tiles(image,models[c.upscale],scale,tile,cancel,log)
            if c.strength<100:
                base=cv.resize(image,(result.shape[1],result.shape[0]),interpolation=cv.INTER_CUBIC)
                image=cv.addWeighted(result,c.strength/100,base,1-c.strength/100,0)
            else:image=result
        yield np.ascontiguousarray(image)
    if c.face:
        log(f"Face regions processed across frames: {history.get('detections',0)}")


def pipeline(info,start,duration,stage,c,models,free,gpu,progress,log,cancel):
    w,h,fps=layout(info,c)
    count=max(1,round(duration*c.slow*fps))
    base=["ffmpeg","-nostdin","-hide_banner","-loglevel","error","-y","-filter_threads",str(c.threads)]
    source=["-threads",str(c.threads),"-ss",str(start),"-t",str(duration),
            "-protocol_whitelist","file","-i",info.path]
    pre=filters(c,fps,count)
    post=[f"scale={w}:{h}:force_original_aspect_ratio=decrease:flags=lanczos",
          f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2","setsar=1","format=yuv420p"]
    missing={x.split("=")[0] for x in pre+post}-capabilities(shutil.which("ffmpeg"))
    if missing:raise ValueError("FFmpeg lacks "+", ".join(sorted(missing)))
    encoder="h264_nvenc" if gpu else "libx264"
    log("Enhancement encoder "+encoder)
    cmd=base.copy()
    if models:
        if c.interpolation=="RIFE midpoint":
            pre.extend([f"fps={info.fps}","tpad=stop_mode=clone:stop=4"])
        scale=SLOTS[c.upscale] if c.upscale in models else 1
        decode=base+source+["-map","0:v:0","-an","-vf",",".join(pre),"-pix_fmt","bgr24","-f","rawvideo","pipe:1"]
        cmd+=["-f","rawvideo","-pix_fmt","bgr24","-s",f"{info.width*scale}x{info.height*scale}",
              "-framerate",str(fps),"-i","pipe:0"]
        if info.has_audio:cmd+=source
    else:
        cmd+=source
        post=pre+post
    cmd+=["-map","0:v:0","-vf",",".join(post),"-threads",str(c.threads),"-c:v",encoder]
    cmd+=["-preset","p5","-rc","vbr","-cq","18","-b:v","0"] if gpu else ["-preset","fast","-crf","18"]
    if info.has_audio:
        audio=["atempo=0.5"]*{1:0,2:1,4:2}[c.slow]+["apad",f"atrim=duration={count/fps}","asetpts=N/SR/TB"]
        cmd+=["-map","1:a:0" if models else "0:a:0","-af",",".join(audio),"-ar","48000","-c:a","aac","-b:a","192k"]
    cmd+=["-movflags","+faststart","-progress","pipe:1",str(stage)]
    with tempfile.TemporaryFile() as errors:
        procs=[]
        stop=threading.Event()
        failures=[]
        def monitor():
            while not stop.wait(.15):
                if shutil.disk_usage(stage.parent).free<128*1024**2:failures.append("Insufficient storage.")
                if cancel.is_set() or failures:
                    for p in procs:
                        if p.poll() is None:p.kill()
                    return
        def launch(args,**kwargs):
            p=subprocess.Popen(args,stderr=errors,creationflags=hardware.FLAGS,**kwargs)
            procs.append(p)
            return p
        guard=threading.Thread(target=monitor,daemon=True)
        def check():
            performance.cancelled(cancel)
            if failures:raise RuntimeError(failures[0])
        try:
            if models:reader=launch(decode,stdout=subprocess.PIPE)
            writer=launch(cmd,stdin=subprocess.PIPE if models else subprocess.DEVNULL,stdout=subprocess.PIPE)
            guard.start()
            def report():
                for line in writer.stdout:
                    if line.startswith(b"frame="):
                        n=int(line[6:])
                        progress(f"{encoder} · {n}/{count} frames",min(.97,.97*n/count))
            reporter=threading.Thread(target=report,daemon=True)
            reporter.start()
            try:
                if models:
                    for image in neural_frames(reader.stdout,c,info,models,free,fps,count,cancel,log):
                        writer.stdin.write(memoryview(image).cast("B"))
                    writer.stdin.close()
                    reader.stdout.close()
                rc=writer.wait()
            except (BrokenPipeError,OSError):
                check()
                rc=-1
            check()
            if rc:
                errors.seek(0)
                raise RuntimeError(errors.read().decode(errors="replace")[-1200:] or "FFmpeg failed.")
            reporter.join()
        finally:
            stop.set()
            if guard.ident:guard.join()
            for p in procs:
                if p.poll() is None:p.kill()
                p.wait()
                for pipe in (p.stdin,p.stdout):
                    if pipe:
                        try:pipe.close()
                        except OSError:pass
    verify(stage,w,h,fps,count,info.has_audio)
    return encoder


def enhance(source,output,c,registry,cache,progress_cb,log_cb,cancel_event,start=0,length=None):
    require_tools()
    cancel=cancel_event
    performance.cancelled(cancel)
    path=local(source)
    dest=local(output)
    root=local(cache)
    if dest.exists() or dest.suffix.lower()!=".mp4" or root in dest.parents:
        raise ValueError("Choose a new MP4 outside the enhancement cache. Existing files are never replaced.")
    dest.parent.mkdir(parents=True,exist_ok=True)
    info=probe_video_file(str(path))
    duration=min(info.duration-start,length if length is not None else info.duration)
    if start<0 or duration<=0:raise ValueError("Invalid source range.")
    w,h,fps=layout(info,c)
    if c.slow not in (1,2,4) or not 1<=c.threads<=32 or not 0<=c.tile<=1024:
        raise ValueError("Invalid timing or inference budget.")
    if c.interpolation!="Off" and fps*c.slow<=info.fps+.001:
        raise ValueError("Interpolation requires more frames. Raise output fps or choose slow motion.")
    if c.face:
        from .tracking import detector
        if detector().process is None:raise RuntimeError("Windows face detection is unavailable. Disable face restoration.")
    rows={k:registry.verified(k,cancel) for k in model_slots(c)}
    if rows and hardware.source(str(path)).get("side_data_list"):
        raise ValueError("Normalize source rotation before neural processing.")
    stat=path.stat()
    key=hashlib.sha256(json.dumps([2,str(path),stat.st_mtime_ns,stat.st_size,float(start),float(duration),asdict(c),rows],
                                sort_keys=True).encode()).hexdigest()
    cached=root/(key+".mp4")
    count=max(1,round(fps*duration*c.slow))
    free_ram=hardware.ram()[1]
    area=info.width*info.height
    estimate=256+w*h*48//1048576
    if rows:estimate+=area*(40+10*SLOTS.get(c.upscale,1)**2)//1048576+sum(r["size"] for r in rows.values())*2//1048576
    if free_ram and estimate>free_ram*.78:raise MemoryError("Insufficient available RAM. Try a smaller scale or close other work.")
    if shutil.disk_usage(dest.parent).free<128*1024**2:raise OSError("Insufficient output space.")
    with ExitStack() as stack:
        def acquire(lock):
            while not lock.acquire(timeout=.2):performance.cancelled(cancel)
            stack.callback(lock.release)
        acquire(INFERENCE_LOCK)
        if c.device!="CPU":acquire(performance.gpu_slot)
        acquire(performance.slots)
        with tempfile.TemporaryDirectory(dir=dest.parent,prefix="cs-enhance-") as temp:
            stage=Path(temp)/"result.mp4"
            if cached.is_file():
                try:
                    verify(cached,w,h,fps,count,info.has_audio)
                    copy(cached,stage,cancel)
                    log_cb("Reused verified enhancement cache")
                except ValueError:log_cb("Ignoring invalid cached result.")
            if not stage.exists():
                free=hardware.gpu().get("free_MiB") if c.device!="CPU" else None
                gpu=c.device!="CPU" and (free is None or free>512) and hardware.encoder("h264")
                learned=any(row.get("backend")=="torch" for row in rows.values())
                cuda=bool(rows and c.device!="CPU" and (free is None or free>512) and (learned or targets()))
                if rows and not cuda:log_cb("CPU neural inference")
                if rows:
                    old=cv.getNumThreads()
                    cv.setNumThreads(c.threads)
                    stack.callback(cv.setNumThreads,old)
                for attempt in range(2):
                    models={}
                    try:
                        for k,row in rows.items():
                            use=cuda and not models and (row.get("backend")=="torch" or bool(targets()))
                            half=use and c.half and cv.dnn.DNN_TARGET_CUDA_FP16 in targets()
                            if use and row.get("backend")!="torch":log_cb(f"Requesting DNN CUDA for {k}, FP16 {half}")
                            models[k]=Network(k,row,use,half)
                        pipeline(info,start,duration,stage,c,models,free if cuda else None,gpu,progress_cb,log_cb,cancel)
                        for key in models:
                            if hasattr(models[key],"report"):log_cb(models[key].report())
                        break
                    except (cv.error,RuntimeError,MemoryError) as exc:
                        performance.cancelled(cancel)
                        if attempt or not (gpu or cuda):raise
                        log_cb(f"Acceleration failed: {exc}. Retrying on CPU.")
                        gpu=cuda=False
                    finally:
                        models.clear()
                        if learned:
                            import sys
                            torch=sys.modules.get("torch")
                            if torch and torch.cuda.is_initialized():torch.cuda.empty_cache()
                performance.cancelled(cancel)
                try:
                    root.mkdir(parents=True,exist_ok=True)
                    if stage.stat().st_size<2*1024**3 and shutil.disk_usage(root).free>stage.stat().st_size+256*1024**2:
                        with tempfile.TemporaryDirectory(dir=root) as temp_cache:
                            temp_path=Path(temp_cache)/"cache.mp4"
                            copy(stage,temp_path,cancel)
                            os.replace(temp_path,cached)
                        total=0
                        for file in sorted(root.glob("*.mp4"),key=lambda p:p.stat().st_mtime,reverse=True):
                            if len(file.stem)!=64 or any(x not in "0123456789abcdef" for x in file.stem) or file.is_symlink():continue
                            total+=file.stat().st_size
                            if total>2*1024**3 and not file.samefile(path):file.unlink()
                except OSError as exc:log_cb(f"Cache write skipped: {exc}")
            performance.cancelled(cancel)
            # Same-volume atomic create. No replace even if another job won the filename race.
            if os.name=="nt":os.rename(stage,dest)
            else:os.link(stage,dest)
    progress_cb("Verified "+dest.name,1.)
    return str(dest)


def copy(source,dest,cancel):
    with source.open("rb") as a,dest.open("xb") as b:
        for chunk in iter(lambda:a.read(1024**2),b""):
            performance.cancelled(cancel)
            b.write(chunk)
