"""Offline, explicitly registered ONNX graphs. Never import Python from a model folder."""
from pathlib import Path
import hashlib
import json
import threading
import cv2 as cv
import numpy as np
from .output import local
from .project import write_json
from .performance import cancelled

SLOTS={"Real-ESRGAN 2x":2,"Real-ESRGAN 4x":4,"Real-ESRGAN anime 4x":4,
       "RIFE midpoint":1,"GFPGAN face":1}
INFERENCE_LOCK=threading.Lock()


def digest(path,cancel=None):
    h=hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda:stream.read(1048576),b""):
            cancelled(cancel)
            h.update(chunk)
    return h.hexdigest()


def targets():
    if not hasattr(cv,"dnn"):return ()
    try:return tuple(cv.dnn.getAvailableTargets(cv.dnn.DNN_BACKEND_CUDA))
    except (cv.error,AttributeError):return ()


def tile_size(free,scale,manual=0):
    if manual:return manual
    if not free:return 96
    return (256 if free>=4500 else 160 if free>=2500 else 96 if free>=1200 else 48) if scale==4 else (
        384 if free>=4500 else 192 if free>=2000 else 96)


def oom(exc):
    return isinstance(exc,MemoryError) or any(key in str(exc).lower() for key in
        ("out of memory","failed to allocate","insufficient memory","cuda_error_out_of_memory","bad_alloc"))


class Registry:
    def __init__(self,root):
        self.file=Path(root)/"enhancement-models.json"

    def entries(self):
        if not self.file.is_file():return {}
        return json.loads(self.file.read_text(encoding="utf8"))

    def import_folder(self,folder,cancel=None):
        root=local(folder)
        manifest=root/"model.json"
        if manifest.is_symlink() or manifest.stat().st_size>16384:raise ValueError("Invalid model manifest.")
        meta=json.loads(manifest.read_text(encoding="utf-8-sig"))
        slot=meta["slot"]
        if slot not in SLOTS:raise ValueError("Unknown ONNX model slot.")
        path=local(root/"model.onnx")
        if path.parent!=root or not path.is_file() or not 0<path.stat().st_size<=1024**3:
            raise ValueError("Use a self-contained model.onnx in this folder, at most 1 GiB.")
        checksum=digest(path,cancel)
        if meta.get("sha256") and checksum!=meta["sha256"].lower():raise ValueError("Model checksum mismatch.")
        row=dict(path=str(path),version=str(meta.get("version","Unknown")),size=path.stat().st_size,
                 license=str(meta.get("license","Unspecified — check with provider")),sha256=checksum,
                 names=meta.get("inputs",["a","b"]))
        if slot=="RIFE midpoint" and (not isinstance(row["names"],list) or len(row["names"])!=2
                or not all(isinstance(s,str) and s for s in row["names"])):
            raise ValueError("Specify two RIFE input names.")
        # Validate the tensor contract at registration, before exposing a model in presets.
        net=Network(slot,row,False)
        size=512 if slot=="GFPGAN face" else 64
        sample=np.full((size,size,3),96,np.uint8)
        net(sample,sample if slot=="RIFE midpoint" else None)
        cancelled(cancel)
        rows=self.entries()
        rows[slot]=row
        write_json(self.file,rows)
        return slot

    def verified(self,slot,cancel):
        row=self.entries().get(slot)
        if slot not in SLOTS or not row:raise ValueError("Register a compatible local model for "+slot)
        path=local(row["path"])
        if type(row.get("size")) is not int or not 0<row["size"]<=1024**3 or not path.is_file():
            raise ValueError("Invalid or missing local model file.")
        if row.get("backend")=="torch":
            from .learned import RELEASES
            if slot not in RELEASES or row["sha256"]!=RELEASES[slot][2]:raise ValueError("Unknown weights")
        elif path.suffix.lower()!=".onnx":raise ValueError("Expected ONNX")
        if path.stat().st_size!=row["size"] or digest(path,cancel)!=row["sha256"]:
            raise ValueError("Model changed. Check its provenance before registering again.")
        return row

    def remove(self,slot):
        rows=self.entries()
        rows.pop(slot,None)
        write_json(self.file,rows)


class Network:
    def __new__(cls,slot,row,cuda,half=False):
        if row.get("backend")=="torch":
            from .learned import Learned
            return Learned(slot,row,cuda)
        return super().__new__(cls)

    def __init__(self,slot,row,cuda,half=False):
        if not hasattr(cv,"dnn") or not hasattr(cv.dnn,"readNetFromONNX"):
            raise RuntimeError("Install OpenCV with the DNN ONNX importer or use traditional filters.")
        self.slot,self.names=slot,row["names"]
        # Load from a buffer with no external tensor directory or custom library paths.
        graph=np.fromfile(local(row["path"]),dtype=np.uint8,count=row["size"]+1)
        if len(graph)!=row["size"] or hashlib.sha256(graph).hexdigest()!=row["sha256"]:
            raise ValueError("Model changed before inference. Register again after verification.")
        self.net=cv.dnn.readNetFromONNX(graph)
        if cuda:
            self.net.setPreferableBackend(cv.dnn.DNN_BACKEND_CUDA)
            self.net.setPreferableTarget(cv.dnn.DNN_TARGET_CUDA_FP16 if half else cv.dnn.DNN_TARGET_CUDA)
        # OpenCV defaults to CPU with no target override. Newer DNN engines may reject explicit target hints.

    def __call__(self,a,b=None):
        face=self.slot=="GFPGAN face"
        def blob(img):
            return cv.dnn.blobFromImage(img,1/(127.5 if face else 255),mean=(127.5,)*3 if face else (0,0,0),swapRB=True)
        if b is None:self.net.setInput(blob(a))
        else:
            self.net.setInput(blob(a),self.names[0])
            self.net.setInput(blob(b),self.names[1])
        data=self.net.forward()
        scale=SLOTS[self.slot]
        if data.shape!=(1,3,a.shape[0]*scale,a.shape[1]*scale) or not np.isfinite(data).all():
            raise ValueError(f"Incompatible {self.slot} output {data.shape}.")
        rgb=data[0].transpose(1,2,0)
        return np.ascontiguousarray(np.clip((rgb+1)*127.5 if face else rgb*255,0,255).round().astype(np.uint8)[:,:,::-1])


def tiles(frame,net,scale,size,cancel):
    h,w=frame.shape[:2]
    out=np.empty((h*scale,w*scale,3),np.uint8)
    for y in range(0,h,size):
        for x in range(0,w,size):
            cancelled(cancel)
            l,t=max(0,x-12),max(0,y-12)
            right,bottom=min(w,x+size),min(h,y+size)
            part=frame[t:bottom+12,l:right+12]
            part=cv.copyMakeBorder(part,0,-len(part)%4,0,-part.shape[1]%4,cv.BORDER_REFLECT_101)
            result=net(part)
            out[y*scale:bottom*scale,x*scale:right*scale]=result[(y-t)*scale:(bottom-t)*scale,
                                                                   (x-l)*scale:(right-l)*scale]
    return out


def retry_tiles(frame,net,scale,size,cancel,log):
    while True:
        try:return tiles(frame,net,scale,size,cancel),size
        except (MemoryError,cv.error,RuntimeError) as exc:
            if not oom(exc) or size<=32:raise
        size=max(32,size//2)
        log(f"Allocation failed. Retrying with {size}px tiles.")


def cut(a,b):
    x,y=(cv.resize(v,(64,36),interpolation=cv.INTER_AREA) for v in (a,b))
    return cv.absdiff(x,y).mean()>28


def interpolate(a,b,u,net,depth,cancel):
    if u<1e-6 or cut(a,b):return a
    h,w=a.shape[:2]
    def pad(image):
        return cv.copyMakeBorder(image,0,-h%32,0,-w%32,cv.BORDER_REFLECT_101)
    left,right=pad(a),pad(b)
    for _ in range(depth):
        cancelled(cancel)
        mid=net(left,right)
        if abs(u-.5)<1e-6:return mid[:h,:w]
        if u<.5:right,u=mid,u*2
        else:left,u=mid,2*u-1
    return cv.addWeighted(left[:h,:w],1-u,right[:h,:w],u,0)


def faces(frame,net,strength,cancel,history=None):
    from .tracking import detector
    h,w=frame.shape[:2]
    proxy=cv.resize(frame,(480,max(1,round(h*480/w))))
    boxes=detector().boxes(cv.cvtColor(proxy,cv.COLOR_BGR2GRAY))
    if history is not None:
        # Only stabilize unambiguous single-box jitter. Never reuse restored pixels.
        previous=history.get("box")
        if len(boxes)==1 and previous is not None and not cut(history["proxy"],proxy):
            current=np.array(boxes[0],float)
            if np.max(abs(current-previous))<12:
                boxes=[tuple(np.rint(.55*current+.45*previous).astype(int))]
        history["box"]=np.array(boxes[0],float) if len(boxes)==1 else None
        history["proxy"]=proxy
        history["detections"]=history.get("detections",0)+len(boxes)
    result=frame.copy()
    for x,y,b,d in boxes:
        cancelled(cancel)
        side=min(w,h,int(max(b,d)*1.48*w/480))
        if side<24:continue
        left=max(0,min(w-side,int((x+b/2)*w/480)-side//2))
        top=max(0,min(h-side,int((y+d/2)*w/480)-side//2))
        crop=frame[top:top+side,left:left+side]
        restored=net(cv.resize(crop,(512,512)))
        soft=cv.getGaussianKernel(side,side*.29,cv.CV_32F)
        mask=soft@soft.T
        mask=np.clip((mask/mask.max()-.25)/.75,0,1)[:,:,None]*strength
        result[top:top+side,left:left+side]=crop*(1-mask)+cv.resize(restored,(side,side))*mask
    return result
