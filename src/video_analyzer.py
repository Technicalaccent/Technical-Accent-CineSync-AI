"""Offline video metadata, scene detection, quality scoring, and thumbnail extraction."""

from __future__ import annotations

import gc
from .tracking import subjects, smooth_tracks
import hashlib
import json
import os
import subprocess
import threading
from typing import Callable, List, Optional

import cv2
import numpy as np
from scenedetect import SceneManager, open_video
from scenedetect.detectors import ContentDetector

from .models import SceneClip, VideoInfo

ProgressCallback = Callable[[str, float], None]


def _get_creation_flags() -> int:
    if os.name == "nt":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return 0


def _parse_fps(rate_str: str) -> float:
    if not rate_str or rate_str == "0/0":
        return 30.0
    if "/" in rate_str:
        num_s, den_s = rate_str.split("/", 1)
        try:
            den = float(den_s)
            if den > 0:
                val = float(num_s) / den
                return val if val > 0 else 30.0
        except ValueError:
            return 30.0
    try:
        val = float(rate_str)
        return val if val > 0 else 30.0
    except ValueError:
        return 30.0


def probe_video_file(path: str) -> VideoInfo:
    """Inspect a local video file using ffprobe without modifying it."""
    if not os.path.isfile(path):
        raise FileNotFoundError(f"Video file not found: {path}")

    cmd = [
        "ffprobe","-protocol_whitelist","file",
        "-v",
        "error",
        "-show_entries",
        "stream=codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,duration:format=duration,size",
        "-of",
        "json",
        path,
    ]
    res = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        creationflags=_get_creation_flags(),
    )
    if res.returncode != 0:
        raise RuntimeError(f"ffprobe failed on video '{path}': {res.stderr.strip()}")

    data = json.loads(res.stdout or "{}")
    streams = data.get("streams") or []
    fmt = data.get("format") or {}

    video_stream = None
    has_audio = False
    for st in streams:
        if st.get("codec_type") == "video" and video_stream is None:
            video_stream = st
        elif st.get("codec_type") == "audio":
            has_audio = True

    if video_stream is None:
        raise ValueError(f"No video stream found in file: {path}")

    width = int(video_stream.get("width") or 0)
    height = int(video_stream.get("height") or 0)
    fps = _parse_fps(video_stream.get("avg_frame_rate") or video_stream.get("r_frame_rate") or "30/1")
    dur_str = fmt.get("duration") or video_stream.get("duration") or "0"
    duration = float(dur_str)
    codec = str(video_stream.get("codec_name") or "unknown")
    size_bytes = int(fmt.get("size") or os.path.getsize(path))

    return VideoInfo(
        path=path,
        duration=duration,
        width=width,
        height=height,
        fps=round(fps, 3),
        codec=codec,
        has_audio=has_audio,
        file_size_bytes=size_bytes,
    )


def _compute_colorfulness(bgr: np.ndarray) -> float:
    """Hasler-Süsstrunk colorfulness metric normalized roughly to 0..1."""
    b, g, r = cv2.split(bgr.astype(np.float32))
    rg = np.abs(r - g)
    yb = np.abs(0.5 * (r + g) - b)
    std_root = np.sqrt(np.std(rg) ** 2 + np.std(yb) ** 2)
    mean_root = np.sqrt(np.mean(rg) ** 2 + np.mean(yb) ** 2)
    score = std_root + 0.3 * mean_root
    return float(np.clip(score / 100.0, 0.0, 1.0))


def _score_scene_and_thumbnail(
    cap: cv2.VideoCapture,
    start_time: float,
    end_time: float,
    thumb_path: Optional[str],
    sample_count: int = 5,
    details=None, smart=False, cancel=None,
) -> tuple[float, float, float, float, float, Optional[str]]:
    """Sample frames inside [start_time, end_time] to score quality & save a thumbnail."""
    duration = max(0.05, end_time - start_time)
    samples, shifts = [], []
    sample_count=max(sample_count,min(32,int(duration*3)))
    sample_times = np.linspace(
        start_time + duration * 0.12,
        start_time + duration * 0.88,
        num=sample_count,
    )

    sharpness_vals: List[float] = []
    brightness_vals: List[float] = []
    color_vals: List[float] = []
    motion_vals: List[float] = []
    prev_gray: Optional[np.ndarray] = None
    mid_frame: Optional[np.ndarray] = None

    observations = []
    for idx, t_sec in enumerate(sample_times):
        if cancel and cancel.is_set():
            raise RuntimeError("Analysis cancelled.")
        cap.set(cv2.CAP_PROP_POS_MSEC, float(t_sec * 1000.0))
        ok, frame = cap.read()
        if not ok or frame is None:
            continue

        # Resize down for fast consistent scoring
        h, w = frame.shape[:2]
        scale = 320.0 / max(w, 1)
        small = cv2.resize(frame, (320, max(180, int(h * scale))))
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)

        if details is not None:
            if smart:
                from .smart import observe
                item = observe(small,gray,prev_gray,float(t_sec))
                observations.append(item)
                samples.append((float(t_sec),item["bounds"]))
            else:
                samples.append((float(t_sec),subjects(small,gray)))
            if prev_gray is not None:
                shift,confidence = cv2.phaseCorrelate(np.float32(prev_gray),np.float32(gray))
                if confidence>.18:
                    shifts.append(min(1.,float(np.hypot(*shift))/38))
        lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        sharpness_vals.append(float(np.clip(lap_var / 500.0, 0.0, 1.0)))

        mean_lum = float(gray.mean()) / 255.0
        # Reward well-exposed frames centered around 0.45..0.55
        brightness_vals.append(mean_lum)

        color_vals.append(_compute_colorfulness(small))

        if prev_gray is not None:
            diff = cv2.absdiff(gray, prev_gray)
            motion_vals.append(float(np.clip(diff.mean() / 40.0, 0.0, 1.0)))
        prev_gray = gray

        if idx == sample_count // 2 or mid_frame is None:
            mid_frame = small

    if details is not None:
        details["track"]=smooth_tracks(samples)
        details["camera_motion"]=float(np.mean(shifts)) if shifts else 0.
        if mid_frame is not None:
            details["signature"]=tuple(map(int,cv2.resize(mid_frame,(6,4),interpolation=cv2.INTER_AREA).ravel()))
    if smart:
        if not observations:raise ValueError("No decodable samples in scene.")
        details["analysis"]={"samples":observations,"middle":observations[len(observations)//2]["time"]}
    saved_thumb: Optional[str] = None
    if thumb_path and mid_frame is not None:
        os.makedirs(os.path.dirname(thumb_path), exist_ok=True)
        # Fit nicely into 240x135 letterbox/crop thumbnail
        th_h, th_w = 135, 240
        fh, fw = mid_frame.shape[:2]
        target_ratio = th_w / th_h
        frame_ratio = fw / max(fh, 1)
        if frame_ratio > target_ratio:
            new_w = int(fh * target_ratio)
            x0 = (fw - new_w) // 2
            crop = mid_frame[:, x0 : x0 + new_w]
        else:
            new_h = int(fw / target_ratio)
            y0 = (fh - new_h) // 2
            crop = mid_frame[y0 : y0 + new_h, :]
        thumb = mid_frame if smart else cv2.resize(crop, (th_w, th_h), interpolation=cv2.INTER_AREA)
        if cv2.imwrite(thumb_path, thumb, [int(cv2.IMWRITE_JPEG_QUALITY), 85]):
            saved_thumb = thumb_path

    sharpness = float(np.mean(sharpness_vals)) if sharpness_vals else 0.5
    brightness = float(np.mean(brightness_vals)) if brightness_vals else 0.5
    colorfulness = float(np.mean(color_vals)) if color_vals else 0.5
    motion = float(np.mean(motion_vals)) if motion_vals else 0.25

    exposure_score = float(np.clip(1.0 - abs(brightness - 0.48) * 1.8, 0.0, 1.0))
    quality = (
        0.40 * sharpness
        + 0.25 * exposure_score
        + 0.20 * colorfulness
        + 0.15 * float(np.clip(motion * 1.2, 0.0, 1.0))
    )
    return (
        round(sharpness, 4),
        round(brightness, 4),
        round(motion, 4),
        round(colorfulness, 4),
        round(float(np.clip(quality, 0.0, 1.0)), 4),
        saved_thumb,
    )


def _release_scenedetect_video(video_obj) -> None:
    """Explicitly release PySceneDetect video handles on Windows to avoid file locks."""
    if video_obj is None:
        return
    for attr in ("release", "close"):
        fn = getattr(video_obj, attr, None)
        if callable(fn):
            try:
                fn()
            except Exception:
                pass
    for cap_attr in ("_cap", "cap"):
        cap = getattr(video_obj, cap_attr, None)
        if cap is not None:
            try:
                cap.release()
            except Exception:
                pass


def detect_scenes_for_video(
    video_info: VideoInfo,
    thumbnail_dir: Optional[str] = None,
    threshold: float = 27.0,
    min_scene_len_sec: float = 0.6,
    cancel_event: Optional[threading.Event] = None,
    smart=False, report=None,
) -> List[SceneClip]:
    """Detect scenes in a single video file and score each scene."""
    if cancel_event and cancel_event.is_set():
        raise RuntimeError("Operation cancelled by user.")

    path = video_info.path
    video = None
    raw_ranges: List[tuple[float, float]] = []
    try:
        video = open_video(path)
        scene_manager = SceneManager()
        min_frames = max(6, int(round(min_scene_len_sec * max(video_info.fps, 1.0))))
        class ResponsiveCuts(ContentDetector):
            count=0
            def process_frame(self, *args, **kwargs):
                self.count+=1
                if cancel_event and cancel_event.is_set():
                    scene_manager.stop()
                    return []
                if report and self.count % 48==0:
                    report(.65*min(1,self.count/max(1,video_info.duration*video_info.fps)))
                return super().process_frame(*args, **kwargs)

        scene_manager.add_detector(ResponsiveCuts(threshold=threshold, min_scene_len=min_frames))
        if smart:
            from scenedetect.detectors import ThresholdDetector
            scene_manager.add_detector(ThresholdDetector(threshold=12,min_scene_len=min_frames))
        scene_manager.detect_scenes(video, show_progress=False)
        if cancel_event and cancel_event.is_set():raise RuntimeError("Analysis cancelled.")
        scene_list = scene_manager.get_scene_list()
        if smart:
            edges=[0.]
            for _,end in scene_list:
                t=float(end.get_seconds())
                if t-edges[-1]>=min_scene_len_sec and video_info.duration-t>=min_scene_len_sec:
                    edges.append(t)
            raw_ranges=list(zip(edges,edges[1:]+[video_info.duration]))
            scene_list=[]
        for start_tc, end_tc in scene_list:
            s = float(start_tc.get_seconds())
            e = float(end_tc.get_seconds())
            if e - s >= min_scene_len_sec:
                raw_ranges.append((s, e))
    finally:
        _release_scenedetect_video(video)
        video = None
        gc.collect()

    # If no hard cuts were found, treat the whole video as one scene
    if not raw_ranges:
        if video_info.duration >= 0.4:
            raw_ranges.append((0.0, video_info.duration))

    # For very long single scenes (>14s) with no cuts, optionally subdivide so the planner
    # has varied starting points to choose from without repeating the exact same segment.
    expanded_ranges: List[tuple[float, float]] = []
    for s, e in raw_ranges:
        dur = e - s
        if dur > 14.0 and not smart:
            chunk_len = 8.0
            cur = s
            while cur < e:
                nxt = min(e, cur + chunk_len)
                if e - nxt < 3.0:
                    nxt = e
                expanded_ranges.append((cur, nxt))
                cur = nxt
        else:
            expanded_ranges.append((s, e))

    path_hash = hashlib.md5(path.encode("utf-8", errors="ignore")).hexdigest()[:8]
    clips: List[SceneClip] = []
    cap = cv2.VideoCapture(path)
    try:
        for idx, (s, e) in enumerate(expanded_ranges):
            if cancel_event and cancel_event.is_set():
                raise RuntimeError("Operation cancelled by user.")
            thumb_path = (
                os.path.join(thumbnail_dir, f"{path_hash}_s{idx:03d}.jpg")
                if thumbnail_dir
                else None
            )
            if report:report(.65+.35*idx/max(1,len(expanded_ranges)))
            details = {}
            sharpness, brightness, motion, colorfulness, quality, saved_thumb = (
                _score_scene_and_thumbnail(cap, s, e, thumb_path, details=details, smart=smart,cancel=cancel_event)
            )
            clips.append(
                SceneClip(
                    clip_id=f"{path_hash}_s{idx:03d}",
                    source_path=path,
                    scene_index=idx,
                    start_time=round(s, 3),
                    end_time=round(e, 3),
                    source_fps=video_info.fps,
                    source_width=video_info.width,
                    source_height=video_info.height,
                    sharpness=sharpness,
                    brightness=brightness,
                    motion_score=motion,
                    colorfulness=colorfulness,
                    quality_score=quality,
                    thumbnail_path=saved_thumb, **details,
                )
            )
    finally:
        cap.release()

    return clips


def analyze_videos(
    video_infos: List[VideoInfo],
    thumbnail_dir: Optional[str] = None,
    threshold: float = 27.0,
    progress_cb: Optional[ProgressCallback] = None,
    cancel_event: Optional[threading.Event] = None,
) -> List[SceneClip]:
    """Detect and score scenes across multiple videos."""
    all_clips: List[SceneClip] = []
    total = max(1, len(video_infos))
    for i, vinfo in enumerate(video_infos):
        if cancel_event and cancel_event.is_set():
            raise RuntimeError("Operation cancelled by user.")
        name = os.path.basename(vinfo.path)
        if progress_cb:
            progress_cb(f"Detecting scenes in {name} ({i + 1}/{total})...", i / total)
        clips = detect_scenes_for_video(
            vinfo,
            thumbnail_dir=thumbnail_dir,
            threshold=threshold,
            cancel_event=cancel_event,
        )
        all_clips.extend(clips)
    if progress_cb:
        progress_cb(f"Scene analysis complete: {len(all_clips)} scenes from {len(video_infos)} video(s).", 1.0)
    return all_clips
