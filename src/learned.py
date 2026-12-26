"""Optional inference with pinned tensor-only releases. Never import a model folder."""
from pathlib import Path
import sys
import hashlib
import io
import numpy as np

ROOT = Path(__file__).resolve().parents[1] / ".cache"
RELEASES = {
    "Real-ESRGAN 4x": ("general.pth", "general-x4v3", "8dc7edb9ac80ccdc30c3a5dca6616509367f05fbc184ad95b731f05bece96292"),
    "Real-ESRGAN anime 4x": ("anime.pth", "animevideov3", "b8a8376811077954d82ca3fcf476f1ac3da3e8a68a4f4d71363008000a18b75d"),
    "RIFE midpoint": ("rife.bin", "RIFE 4.6", "f334ed2260149ce0188a6dcf049844e8b0cdd912e01cbcfb63553157d2508958"),
    "GFPGAN face": ("face.pth", "GFPGAN 1.4", "e2cd4703ab14f4d01fd1383a8a8b266f9a5833dacee8e6a79d3bf21a1b6be5ad"),
}


def runtime(face=False):
    folders = ["torch81", "support81"]
    if face:
        folders.extend(("aux71", "face71"))
    for name in folders:
        folder = str(ROOT / name)
        if folder not in sys.path and Path(folder).is_dir():
            sys.path.append(folder)
    import torch
    if torch.__version__.split("+")[0] != "2.14.1":
        raise RuntimeError("Unreviewed PyTorch release. See MODEL_INSTALLATION.md for the tested version.")
    return torch


def flow_blocks(torch, data, device):
    """Read only the four v4.6 NCNN FP16 residual blocks, never archive code."""
    blocks = []
    with io.BytesIO(data) as f:
        for i, width in enumerate((192,128,96,64)):
            layers = []
            shapes = [(width//2, 12 if i else 7, 3), (width,width//2,3)]
            for out, inc, k in shapes + [(width,width,3)]*8 + [(24,width,4)]:
                if f.read(4) != b"Gk0\x01":
                    raise ValueError("Unexpected RIFE weight format")
                w = np.frombuffer(f.read(2*out*inc*k*k), "<f2").copy().reshape(out,inc,k,k)
                b = np.frombuffer(f.read(4*out), "<f4").copy()
                if k == 4:
                    w = w.transpose(1,0,2,3).copy()
                layers.append((torch.from_numpy(w).float().to(device),torch.from_numpy(b).to(device)))
            blocks.append(layers)
        if f.read(1):
            raise ValueError("Trailing weights")
    return blocks


def midpoint(torch, blocks, a, b):
    F = torch.nn.functional
    h,w = a.shape[-2:]
    y,x = torch.meshgrid(torch.arange(h,device=a.device),torch.arange(w,device=a.device),indexing="ij")
    grid = torch.stack((x,y),dim=0).float()[None]
    norm = a.new_tensor([w-1,h-1]).view(1,2,1,1)
    def warp(img, delta):
        coords = ((grid+delta)*2/norm-1).permute(0,2,3,1)
        return F.grid_sample(img,coords,padding_mode="border",align_corners=True)
    def resize(t,s):
        return F.interpolate(t,scale_factor=s,mode="bilinear",align_corners=False)
    left,right = a,b
    time = torch.full_like(a[:,:1],.5)
    for i,(layers,s) in enumerate(zip(blocks,(8,4,2,1))):
        parts = [left,right,time]
        if i:
            parts.extend([mask,flow/s])
        t = resize(torch.cat(parts,1),1/s)
        for j,(weight,bias) in enumerate(layers[:-1]):
            v = F.conv2d(t,weight,bias,stride=2 if j<2 else 1,padding=1)
            t = F.leaky_relu(v if j<2 else t+v,.2)
        out = resize(F.pixel_shuffle(F.conv_transpose2d(t,*layers[-1],stride=2,padding=1),2),s)
        delta,m = out[:,:4]*s,out[:,4:5]
        flow,mask = (flow+delta,mask+m) if i else (delta,m)
        left,right = warp(a,flow[:,:2]),warp(b,flow[:,2:])
    return torch.lerp(right,left,mask.sigmoid())


class Learned:
    def __init__(self,slot,row,cuda):
        from .output import local
        # Parse the exact bytes that passed the built-in digest check.
        with local(row["path"]).open("rb") as stream:
            data = stream.read(min(row["size"], 512*1024**2)+1)
        if len(data)!=row["size"] or hashlib.sha256(data).hexdigest()!=RELEASES[slot][2]:
            raise ValueError("Unrecognized trained weights")
        try:
            torch = runtime(face=slot=="GFPGAN face")
            self.torch = torch
            self.slot = slot
            self.calls = 0
            self.device = "cuda" if cuda else "cpu"
            if cuda:
                if not torch.cuda.is_available():
                    raise RuntimeError("PyTorch CUDA unavailable")
                torch.cuda.reset_peak_memory_stats()
            if slot=="RIFE midpoint":
                self.model = flow_blocks(torch,data,self.device)
                return
            state = torch.load(io.BytesIO(data),map_location="cpu",weights_only=True)
            del data
            if slot=="GFPGAN face":
                from gfpgan.archs.gfpganv1_clean_arch import GFPGANv1Clean
                net = GFPGANv1Clean(out_size=512,num_style_feat=512,channel_multiplier=2,
                    num_mlp=8,input_is_latent=True,different_w=True,narrow=1,sft_half=True)
            else:
                nn = torch.nn
                layers = []
                last = 33 if slot=="Real-ESRGAN 4x" else 17
                for i in range(last+1):
                    layers.append(nn.Conv2d(64 if i else 3,48 if i==last else 64,3,padding=1))
                    if i<last:
                        layers.append(nn.PReLU(64))
                net = nn.Module()
                net.body = nn.Sequential(*layers)
            net.load_state_dict(state.get("params_ema",state.get("params")),strict=True)
            self.model = net.eval().to(self.device)
        except ImportError as e:
            raise RuntimeError(f"Missing AI dependency: {e}. See MODEL_INSTALLATION.md") from e

    def __call__(self,a,b=None):
        t = self.torch
        def tensor(img):
            return t.from_numpy(img[:,:,::-1].copy()).permute(2,0,1)[None].to(self.device).float()/255
        with t.inference_mode():
            x = tensor(a)
            if b is not None:
                out = midpoint(t,self.model,x,tensor(b))
            elif self.slot=="GFPGAN face":
                out = (self.model(x*2-1,return_rgb=False,randomize_noise=False)[0]+1)/2
            else:
                F = t.nn.functional
                out = F.pixel_shuffle(self.model.body(x),4)+F.interpolate(x,scale_factor=4,mode="nearest")
            if out.device.type!=self.device or not t.isfinite(out).all():
                raise RuntimeError("Invalid neural output")
            self.calls += 1
            return out[0].permute(1,2,0).mul(255).round().clamp(0,255).byte().cpu().numpy()[:,:,::-1].copy()

    def report(self):
        cuda = self.torch.cuda
        detail = f"{cuda.get_device_name()} peak {cuda.max_memory_allocated()/1048576:.1f} MiB" if self.device=="cuda" else ""
        return f"{self.slot} PyTorch {self.device} forwards={self.calls} {detail}"
