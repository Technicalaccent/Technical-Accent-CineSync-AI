"""Versioned, path-only local projects. No object deserialization or media copying."""
from dataclasses import asdict
import json
import os
import shutil
import math
from contextlib import ExitStack
import tempfile
from pathlib import Path

from .models import AudioAnalysis,VideoInfo,SceneClip,EditPlan,EditSegment,TRANSITION_LABELS
from .output import local
from .presets import PRESETS
from .camera import MOVES
from .visual import LABELS

VERSION=2
MAX_PROJECT_BYTES=64*1024**2


def write_json(path,data,backup=False):
    target=local(path)
    target.parent.mkdir(parents=True,exist_ok=True)
    payload=json.dumps(data,ensure_ascii=False,allow_nan=False,default=lambda x:x.item())
    if isinstance(data,dict) and data.get("format")=="AMVS" and len(payload.encode("utf8"))>MAX_PROJECT_BYTES:
        raise ValueError("Project exceeds the 64 MiB safety limit. Existing file unchanged.")
    with ExitStack() as cleanup:
        with tempfile.NamedTemporaryFile(dir=target.parent,delete=False,mode="w",encoding="utf8") as f:
            cleanup.callback(Path(f.name).unlink, missing_ok=True)
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        if backup and target.is_file():
            back=target.with_name(target.name+".bak")
            if back.is_symlink():raise ValueError("Backup path cannot be a symbolic link.")
            with tempfile.NamedTemporaryFile(dir=target.parent,delete=False) as tmp:
                cleanup.callback(Path(tmp.name).unlink, missing_ok=True)
                with target.open("rb") as old:shutil.copyfileobj(old,tmp)
            os.replace(tmp.name,back)
        os.replace(f.name,target)


def finite_number(token):
    value=float(token)
    if not math.isfinite(value):
        raise ValueError("Project numbers must be finite.")
    return value


def document(videos,audio,scenes,plan,controls):
    return dict(format="AMVS",version=VERSION,videos=[asdict(v) for v in videos],
                analysis=asdict(audio) if audio else None,
                scenes={p:[asdict(c) for c in group] for p,group in scenes.items()},
                plan=asdict(plan) if plan else None,settings=controls)


def load(path,relink=None):
    with local(path).open("rb") as stream:
        limit=MAX_PROJECT_BYTES
        payload=stream.read(limit+1)
    if len(payload)>limit:
        raise ValueError("Project exceeds the 64 MiB safety limit.")
    try:
        raw=json.loads(payload.decode("utf-8-sig"),parse_float=finite_number,parse_constant=finite_number)
    except RecursionError as exc:
        raise ValueError("Project is too deeply nested.") from exc
    if not isinstance(raw,dict):
        raise ValueError("Expected a project object.")
    if raw.get("format")!="AMVS" or raw.get("version")!=VERSION:
        raise ValueError("Unsupported project format. Open a Technical Accent - CineSync AI v2 project (.amvs.json).")
    mapping={}
    def media(s):
        if s in mapping:return mapping[s]
        p=local(s)
        if not p.is_file() and relink:
            replacement=relink(s)
            if not replacement:raise ValueError("Relinking cancelled. Project unchanged.")
            p=local(replacement)
        if not p.is_file():raise FileNotFoundError(str(p))
        mapping[s]=str(p)
        return str(p)
    videos=[]
    for row in raw["videos"]:
        row["path"]=media(row["path"])
        videos.append(VideoInfo(**row))
    audio=AudioAnalysis(**raw["analysis"]) if raw["analysis"] else None
    if audio:audio.path=media(audio.path)
    scenes={}
    for source,items in raw["scenes"].items():
        dest=mapping[source]
        scenes[dest]=[]
        for row in items:
            row["source_path"]=dest
            thumb=row.get("thumbnail_path")
            if thumb and not local(thumb).is_file():row["thumbnail_path"]=None
            scenes[dest].append(SceneClip(**row))
    for item in raw["settings"].get("audio_bin", []):
        item["path"] = media(item["path"])
    data=raw["plan"]
    plan=None
    if data:
        if not audio or data["preset_name"] not in PRESETS:raise ValueError("Missing audio or preset.")
        data["music_path"]=audio.path
        segments=[]
        last=0.
        for i,s in enumerate(data.pop("segments")):
            if not s.get("gap"):s["source_path"]=mapping[s["source_path"]]
            seg=EditSegment(**s)
            from .cinema import validate as validate_stack
            from .velocity import validate as validate_velocity
            nodes = seg.edits.get("stack",[])
            validate_stack(nodes)
            for effect in nodes:
                if effect["id"]=="grade/Cube LUT":
                    effect["lut"]=media(effect["lut"])
            validate_velocity(seg.edits.get("velocity",{}))
            if seg.index!=i or abs(seg.timeline_start-last)>.001 or seg.timeline_duration<.04:
                raise ValueError("Invalid timeline boundaries.")
            if seg.transition_to_next not in TRANSITION_LABELS:raise ValueError("Unknown transition.")
            if seg.edits.get("camera") and seg.edits["camera"] not in MOVES:raise ValueError("Unknown movement.")
            if not set(seg.edits.get("vfx",[])).issubset(LABELS):raise ValueError("Unknown visual layer.")
            last=seg.timeline_end
            segments.append(seg)
        plan=EditPlan(segments=segments,**data)
        from .tracks import validate
        for clip in plan.layers:
            if clip["lane"] != "FX":
                clip["path"] = media(clip["path"])
        validate(plan)
        if abs(plan.music_duration-last)>.001:raise ValueError("Invalid project duration.")
    return videos,audio,scenes,plan,raw["settings"]
