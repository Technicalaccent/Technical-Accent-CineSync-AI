"""Local output validation, codec choices and bounded normalized-shot cache."""
import hashlib,json,os,subprocess
from pathlib import Path
from dataclasses import asdict
import tempfile
import shutil

ENCODERS={"h264":("libx264","h264_nvenc"),"hevc":("libx265","hevc_nvenc"),"av1":("libsvtav1","av1_nvenc")}


def local(path):
    s=os.fspath(path)
    if not s or s.startswith(("\\\\","//")) or "://" in s or ":" in os.path.splitdrive(s)[1]:
        raise ValueError("Choose a local drive path.")
    p=Path(s).resolve()
    if os.name=="nt":
        import ctypes
        if str(p).startswith("\\\\") or ctypes.windll.kernel32.GetDriveTypeW(str(p.anchor))==4:
            raise ValueError("Network media paths are disabled.")
    return p


def encoder_options(cfg,gpu):
    encoder=ENCODERS[cfg.codec][int(gpu)]
    args=["-c:v",encoder,"-pix_fmt","yuv420p"]
    if gpu:
        args+=["-preset","p1" if cfg.is_preview else {"Fast":"p2","Quality":"p6","Master":"p7"}.get(cfg.effort,"p5"),"-rc","vbr","-cq",str(cfg.crf_or_cq)]
        if not cfg.bitrate:args+=["-b:v","0"]
    else:
        args+=["-preset",({"Fast":"11","Quality":"7","Master":"5"}.get(cfg.effort,"9") if cfg.codec=="av1" else
                          "ultrafast" if cfg.is_preview else {"Fast":"veryfast","Quality":"slow","Master":"slower"}.get(cfg.effort,"medium"))]
        if cfg.codec=="hevc":args+=["-x265-params",f"pools={cfg.threads or 4}:log-level=error"]
        if not cfg.bitrate:args+=["-crf",str(cfg.crf_or_cq)]
    if cfg.bitrate and encoder=="libsvtav1":
        args+=["-b:v",str(cfg.bitrate)+"k"]
    elif cfg.bitrate:
        args+=["-b:v",str(cfg.bitrate)+"k","-maxrate",str(cfg.bitrate)+"k","-bufsize",str(cfg.bitrate*2)+"k"]
    if cfg.codec=="hevc":args+=["-tag:v","hvc1"]
    return args


def verify(path,w,h,duration,fps,codec):
    info=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_entries",
        "stream=codec_type,codec_name,width,height,duration,avg_frame_rate,nb_frames","-of","json",str(path)],
        creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)))
    streams={s["codec_type"]:s for s in info["streams"]}
    video=streams.get("video",{})
    audio=streams.get("audio",{})
    if (video.get("width"),video.get("height"),video.get("codec_name"),audio.get("codec_name"))!=(w,h,codec,"aac"):
        raise RuntimeError("Verification failed. Missing stream, incorrect codec or dimensions.")
    if any(abs(float(s.get("duration",0))-duration)>max(.055,1.1/fps) for s in (audio,video)):
        raise RuntimeError(f"Verification failed. Expected {duration:.4f}s, video {video.get('duration')}s, audio {audio.get('duration')}s.")
    if abs(int(video.get("nb_frames",0))-duration*fps)>1.1:
        raise RuntimeError("Verification failed. Frame count mismatch.")
    num,den=map(int,video["avg_frame_rate"].split("/"))
    if not den or abs(num/den-fps)>.1:
        raise RuntimeError("Verification failed. Unexpected frame rate.")
    return info


def cache_file(folder,seg,*config):
    if not folder:return None
    root=local(folder)
    root.mkdir(parents=True,exist_ok=True)
    stat=os.stat(seg.source_path)
    payload=(3,stat.st_size,stat.st_mtime_ns,asdict(seg),config)
    digest=hashlib.sha256(json.dumps(payload,sort_keys=True,default=str).encode()).hexdigest()
    return root/("shot-"+digest+".mp4")


def store_shot(src,dest):
    if not dest:return
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False,suffix=".part") as tmp:
            with open(src,"rb") as f:shutil.copyfileobj(f,tmp)
        os.replace(tmp.name,dest)
    except OSError:
        return
    finally:
        if tmp:Path(tmp.name).unlink(missing_ok=True)


def prune(folder,protected,limit=2048*1024**2):
    import re
    root=local(folder)
    if not root.is_dir():return 0
    keep={local(p) for p in protected if p}
    total=removed=0
    for f in sorted(root.glob("shot-*.mp4"),key=lambda f:f.stat().st_mtime,reverse=True):
        if not re.fullmatch(r"shot-[a-f0-9]{64}\.mp4",f.name) or f.is_symlink() or f.resolve() in keep:continue
        total+=f.stat().st_size
        if total>limit:
            try:
                f.unlink()
                removed+=1
            except OSError:pass
    return removed
