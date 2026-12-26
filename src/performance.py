"""Resource policy scoped to the render worker, including nested FFmpeg calls."""
from contextvars import ContextVar
from fractions import Fraction
from functools import wraps
from pathlib import Path
import os
import shutil
import tempfile
import threading
from . import hardware

active=ContextVar("render_settings",default=None)
workspace=ContextVar("temporary_render_root",default=None)
gpu_slot=threading.Semaphore(1)
slots=threading.Semaphore(2)


def cancelled(event):
    if event and event.is_set():raise RuntimeError("Render cancelled.")


def guarded(fn):
    @wraps(fn)
    def render(plan,settings,progress_cb=None,log_cb=None,cancel_event=None):
        from dataclasses import replace
        cancelled(cancel_event)
        if settings.processing=="CPU":settings=replace(settings,use_gpu=False)
        if settings.threads<0 or settings.threads>64 or settings.ram_mb<256 or settings.temp_mb<64 or settings.cache_mb<0:
            raise ValueError("Invalid render resource limits.")
        locks=[]
        token=active.set(settings)
        folder=workspace.set(None)
        try:
            required=[gpu_slot,slots] if settings.use_gpu else [slots]
            if any(s.edits.get("velocity",{}).get("rife") for s in plan.segments):
                from .enhance_models import INFERENCE_LOCK
                required.insert(0,INFERENCE_LOCK)
            for lock in required:
                while not lock.acquire(timeout=.2):cancelled(cancel_event)
                locks.append(lock)
            cancelled(cancel_event)
            return fn(plan,settings,progress_cb,log_cb,cancel_event)
        except MemoryError as exc:
            raise RuntimeError(f"RAM limit or allocation failure. {exc} Reduce resolution or stop concurrent jobs.") from exc
        finally:
            workspace.reset(folder)
            active.reset(token)
            for lock in reversed(locks):lock.release()
    return render


def limited(cmd):
    cfg=active.get()
    if not cfg or not cfg.threads:return cmd
    n=str(cfg.threads)
    result=[cmd[0],"-filter_threads",n,"-filter_complex_threads",n]
    for i,arg in enumerate(cmd[1:],1):
        if arg=="-i":result.extend(["-threads",n])
        result.append(n if cmd[i-1]=="-filter_complex_threads" else arg)
    if "-c:v" in cmd and "copy" not in cmd:result[-1:-1]=["-threads",n]
    return result


def space(extra=0):
    root=workspace.get()
    cfg=active.get()
    if not cfg or not root:return
    used=sum(f.stat().st_size for f in Path(root).iterdir() if f.is_file())
    if used+extra>cfg.temp_mb*1048576 or shutil.disk_usage(root).free<extra+67108864:
        raise OSError("Temporary storage budget exhausted. Increase the limit or shorten the range.")


def dimensions(cfg,plan,w,h,fps):
    free=hardware.ram()[1]
    allowance=min(cfg.ram_mb,int(free*.75) if free else cfg.ram_mb)
    if cfg.is_preview and cfg.preview_size:
        size=cfg.preview_size
        if size=="Adaptive":
            size="360" if allowance<1200 or any(s.edits.get("stack") for s in plan.segments) else "480"
        if size=="Source":
            src=hardware.source(plan.segments[0].source_path)
            short=min(src.get("width",w),src.get("height",h))
        else:short=int(size)
        factor=short/min(w,h)
        w,h=[max(2,round(v*factor/2)*2) for v in (w,h)]
    elif not cfg.is_preview:
        if cfg.custom_width or cfg.custom_height:
            w,h=cfg.custom_width,cfg.custom_height
        if cfg.match_source:
            rate=Fraction(hardware.source(plan.segments[0].source_path).get("avg_frame_rate","0"))
            if not 1<=rate<=120:raise ValueError("Unsupported source FPS.")
            fps=float(rate)
    if any(not isinstance(v,int) or v%2 or not 64<=v<=4096 for v in (w,h)) or w*h>4096*2160:
        raise ValueError("Use even output dimensions from 64 to 4096, up to 4096 × 2160 pixels.")
    estimate=192+w*h*80//1048576
    if estimate>allowance:
        raise MemoryError(f"Working set estimate {estimate} MiB exceeds {allowance} MiB.")
    return w,h,fps


def eligible(cfg,w,h,log):
    if not cfg.use_gpu:return False
    free=hardware.gpu().get("free_MiB")
    need=256+w*h*48//1048576
    if min(cfg.vram_mb,free if free is not None else cfg.vram_mb)<need:
        if log:log(f"VRAM headroom below {need} MiB. Using software.")
        return False
    return True


def accelerate(path,filters,w,h,gpu,log):
    cfg=active.get()
    if not gpu or not cfg or cfg.processing=="Hybrid":return []
    info=hardware.source(path)
    codec=info.get("codec_name")
    if codec not in ("h264","hevc","av1") or info.get("pix_fmt")!="yuv420p":return []
    if info.get("side_data_list") or info.get("sample_aspect_ratio") not in (None,"1:1","N/A"):return []
    sw,sh=info["width"],info["height"]
    if cfg.processing=="Automatic" and sw*sh<1920*1080:return []
    scale=f"scale={w}:{h}:force_original_aspect_ratio=increase"
    if cfg.processing=="NVIDIA" and scale in filters and (sw,sh)!=(w,h):
        factor=max(w/sw,h/sh)
        x,y=[2*round(v*factor/2) for v in (sw,sh)]
        if max(x,y)>8192:return []
        filters[filters.index(scale)]=f"scale_cuda={x}:{y}:format=yuv420p,hwdownload,format=yuv420p"
        if log:log(f"Trying NVDEC + scale_cuda {x}x{y} → CPU filters")
        return ["-hwaccel","cuda","-hwaccel_output_format","cuda"]
    if log:log("Trying NVDEC → system memory")
    return ["-hwaccel","cuda"]

