"""Offline Windows face boxes and conservative foreground framing on small proxies."""
import base64
from functools import lru_cache
import os
from pathlib import Path
import subprocess
import tempfile
import atexit
import threading

import cv2 as cv
import numpy as np


class Detector:
    def __init__(self):
        self.process = None
        self.folder = tempfile.TemporaryDirectory(prefix="studio-face-")
        self.lock = threading.Lock()
        self.status = "Unavailable - using subject contrast"
        atexit.register(self.close)
        if os.name != "nt":
            return
        windows = Path(os.environ["SystemRoot"])
        fw = windows/"Microsoft.NET/Framework64/v4.0.30319"
        meta = windows/"System32/WinMetadata"
        exe = Path(self.folder.name)/"FaceProxy.exe"
        try:
            runtime = next((windows/"Microsoft.NET/assembly/GAC_MSIL/System.Runtime").glob("*/System.Runtime.dll"))
            refs = [runtime]+[meta/("Windows."+n+".winmd") for n in ("Media","Storage","Foundation","Graphics")]
            subprocess.run([str(fw/"csc.exe"),"/nologo","/out:"+str(exe),
                *["/r:"+str(r) for r in refs],str(Path(__file__).with_name("FaceProxy.cs"))],
                capture_output=True,check=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
            self.process = subprocess.Popen([str(exe)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
            self.status = "Windows FaceAnalysis"
        except (StopIteration,OSError,subprocess.SubprocessError):
            pass

    def close(self):
        if self.process:
            self.process.kill()
            self.process.wait()
            self.process = None
        self.folder.cleanup()

    def boxes(self,gray):
        with self.lock:
            if self.process is None:
                return []
            try:
                h,w = gray.shape
                self.process.stdin.write(f"{w} {h} ".encode()+base64.b64encode(gray.tobytes())+b"\n")
                self.process.stdin.flush()
                line = self.process.stdout.readline().decode()
                if not line.startswith("OK "):
                    raise OSError("Face detector unavailable")
                return [tuple(map(int,box.split(","))) for box in line[3:].strip().split(";") if box]
            except (ValueError,OSError):
                self.close()
                self.status = "Unavailable - using subject contrast"
                return []


@lru_cache(maxsize=1)
def detector():
    return Detector()


def subjects(proxy,gray,boxes=None):
    """Return normalized bounds enclosing visible faces or a distinct foreground."""
    h,w = gray.shape
    if boxes is None: boxes = detector().boxes(gray)
    if boxes:
        l = min(x for x,y,a,b in boxes)
        t = min(y for x,y,a,b in boxes)
        r = max(x+a for x,y,a,b in boxes)
        bottom = max(y+b for x,y,a,b in boxes)
        return (l/w,t/h,r/w,bottom/h,len(boxes))
    # Require a stable border colour and a substantial, isolated object.
    edge = np.vstack([proxy[0],proxy[-1],proxy[:,0],proxy[:,-1]]).astype(np.float32)
    bg = np.median(edge,axis=0)
    if np.median(np.linalg.norm(edge-bg,axis=1))>42:
        return None
    d = np.linalg.norm(proxy.astype(np.float32)-bg,axis=2)
    regions,_ = cv.findContours((d>63).astype(np.uint8),cv.RETR_EXTERNAL,cv.CHAIN_APPROX_SIMPLE)
    regions = [r for r in regions if .025*w*h<cv.contourArea(r)<.55*w*h]
    if not 1<=len(regions)<=2:
        return None
    l,t,a,b = cv.boundingRect(np.vstack(regions))
    if l<2 or t<2 or l+a>w-2 or t+b>h-2:
        return None
    return (l/w,t/h,(l+a)/w,(t+b)/h,0)


def smooth_tracks(samples):
    valid = [(t,b) for t,b in samples if b is not None]
    if len(valid)<max(2,len(samples)*.32):
        return []
    if sum(b[-1]>0 for _,b in valid)>=2:
        valid = [(t,b) for t,b in valid if b[-1]]
    track = []
    for i,(t,(l,u,r,b,n)) in enumerate(valid):
        near = [a for _,a in valid[max(0,i-1):i+2]]
        cx,cy = np.mean([((a[0]+a[2])/2,(a[1]+a[3])/2) for a in near],axis=0)
        track.append((round(t,4),float(cx),float(cy),2*max(cx-l,r-cx),2*max(cy-u,b-cy),n))
    return track


def framing(seg,w,h,seek,speed):
    track = seg.track
    if not track:
        return [f"scale={w}:{h}:force_original_aspect_ratio=increase",f"crop={w}:{h}"]
    fw = min(1.,(w/h)/seg.source_ratio)
    fh = min(1.,seg.source_ratio/(w/h))
    if any(a[3]*1.08>fw or a[4]*1.08>fh for a in track):
        # A wider couple cannot fit the crop. Keep the whole shot on a blurred fill.
        return [f"split=2[back][front];[back]scale={w}:{h}:force_original_aspect_ratio=increase,"
                f"crop={w}:{h},gblur=sigma=28[fill];[front]scale={w}:{h}:force_original_aspect_ratio=decrease[fit];"
                "[fill][fit]overlay=(W-w)/2:(H-h)/2:shortest=1"]
    def axis(index,dim,size):
        expr = f"{track[0][index]:.5f}"
        for a,b in zip(track,track[1:]):
            t0 = (a[0]-seek)/speed
            dt = max(.001,(b[0]-a[0])/speed)
            expr += f"+({b[index]-a[index]:.6f})*clip((t-({t0:.4f}))/{dt:.4f},0,1)"
        return f"clip(({expr})*{dim}-{size}/2,0,{dim}-{size})"
    return [f"scale={w}:{h}:force_original_aspect_ratio=increase",
            f"crop={w}:{h}:x='{axis(1,'iw',w)}':y='{axis(2,'ih',h)}'"]
