"""Local executable probes. An advertised capability is not a successful trial."""
from functools import lru_cache
from pathlib import Path
import ctypes
import json
import os
import shutil
import subprocess
import tempfile
from .capabilities import capabilities,require_tools

FLAGS=getattr(subprocess,"CREATE_NO_WINDOW",0)


def run(*args):
    try:
        p=subprocess.run(args,capture_output=True,text=True,errors="replace",timeout=45 if any('scale_cuda' in a for a in args) else 12,creationflags=FLAGS)
        return p.stdout.strip() if p.returncode==0 else None
    except (OSError,subprocess.TimeoutExpired):
        return None


def gpu():
    text=run("nvidia-smi","--query-gpu=name,driver_version,memory.total,memory.free,utilization.gpu",
             "--format=csv,noheader,nounits","-i","0")
    if not text:return {}
    fields=text.split(", ")
    if len(fields)!=5:return {}
    return dict(model=fields[0],driver=fields[1],**{k:int(v) if v.isdigit() else None
        for k,v in zip(("total_MiB","free_MiB","load_percent"),fields[2:])})


def physical_cores():
    if os.name!="nt":return None
    query=ctypes.windll.kernel32.GetLogicalProcessorInformationEx
    size=ctypes.c_uint32()
    query(0,None,ctypes.byref(size))
    if not size.value:return None
    buf=ctypes.create_string_buffer(size.value)
    if not query(0,buf,ctypes.byref(size)):return None
    offset=cores=0
    while offset+8<=size.value:
        length=int.from_bytes(buf[offset+4:offset+8],"little")
        if length<8:return None
        cores+=1
        offset+=length
    return cores


def ram():
    if os.name=="nt":
        # MEMORYSTATUSEX has two DWORDs followed by seven 64-bit counters.
        data=(ctypes.c_uint64*8)()
        data[0]=64
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(data)):
            return data[1]>>20,data[2]>>20
    try:
        return tuple(os.sysconf(key)*os.sysconf("SC_PAGE_SIZE")>>20 for key in ("SC_PHYS_PAGES","SC_AVPHYS_PAGES"))
    except (AttributeError,OSError,ValueError):
        return None,None


@lru_cache(maxsize=4)
def encoder(codec):
    return run("ffmpeg","-v","error","-f","lavfi","-i","testsrc2=size=320x240:rate=24",
               "-frames:v","4","-c:v",codec+"_nvenc","-pix_fmt","yuv420p","-f","null","-") is not None


@lru_cache(maxsize=3)
def decoder(codec):
    with tempfile.TemporaryDirectory() as folder:
        sample=str(Path(folder)/"probe.mp4")
        if run("ffmpeg","-v","error","-f","lavfi","-i","testsrc2=size=640x360:rate=24",
               "-frames:v","4","-c:v",codec+"_nvenc","-pix_fmt","yuv420p",sample) is None:
            return False,False
        def trial(chain):
            result=run("ffmpeg","-v","error","-hwaccel","cuda","-hwaccel_output_format","cuda",
                       "-i",sample,"-vf",chain,"-frames:v","3","-f","framemd5","-")
            return bool(result and sum(r.startswith("0,") for r in result.splitlines())==3)
        return (trial("hwdownload,format=nv12"),
                trial("scale_cuda=320:180:format=yuv420p,hwdownload,format=yuv420p"))


@lru_cache(maxsize=512)
def probe(path,size,mtime):
    text=run("ffprobe","-v","error","-protocol_whitelist","file","-select_streams","v:0",
             "-show_entries","stream=codec_name,width,height,pix_fmt,avg_frame_rate,sample_aspect_ratio:stream_side_data=rotation",
             "-of","json",path)
    return (json.loads(text)["streams"] or [{}])[0] if text else {}


def source(path):
    stat=os.stat(path)
    return probe(str(path),stat.st_size,stat.st_mtime_ns)


def inspect(cancel=None):
    require_tools()
    total,free=ram()
    report=dict(gpu=gpu(),logical_cpus=os.cpu_count(),physical_cores=physical_cores(),ram_MiB=total,available_MiB=free,
                temporary_free_MiB=shutil.disk_usage(tempfile.gettempdir()).free>>20,
                ffmpeg=run("ffmpeg","-version").splitlines()[0],
                advertised_cuda_filters=sorted(k for k in capabilities(shutil.which("ffmpeg")) if "cuda" in k))
    encoder.cache_clear()
    decoder.cache_clear()
    for codec in ("h264","hevc","av1"):
        if cancel and cancel.is_set():raise RuntimeError("Probe cancelled")
        text=run("ffmpeg","-hide_banner","-h","encoder="+codec+"_nvenc") or ""
        advertised=next((line.split(":",1)[1].strip() for line in text.splitlines() if "Supported pixel formats:" in line),"")
        ok=encoder(codec)
        decode,scale=decoder(codec) if ok else (None,None)
        report[codec]=dict(nvenc_yuv420p=ok,nvdec_nv12=decode,cuda_scale_to_yuv420p=scale,
                            advertised_encoder_formats=advertised)
    return report

