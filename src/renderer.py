"""FFmpeg-based video renderer v1.1.0 with real visual transitions, beat effects, NVENC GPU & CPU fallback."""

from __future__ import annotations

from . import performance as perf,hardware
from .cinema import Stack, PULSE, check_flashes
from .grading import signature
from .velocity import frames as timed_frames
from .tracking import framing
from .lyrics import subtitles
from .visual import Composite, schedule, LABELS
from .camera import Motion, choreography, MOVES
import numpy as np
from dataclasses import replace
from .overrides import Animate,resolve,configs,bypass
from .output import ENCODERS,encoder_options,verify,cache_file,store_shot,prune,local
from .visual import GRADES
import json
import os
import subprocess
import tempfile
import threading
import time
from typing import Callable, Dict, List, Optional, Tuple

from .effects import (
    build_beat_effect_filters,
    transition_filters,
    get_xfade_name,
)
from .models import (
    PREVIEW_RESOLUTION_MAP,
    EditPlan,
    EditSegment,
    ExportSettings,
    get_output_dimensions,
)
from .presets import get_preset

ProgressCallback = Callable[[str, float], None]
LogCallback = Callable[[str], None]

_NVENC_CHECK_CACHE: Optional[bool] = None
_SOURCE_DUR_CACHE: Dict[str, float] = {}


def _get_creation_flags() -> int:
    if os.name == "nt":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return 0


def check_nvenc_available(force_recheck: bool = False) -> bool:
    """Test whether h264_nvenc actually works on this GPU right now."""
    global _NVENC_CHECK_CACHE
    if _NVENC_CHECK_CACHE is not None and not force_recheck:
        return _NVENC_CHECK_CACHE

    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        "color=c=black:s=256x256:d=0.2:r=25",
        "-c:v",
        "h264_nvenc",
        "-pix_fmt",
        "yuv420p",
        "-f",
        "null",
        "-",
    ]
    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=15,
            creationflags=_get_creation_flags(),
        )
        _NVENC_CHECK_CACHE = res.returncode == 0
    except Exception:
        _NVENC_CHECK_CACHE = False
    return _NVENC_CHECK_CACHE


def _probe_duration(path: str, use_cache: bool = False) -> float:
    if use_cache:
        stat=os.stat(path)
        key=(path,stat.st_size,stat.st_mtime_ns)
        if key in _SOURCE_DUR_CACHE:return _SOURCE_DUR_CACHE[key]
    cmd = [
        "ffprobe","-protocol_whitelist","file",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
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
        return 0.0
    data = json.loads(res.stdout or "{}")
    try:
        dur = float((data.get("format") or {}).get("duration") or 0.0)
    except ValueError:
        dur = 0.0
    if use_cache and dur > 0:
        if len(_SOURCE_DUR_CACHE)>512:_SOURCE_DUR_CACHE.clear()
        _SOURCE_DUR_CACHE[key] = dur
    return dur


def _video_encoder_args(
    use_nvenc: bool,
    cq_or_crf: int,
    is_preview: bool,
    fast_intermediate: bool = False,
) -> List[str]:
    """Build FFmpeg video encoder flags for NVENC or libx264."""
    if use_nvenc:
        if fast_intermediate or is_preview:
            preset = "p1"
            cq = max(18, min(30, cq_or_crf + (3 if is_preview else -3)))
        else:
            preset = "p5"
            cq = cq_or_crf
        return [
            "-c:v",
            "h264_nvenc",
            "-preset",
            preset,
            "-rc",
            "vbr",
            "-cq",
            str(cq),
            "-b:v",
            "0",
            "-pix_fmt",
            "yuv420p",
        ]
    if fast_intermediate or is_preview:
        preset = "ultrafast" if is_preview else "superfast"
        crf = max(16, min(30, cq_or_crf + (4 if is_preview else -3)))
    else:
        preset = "medium"
        crf = cq_or_crf
    return [
        "-c:v",
        "libx264",
        "-preset",
        preset,
        "-crf",
        str(crf),
        "-pix_fmt",
        "yuv420p",
    ]


def _run_ffmpeg(
    cmd: List[str],
    cancel_event: Optional[threading.Event] = None,
    log_cb: Optional[LogCallback] = None,
) -> Tuple[int, str]:
    """Run FFmpeg subprocess cleanly with polling cancellation support."""
    proc = subprocess.Popen(
        perf.limited(cmd),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,errors="replace",
        creationflags=_get_creation_flags(),
    )
    from collections import deque
    stderr_lines = deque(maxlen=120)

    def _drain_stderr() -> None:
        if proc.stderr is None:
            return
        for line in proc.stderr:
            stderr_lines.append(line)

    reader = threading.Thread(target=_drain_stderr, daemon=True)
    reader.start()

    last_check=time.monotonic()
    while proc.poll() is None:
        if time.monotonic()-last_check>1:
            try:perf.space()
            except OSError:
                proc.kill()
                proc.wait()
                reader.join(timeout=2)
                raise
            last_check=time.monotonic()
        if cancel_event and cancel_event.is_set():
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            reader.join(timeout=2)
            raise RuntimeError("Render cancelled by user.")
        time.sleep(0.08)

    reader.join(timeout=5)
    err_text = "".join(stderr_lines).strip()
    if proc.returncode != 0 and log_cb and err_text:
        log_cb(f"FFmpeg error detail: {err_text[-500:]}")
    return proc.returncode, err_text


def _stream_motion(decode, encode, motion, width, height, fps, frames, pad, cancel, log):
    """Pipe normalized frames through OpenCV before transition filters."""
    processes = []
    finished=threading.Event()
    def interrupt():
        # A blocked pipe read/write cannot poll the cancellation token itself.
        while not finished.wait(.12):
            if cancel.is_set():
                for proc in processes:
                    if proc.poll() is None:proc.kill()
                return
    watcher=None
    with tempfile.TemporaryFile() as errors:
        try:
            for cmd, pipes in ((decode, dict(stdout=subprocess.PIPE)),
                               (encode, dict(stdin=subprocess.PIPE))):
                processes.append(subprocess.Popen(perf.limited(cmd), stderr=errors,
                    creationflags=_get_creation_flags(), **pipes))
            reader, writer = processes
            if cancel:
                watcher=threading.Thread(target=interrupt,daemon=True)
                watcher.start()
            for i,frame in enumerate(timed_frames(reader.stdout,frames,width,height,fps,pad,motion,cancel,getattr(motion,"interpolator",None))):
                if i%max(1,round(fps))==0:perf.space()
                writer.stdin.write(memoryview(motion.render(frame, i/fps-pad)).cast("B"))
            writer.stdin.close()
            if writer.wait() == 0 and reader.wait() == 0:
                return True
        except (BrokenPipeError,RuntimeError) as exc:
            if cancel and cancel.is_set():raise RuntimeError("Render cancelled.") from exc
            if not isinstance(exc,BrokenPipeError):raise
        finally:
            finished.set()
            if watcher:watcher.join()
            for proc in processes:
                if proc.poll() is None:
                    proc.kill()
                proc.wait()
                if proc.stdout:
                    proc.stdout.close()
                if proc.stdin and not proc.stdin.closed:
                    try:
                        proc.stdin.close()
                    except BrokenPipeError:
                        pass
        if log:
            errors.seek(0)
            log(errors.read().decode(errors="replace")[-900:])
        return False


def _render_normalized_segment(
    seg: EditSegment,
    out_path: str,
    width: int,
    height: int,
    fps: int,
    left_pad: float,
    right_pad: float,
    in_trans_id: str,
    in_trans_dur: float,
    out_trans_id: str,
    out_trans_dur: float,
    intensity: float,
    beat_effects_enabled: bool,
    bpm: float,
    color_filter: str,
    use_nvenc: bool,
    cq: int,
    is_preview: bool,
    cancel_event: Optional[threading.Event],
    log_cb: Optional[LogCallback],
    motion=None,
    reduced_flash=False,
    incoming_strength=None,
) -> bool:
    """Render a single normalized, muted video segment with real transition & beat filters."""
    slot_dur = (round(seg.timeline_end * fps) - round(seg.timeline_start * fps)) / fps
    target_dur = slot_dur + left_pad + right_pad

    # Optional speed_ramp effect applies a subtle smooth slow-down bias on top of clip speed
    speed = max(0.25, min(2.0, seg.speed_factor))
    has_speed_ramp = bool(beat_effects_enabled and "speed_ramp" in seg.beat_effects)
    strength = min(1.,max(0.,float(seg.edits.get("beat_strength",intensity))))
    if has_speed_ramp and speed >= 0.99 and "beat_strength" not in seg.edits:
        speed = max(0.65, 1.0 - 0.25 * max(0.2, min(1.0, intensity)))

    src_file_dur = _probe_duration(seg.source_path, use_cache=True)
    extra_left_src = left_pad * speed
    seek_start = max(0.0, seg.source_start - extra_left_src)
    if seg.section:
        # Never seek into the preceding scene for a transition handle.
        seek_start = seg.source_start
    if src_file_dur > 0:
        avail_src = max(0.1, src_file_dur - seek_start)
    else:
        avail_src = max(0.1, seg.source_duration + extra_left_src + right_pad * speed)

    needed_src = target_dur * speed
    read_dur = min(avail_src, needed_src + 0.20)
    if seg.section:
        read_dur = min(read_dur,seg.source_start+seg.source_duration-seek_start)
    filters: List[str] = []

    # 1. Slow motion / speed ramp timing
    if has_speed_ramp and "beat_strength" in seg.edits:
        from .audio_mix import ramp_delay
        delay = ramp_delay(seg.timeline_duration,strength)
        length = max(.04,seg.timeline_duration)
        filters.append(f"settb=AVTB,setpts='PTS/{speed}+{delay}/(2*TB)*(1-cos(2*PI*T/({speed}*{length})))'")
    elif has_speed_ramp:
        # Smooth sinusoidal speed variation anchored around `speed` (slower middle, faster edges)
        base_factor = 1.0 / speed
        ramp_amp = 0.18 * max(0.02, strength)
        filters.append(
            f"setpts='({base_factor:.4f}*(1+{ramp_amp:.3f}*sin(PI*clip(T/{max(target_dur,0.2):.4f},0,1))))*PTS'"
        )
    elif abs(speed-1.) > .0001:
        filters.append(f"setpts={1.0 / speed:.6f}*PTS")

    # 2. Smart cover scale + center crop to target aspect ratio
    filters.extend(framing(seg,width,height,seek_start,speed))
    filters.append("setsar=1")
    filters.append(f"fps={fps}:start_time=0" if seg.section else f"fps={fps}")

    if seg.section and left_pad:
        filters.append(f"tpad=start_mode=clone:start={round(left_pad*fps)}")
    # Guarantee segment reaches exact target_dur before applying timed head/tail effects
    filters.append("tpad=stop_mode=clone:stop=-1")
    filters.append(f"trim=end_frame={round(target_dur * fps)}")
    filters.append("setpts=N" if seg.section else "setpts=PTS-STARTPTS")
    filters.append("format=yuv420p")

    # 3. Color grading
    if color_filter:
        filters.append(color_filter)

    if seg.section and color_filter:
        # Follow the sampled envelope with short continuous ramps.
        levels = list(zip(seg.vfx_times[::5],seg.vfx_energy[::5]))
        if levels:
            expr = str(round(.95+.13*levels[0][1],4))
            for (t,v),(_,next_v) in zip(levels,levels[1:]):
                expr+=f"+({.13*(next_v-v):.4f})*clip((t-{left_pad+t:.4f})/.5,0,1)"
            filters.append(f"eq=saturation='{expr}':eval=frame")
    # 4. Beat-synchronized effects (bass zoom, flash, shake, rhythmic pulse)
    if beat_effects_enabled and seg.beat_effects:
        local_beats = [
            round((b - seg.timeline_start) + left_pad, 4)
            for b in (seg.bass_hits if seg.section and seg.bass_hits and "bass_zoom" in seg.beat_effects else seg.segment_beats)
            if 0.0 <= (b - seg.timeline_start) + left_pad <= target_dur
        ]
        if "beat_strength" in seg.edits:
            local_beats = local_beats[:1]
        fx_filters, _ = build_beat_effect_filters(
            effects=[m for m in seg.beat_effects if not reduced_flash or m not in ("beat_flash","rhythmic_pulse")],
            local_beats=local_beats,
            target_dur=target_dur,
            width=width,
            height=height,
            intensity=strength,
            bpm=bpm,
        )
        filters.extend(fx_filters)

    split = len(filters)
    # 5. Transition head (incoming) & tail (outgoing) real pixel/geometry filters
    if in_trans_id and in_trans_id != "cut" and in_trans_dur > 0.04:
        filters.extend(
            transition_filters(in_trans_id, target_dur, in_trans_dur, width, height, intensity if incoming_strength is None else incoming_strength, fps, True)
        )
    if out_trans_id and out_trans_id != "cut" and out_trans_dur > 0.04:
        filters.extend(
            transition_filters(out_trans_id, target_dur, out_trans_dur, width, height, intensity, fps, False)
        )

    # Final safety clamp so frame size, fps, and pix_fmt stay 100% uniform for xfade
    filters.append("setsar=1")
    filters.append(f"trim=end_frame={round(target_dur * fps)}")
    filters.append("setpts=N" if seg.section else "setpts=PTS-STARTPTS")
    filters.append(f"fps={fps}")
    filters.append("format=yuv420p")

    hw=perf.accelerate(seg.source_path,filters,width,height,use_nvenc,log_cb)
    vf = ",".join(filters)
    enc_args = _video_encoder_args(use_nvenc, cq, is_preview, fast_intermediate=True)

    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        *hw,"-ss",
        f"{seek_start:.4f}",
        "-t",
        f"{read_dur:.4f}",
        "-protocol_whitelist","file","-i",
        seg.source_path,
        "-an",  # Strictly mute original video audio
        "-vf",
        vf,
        *enc_args,
        "-movflags",
        "+faststart",
        out_path,
    ]
    if motion:
        decode = cmd[:cmd.index("-vf")] + ["-vf", ",".join(filters[:split]),
            "-frames:v", str(round(target_dur*fps)), * (["-fps_mode","passthrough"] if seg.section else []),"-pix_fmt", "bgr24", "-f", "rawvideo", "pipe:1"]
        encode = cmd[:5] + ["-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{width}x{height}",
            "-framerate", str(fps), "-i", "pipe:0", "-vf", ",".join(["format=yuv420p"]+filters[split:]),
            *enc_args, out_path]
        return _stream_motion(decode, encode, motion, width, height, fps,
                              round(target_dur*fps), left_pad, cancel_event, log_cb)
    rc, _ = _run_ffmpeg(cmd, cancel_event=cancel_event, log_cb=log_cb)
    return rc == 0


def _merge_with_xfade(
    clip_paths: List[str],
    transitions: List[Tuple[str, float]],
    out_path: str,
    fps: int,
    use_nvenc: bool,
    cq: int,
    is_preview: bool,
    cancel_event: Optional[threading.Event],
    log_cb: Optional[LogCallback],
) -> bool:
    """Merge a group of clips (<=8) using FFmpeg xfade transitions."""
    if len(clip_paths) == 1:
        cmd = [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-protocol_whitelist","file","-i",
            clip_paths[0],
            "-c",
            "copy",
            out_path,
        ]
        rc, _ = _run_ffmpeg(cmd, cancel_event=cancel_event, log_cb=log_cb)
        return rc == 0

    durations = [round(_probe_duration(p) * fps) / fps for p in clip_paths]
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    for p in clip_paths:
        cmd.extend(["-protocol_whitelist","file","-i", p])

    filter_parts: List[str] = []
    for i in range(len(clip_paths)):
        filter_parts.append(f"[{i}:v]fps={fps},setpts=N,format=yuv444p[v{i}]")

    cur_label = "[v0]"
    cur_len = durations[0]
    for i in range(1, len(clip_paths)):
        trans_id, t_dur = transitions[i - 1]
        xfade_name = get_xfade_name(trans_id)
        if xfade_name == "cut" or t_dur <= 0.04:
            xfade_name = "fade"
            t_dur = 0.02
        safe_dur = t_dur
        offset = max(0.0, cur_len - safe_dur)
        next_label = f"[x{i}]" if i < len(clip_paths) - 1 else "[vout]"
        filter_parts.append(
            f"{cur_label}[v{i}]xfade=transition={xfade_name}:duration={safe_dur:.4f}:offset={offset:.4f}{next_label}"
        )
        cur_label = next_label
        cur_len = cur_len + durations[i] - safe_dur

    filter_complex = ";".join(filter_parts)
    enc_args = _video_encoder_args(use_nvenc, cq, is_preview, fast_intermediate=True)
    cmd.extend(
        [
            "-filter_complex",
            filter_complex,
            "-map",
            "[vout]",
            "-an",
            *enc_args,
            out_path,
        ]
    )
    rc, _ = _run_ffmpeg(cmd, cancel_event=cancel_event, log_cb=log_cb)
    return rc == 0


def _concat_clips(
    clip_paths: List[str],
    out_path: str,
    tmpdir: str,
    cancel_event: Optional[threading.Event],
    log_cb: Optional[LogCallback],
) -> bool:
    """Fast lossless concat for hard-cut sequences."""
    list_path = os.path.join(tmpdir, f"concat_{abs(hash(out_path)) % 100000}.txt")
    with open(list_path, "w", encoding="utf-8") as f:
        for p in clip_paths:
            escaped = p.replace("\\", "/").replace("'", "'\\''")
            f.write(f"file '{escaped}'\n")
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "concat",
        "-safe",
        "0",
        "-protocol_whitelist","file","-i",
        list_path,
        "-c",
        "copy",
        out_path,
    ]
    rc, _ = _run_ffmpeg(cmd, cancel_event=cancel_event, log_cb=log_cb)
    return rc == 0


def _chunked_xfade_merge(
    seg_paths: List[str],
    transitions: List[Tuple[str, float]],
    out_path: str,
    tmpdir: str,
    fps: int,
    use_nvenc: bool,
    cq: int,
    is_preview: bool,
    progress_cb: Optional[ProgressCallback],
    cancel_event: Optional[threading.Event],
    log_cb: Optional[LogCallback],
    group_size: int = 8,
) -> bool:
    """Merge a contiguous run of transitioned segments in safe groups of <=group_size."""
    cur_paths = list(seg_paths)
    cur_trans = list(transitions)
    pass_idx = 0
    while len(cur_paths) > 1:
        if len(cur_paths) <= group_size:
            return _merge_with_xfade(
                cur_paths, cur_trans, out_path, fps, use_nvenc, cq, is_preview, cancel_event, log_cb
            )

        next_paths: List[str] = []
        next_trans: List[Tuple[str, float]] = []
        groups = [
            (i, min(i + group_size, len(cur_paths)))
            for i in range(0, len(cur_paths), group_size)
        ]
        for g_idx, (start, end) in enumerate(groups):
            sub_paths = cur_paths[start:end]
            sub_trans = cur_trans[start : end - 1]
            chunk_out = os.path.join(tmpdir, f"chunk_p{pass_idx}_g{g_idx}_{abs(hash(out_path)) % 9999}.mp4")
            if progress_cb:
                frac = 0.65 + 0.18 * (g_idx / max(1, len(groups)))
                progress_cb(f"Blending transition group {g_idx + 1}/{len(groups)}...", frac)
            ok = _merge_with_xfade(
                sub_paths, sub_trans, chunk_out, fps, use_nvenc, cq, is_preview, cancel_event, log_cb
            )
            if not ok:
                return False
            next_paths.append(chunk_out)
            if end < len(cur_paths):
                next_trans.append(cur_trans[end - 1])
        cur_paths = next_paths
        cur_trans = next_trans
        pass_idx += 1
    return True


def _chunked_assemble(
    seg_paths: List[str],
    transitions: List[Tuple[str, float]],
    out_path: str,
    tmpdir: str,
    fps: int,
    use_nvenc: bool,
    cq: int,
    is_preview: bool,
    progress_cb: Optional[ProgressCallback],
    cancel_event: Optional[threading.Event],
    log_cb: Optional[LogCallback],
    group_size: int = 8,
) -> bool:
    """Assemble segments preserving crisp hard cuts where requested and smooth xfade elsewhere."""
    has_any_xfade = any(name != "cut" and dur > 0.04 for name, dur in transitions)
    if not has_any_xfade:
        if progress_cb:
            progress_cb("Joining clips...", 0.78)
        return _concat_clips(seg_paths, out_path, tmpdir, cancel_event, log_cb)

    # Split into contiguous runs separated by hard cuts so hard cuts remain truly crisp
    runs: List[Tuple[List[str], List[Tuple[str, float]]]] = []
    cur_p = [seg_paths[0]]
    cur_t: List[Tuple[str, float]] = []
    for i, (t_id, t_dur) in enumerate(transitions):
        if t_id == "cut" or t_dur <= 0.04:
            runs.append((cur_p, cur_t))
            cur_p = [seg_paths[i + 1]]
            cur_t = []
        else:
            cur_t.append((t_id, t_dur))
            cur_p.append(seg_paths[i + 1])
    runs.append((cur_p, cur_t))

    if len(runs) == 1:
        if progress_cb:
            progress_cb("Blending transitions...", 0.80)
        return _chunked_xfade_merge(
            runs[0][0], runs[0][1], out_path, tmpdir, fps, use_nvenc, cq, is_preview, progress_cb, cancel_event, log_cb, group_size
        )

    run_outputs: List[str] = []
    for r_idx, (rp, rt) in enumerate(runs):
        if len(rp) == 1:
            run_outputs.append(rp[0])
            continue
        r_out = os.path.join(tmpdir, f"run_{r_idx}.mp4")
        if progress_cb:
            progress_cb(f"Blending transition run {r_idx + 1}/{len(runs)}...", 0.65 + 0.18 * (r_idx / len(runs)))
        ok = _chunked_xfade_merge(
            rp, rt, r_out, tmpdir, fps, use_nvenc, cq, is_preview, progress_cb, cancel_event, log_cb, group_size
        )
        if not ok:
            return False
        run_outputs.append(r_out)

    return _concat_clips(run_outputs, out_path, tmpdir, cancel_event, log_cb)


def _mux_music_and_finalize(
    video_path: str,
    music_path: str,
    music_duration: float,
    output_path: str,
    use_nvenc: bool,
    cq: int,
    is_preview: bool,
    audio_fade_out: float,
    cancel_event: Optional[threading.Event],
    log_cb: Optional[LogCallback],
    final_filters=(),
    settings=None, offset=0., composition=None, original_audio=None,
) -> bool:
    """Mux music audio onto assembled silent video and enforce exact music_duration."""
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)

    vid_dur = _probe_duration(video_path, use_cache=False)
    vf_chain: List[str] = []
    if vid_dur > 0 and vid_dur < music_duration - 0.02:
        vf_chain.append(f"tpad=stop_mode=clone:stop_duration={music_duration - vid_dur + 0.25:.4f}")

    af_chain: List[str] = []
    if audio_fade_out > 0.0 and music_duration > audio_fade_out + 1.0:
        fade_start = max(0.0, music_duration - audio_fade_out)
        af_chain.append(f"afade=t=out:st={fade_start:.4f}:d={audio_fade_out:.4f}")

    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-protocol_whitelist","file","-i",
        video_path,
        "-ss",str(offset),
        "-protocol_whitelist","file","-i",
        music_path,
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
    ]
    vf_chain.extend(f for f in final_filters if f)
    def master_chain(base,label,graph,chain):
        if settings.gain!=100:chain.append(f"volume={settings.gain/100}")
        if settings.lufs:
            import math,re
            if not -35<=settings.lufs<=-8:raise ValueError("LUFS must be between -35 and -8.")
            if "loudnorm" not in hardware.capabilities(hardware.shutil.which("ffmpeg")):
                raise ValueError("This FFmpeg build lacks loudnorm.")
            if log_cb:log_cb("Measuring mixed audio for two-pass loudness normalization")
            length=round(music_duration*48000)
            chain.extend(["aresample=48000",f"atrim=end_sample={length}","asetpts=N/SR/TB"])
            target=f"loudnorm=I={settings.lufs}:TP=-1.5:LRA=11"
            test=base.copy()
            test[test.index("-loglevel")+1]="info"
            measure=";".join(graph+[f"[{label}]"+",".join(chain+[target+":print_format=json"])+"[meter]"])
            test+=["-filter_complex",measure,"-map","[meter]","-f","null","-"]
            rc,detail=_run_ffmpeg(test,cancel_event,log_cb)
            block=re.search(r'\{\s*"input_i".*?\}',detail,re.S)
            if rc or not block:raise ValueError("Unable to measure audio loudness. Check FFmpeg logs.")
            values=json.loads(block.group())
            fields=["input_i","input_tp","input_lra","input_thresh","target_offset"]
            i,tp,lra,th,offset_db=[float(values[k]) for k in fields]
            if not all(math.isfinite(v) for v in (i,tp,lra,th,offset_db)):
                raise ValueError("No measurable programme loudness. Disable LUFS for silence.")
            if log_cb:log_cb(f"Measured {i} LUFS / {tp} dBTP. Target {settings.lufs} LUFS.")
            chain.append(target+f":measured_I={i}:measured_TP={tp}:measured_LRA={lra}:measured_thresh={th}:offset={offset_db}:linear=true")
        elif settings.gain>100:
            chain.append("alimiter=limit=0.9:level=0:latency=1")
    if composition:
        from .tracks import compose
        master, width, height, fps = composition
        del cmd[-4:]
        cmd.extend(["-nostdin", "-filter_complex_threads", "2"])
        graph, sound, video, audio = compose(cmd, master, offset, music_duration, width, height, fps, settings.bypass)
        if master.mix:
            from .audio_mix import finish
            audio = finish(cmd,sound,audio,master.mix,music_duration,original_audio)
            af_chain.clear()
        master_chain(cmd,audio,sound,af_chain)
        graph.append(f"[{video}]" + ",".join(vf_chain or ["null"]) + "[picture]")
        sound.append(f"[{audio}]" + ",".join(af_chain or ["anull"]) + "[sound]")
        # The default AAC search can stall on high-bitrate mono after digital silence.
        cmd.extend(["-filter_complex", ";".join(graph), "-filter_complex", ";".join(sound),
                    "-map", "[picture]", "-map", "[sound]", "-aac_coder", "fast"])
        af_chain.clear()
    else:
        master_chain(cmd[:-4],"1:a:0",[],af_chain)
        if vf_chain:cmd.extend(["-vf", ",".join(vf_chain)])
    if is_preview and not composition and not vf_chain and abs(vid_dur-music_duration)<.001:
        cmd.extend(["-c:v","copy"])
        if log_cb:log_cb("Preview remux: copying verified-length H.264 picture")
    else:
        cmd.extend(encoder_options(settings,use_nvenc))

    if af_chain:
        cmd.extend(["-af", ",".join(af_chain)])

    cmd.extend(
        [
            "-c:a",
            "aac",
            "-b:a",
            "128k" if is_preview else f"{settings.audio_kbps}k",
            "-ar",
            str(settings.sample_rate),
            "-t",
            f"{music_duration:.4f}",
            "-movflags",
            "+faststart",
            output_path,
        ]
    )
    rc, _ = _run_ffmpeg(cmd, cancel_event=cancel_event, log_cb=log_cb)
    return rc == 0


@perf.guarded
def render_edit_plan(
    plan: EditPlan,
    settings: ExportSettings,
    progress_cb: Optional[ProgressCallback] = None,
    log_cb: Optional[LogCallback] = None,
    cancel_event: Optional[threading.Event] = None,
) -> Tuple[str, str]:
    """Render EditPlan with full visual transitions and beat effects.

    Returns (output_path, encoder_used) where encoder_used is 'h264_nvenc' or 'libx264'.
    """
    if not plan.segments:
        raise ValueError("Edit plan has no segments to render.")
    from .capabilities import require_tools
    require_tools()
    if any(s.timeline_duration<.039 or s.transition_duration<0 for s in plan.segments):
        raise ValueError("Invalid shot or transition duration.")

    # Keep the verified destination stable across asynchronous rendering.
    target=local(settings.output_path)
    if os.path.islink(settings.output_path):
        raise ValueError("Choose an output that is not a symbolic link.")
    def stamp():
        try:
            st=target.lstat()
        except FileNotFoundError:
            return None
        return st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns
    initial=stamp()
    layer_paths = [c["path"] for c in plan.layers if c["lane"] != "FX"]
    lut_paths=[n["lut"] for s in plan.segments for n in s.edits.get("stack",[]) if n["id"]=="grade/Cube LUT" and n["enabled"]]
    for source in lut_paths + layer_paths + [plan.music_path] + [s.source_path for s in plan.segments if not s.gap]:
        local(source)
        if os.path.exists(settings.output_path) and os.path.samefile(source, settings.output_path):
            raise ValueError("Choose a different output file to protect your source media.")
    local(settings.output_path)
    local(plan.music_path)
    if settings.bypass:
        plan=bypass(plan)
        settings=replace(settings,camera=None,visual=None,beat_effects_enabled=False,apply_color_grade=False)
    if settings.visual and not settings.visual.reduced:
        check_flashes(plan)
    rife_row=None
    if any(s.edits.get("velocity",{}).get("rife") for s in plan.segments):
        from .enhance_models import Registry,Network,interpolate
        if not settings.registry_root:raise ValueError("A registered RIFE model is required for this retime.")
        rife_row=Registry(settings.registry_root).verified("RIFE midpoint",cancel_event)
    shots,layers=resolve(plan,settings.camera,settings.visual)
    master=plan
    offset=0.
    if settings.region is not None:
        first,last=settings.region
        rows=plan.segments[first:last+1]
        offset=rows[0].timeline_start
        stop=rows[-1].timeline_end
        lyrics=tuple((max(0,a-offset),min(b,stop)-offset,text) for a,b,text in plan.lyrics if a<stop and b>offset)
        plan=replace(plan,segments=rows,music_duration=stop-offset,lyrics=lyrics)
    for s in plan.segments:
        if s.gap:raise ValueError(f"Fill the gap at clip {s.index+1} before rendering.")
        local(s.source_path)
    if settings.is_preview:
        settings=replace(settings,codec="h264",bitrate=0)
    codec=settings.codec
    protected=layer_paths+[plan.music_path]+[s.source_path for s in master.segments]
    if settings.is_preview:
        width, height = PREVIEW_RESOLUTION_MAP.get(settings.aspect_ratio, (640, 360))
        width,height=[2*round(v*settings.proxy/2) for v in (width,height)]
        fps = 24
    else:
        width, height = get_output_dimensions(settings.aspect_ratio, settings.resolution)
        fps = settings.fps

    width,height,fps=perf.dimensions(settings,plan,width,height,fps)
    preset = get_preset(plan.preset_name)
    color_filter = preset.color_grade_filter if settings.apply_color_grade else ""
    intensity = max(0.0, min(1.0, float(settings.transition_intensity)))
    beat_fx_on = bool(settings.beat_effects_enabled and plan.beat_effects_enabled)

    use_nvenc = False
    if perf.eligible(settings,width,height,log_cb):
        use_nvenc = check_nvenc_available() and (codec=='h264' or hardware.encoder(codec))
        if log_cb:
            mode_tag = "PREVIEW" if settings.is_preview else "EXPORT"
            if use_nvenc:
                log_cb(f"[{mode_tag}] Using NVIDIA GPU encoder: {ENCODERS[codec][1]} ({width}x{height} @ {fps}fps)")
            else:
                log_cb(f"[{mode_tag}] NVENC unavailable — falling back to CPU: {ENCODERS[codec][0]} ({width}x{height} @ {fps}fps)")
    elif log_cb:
        log_cb(f"Using CPU encoder: {ENCODERS[codec][0]} ({width}x{height} @ {fps}fps)")

    def _execute_with_encoder(try_nvenc: bool) -> bool:
        with tempfile.TemporaryDirectory(prefix="amvs_render_") as tmpdir:
            perf.workspace.set(tmpdir)
            rife_net=None
            n = len(plan.segments)
            seg_paths: List[str] = []
            transitions: List[Tuple[str, float]] = []

            # Round absolute beat positions once. Even overlaps put the midpoint
            # exactly on that frame, including across chunk boundaries.
            slots = [round(s.timeline_end * fps) - round(s.timeline_start * fps)
                     for s in plan.segments]
            t_durs = []
            for i, s in enumerate(plan.segments[:-1]):
                half = min(round(s.transition_duration * fps / 2),
                           int(0.4 * min(slots[i], slots[i + 1])))
                active = s.has_transition_enabled and s.transition_to_next != "cut"
                t_durs.append(2 * half / fps if active and half > 0 else 0.0)

            for i, seg in enumerate(plan.segments):
                if cancel_event and cancel_event.is_set():
                    raise RuntimeError("Render cancelled by user.")
                left_pad = (t_durs[i - 1] / 2.0) if i > 0 else 0.0
                right_pad = (t_durs[i] / 2.0) if i < n - 1 else 0.0
                in_trans_id = plan.segments[i - 1].transition_to_next if i > 0 else "cut"
                in_trans_dur = t_durs[i - 1] if i > 0 else 0.0
                out_trans_id = seg.transition_to_next if i < n - 1 else "cut"
                out_trans_dur = t_durs[i] if i < n - 1 else 0.0

                seg_out = os.path.join(tmpdir, f"seg_{i:04d}.mp4")

                if progress_cb:
                    progress_cb(
                        f"Rendering clip {i + 1}/{n} ({out_trans_id if i < n - 1 else 'end'})...",
                        0.05 + 0.58 * (i / n),
                    )

                perf.space()
                shot = shots.get(seg.index)
                if shot and log_cb:
                    log_cb(f"Clip {i+1} / {MOVES[shot[0]]} at {seg.timeline_start+shot[1]:.2f}s")
                cam,vis=configs(seg,settings)
                grade=GRADES.get(seg.edits.get("grade"),color_filter)
                keys=layers.get(seg.index)
                local_intensity=seg.edits.get("transition_intensity",intensity)
                incoming_strength=plan.segments[i-1].edits.get("transition_intensity",intensity) if i else intensity
                previous = plan.segments[i-1] if i else None
                lut_versions = [signature(n["lut"]) for n in seg.edits.get("stack",[])
                                if n["enabled"] and n["id"]=="grade/Cube LUT"]
                prev_ease = previous.edits.get("transition_ease") if previous else None
                use_rife=bool(rife_row and seg.edits.get("velocity",{}).get("rife"))
                cached=cache_file(settings.cache_dir,seg,width,height,fps,try_nvenc,settings.is_preview,
                    settings.crf_or_cq,grade,in_trans_id,out_trans_id,left_pad,right_pad,local_intensity,incoming_strength,
                    "render-6",rife_row if use_rife else None,settings.processing,lut_versions,prev_ease,beat_fx_on,master.edited,master.bpm,master.music_duration,shot,keys,cam if shot else None,vis if keys else None,vis.reduced)
                if cached and cached.is_file() and cached.stat().st_size:
                    if log_cb:log_cb(f"Reused cached clip {seg.index+1}")
                    seg_paths.append(str(cached))
                    if i<n-1:transitions.append((seg.transition_to_next,t_durs[i]))
                    continue
                motion = Motion(shot, cam, fps) if shot else None
                if motion and seg.section:
                    speed = cam.speed*(.73+.57*seg.energy_value)
                    motion.cfg = replace(cam,speed=min(2.,speed))
                    motion.beats = [t-seg.timeline_start for t in seg.bass_hits+seg.strong_beats]
                    if seg.protected:
                        motion.k *= .33
                    if seg.track:
                        motion.anchor = (seg, width/height)
                keys = layers.get(seg.index)
                if keys:
                    motion = Composite(motion, keys, vis, seg, master)
                    if log_cb:
                        log_cb(f"VFX clip {i+1}: " + " + ".join(LABELS[k] for k in keys))
                if set(seg.edits).intersection(("pan_x","pan_y","alpha","start","end","mix","glow","scale","rotation","end_scale","end_rotation","end_mix","end_glow")):
                    motion=Animate(motion,seg)
                if (seg.edits.get("stack") or seg.edits.get("velocity") or
                        in_trans_id in PULSE or out_trans_id in PULSE):
                    motion=Stack(motion,seg,previous,left_pad,right_pad,
                                 settings.visual is None or settings.visual.reduced)
                if use_rife:
                    if rife_net is None:rife_net=Network("RIFE midpoint",rife_row,False)
                    motion.interpolator=lambda a,b,t:interpolate(a,b,t,rife_net,2,cancel_event)
                render_seg=replace(seg,section="manual") if master.edited and not seg.section else seg
                ok = _render_normalized_segment(
                    motion=motion,
                    reduced_flash=bool(settings.visual and (settings.visual.enabled or master.edited) and settings.visual.reduced),
                    seg=render_seg,
                    out_path=seg_out,
                    width=width,
                    height=height,
                    fps=fps,
                    left_pad=left_pad,
                    right_pad=right_pad,
                    in_trans_id=in_trans_id,
                    in_trans_dur=in_trans_dur,
                    out_trans_id=out_trans_id,
                    out_trans_dur=out_trans_dur,
                    intensity=local_intensity,incoming_strength=incoming_strength,
                    beat_effects_enabled=beat_fx_on or bool(seg.edits.get("beat")),
                    bpm=plan.bpm,
                    color_filter=grade,
                    use_nvenc=try_nvenc,
                    cq=settings.crf_or_cq,
                    is_preview=settings.is_preview,
                    cancel_event=cancel_event,
                    log_cb=log_cb,
                )
                if not ok:
                    return False
                perf.space()
                store_shot(seg_out,cached)
                if progress_cb:
                    progress_cb(f"Encoded shot {i+1}/{n} · {seg.timeline_end-offset:.3f} s of picture",.05+.58*(i+1)/n)
                seg_paths.append(seg_out)
                if i < n - 1:
                    transitions.append((seg.transition_to_next, t_durs[i]))

            perf.space()
            assembled_path = os.path.join(tmpdir, "assembled.mp4")
            ok = _chunked_assemble(
                seg_paths=seg_paths,
                transitions=transitions,
                out_path=assembled_path,
                tmpdir=tmpdir,
                fps=fps,
                use_nvenc=try_nvenc,
                cq=settings.crf_or_cq,
                is_preview=settings.is_preview,
                progress_cb=progress_cb,
                cancel_event=cancel_event,
                log_cb=log_cb,
            )
            if not ok:
                return False

            if progress_cb:
                progress_cb("Muxing music & finalizing MP4...", 0.90)

            fade = min(1.2,plan.music_duration*.09)
            ending = f"fade=t=out:st={plan.music_duration-fade:.5f}:d={fade:.5f}" if plan.intelligent and plan.segments[-1].timeline_end==master.music_duration else ""
            if log_cb:log_cb("Final encoder: "+ENCODERS[codec][int(try_nvenc)])
            destination=target
            destination.parent.mkdir(parents=True,exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=destination.parent,delete=False,suffix=".mp4") as f:
                stage=f.name
            try:
                from .audio_mix import stem
                original_audio = stem(plan,tmpdir,_run_ffmpeg,cancel_event,log_cb,beat_fx_on) if master.mix else None
                perf.space()
                ok = _mux_music_and_finalize(
                original_audio=original_audio,
                settings=settings,offset=offset,
                composition=(master,width,height,fps) if master.layers or master.track_flags or master.mix else None,
                final_filters=(ending,subtitles(plan,tmpdir,width,height)),
                video_path=assembled_path,
                music_path=plan.music_path,
                music_duration=plan.music_duration,
                output_path=stage,
                use_nvenc=try_nvenc,
                cq=settings.crf_or_cq,
                is_preview=settings.is_preview,
                audio_fade_out=0 if settings.region else settings.audio_fade_out,
                cancel_event=cancel_event,
                log_cb=log_cb,
                )
                if ok:
                    if cancel_event and cancel_event.is_set():raise RuntimeError("Render cancelled.")
                    verify(stage,width,height,plan.music_duration,fps,codec)
                    if log_cb:log_cb(f"Verified {width} x {height} / {fps} fps / {codec} + AAC / {plan.music_duration:.3f}s")
                    if cancel_event and cancel_event.is_set():raise RuntimeError("Render cancelled.")
                    if stamp()!=initial:
                        raise FileExistsError("Output changed during rendering. Choose a new destination.")
                    if initial is None and os.name=="nt":
                        os.rename(stage,destination)
                    else:
                        os.replace(stage,destination)
                return ok
            finally:
                if os.path.exists(stage):os.unlink(stage)

    try:
        ok = _execute_with_encoder(use_nvenc)
    except RuntimeError as exc:
        if not use_nvenc or 'cancel' in str(exc).lower():raise
        if log_cb:log_cb(f"Hardware attempt stopped: {exc}")
        ok=False
    encoder_used = ENCODERS[codec][int(use_nvenc)]

    if not ok and use_nvenc:
        if cancel_event and cancel_event.is_set():
            raise RuntimeError("Render cancelled by user.")
        if log_cb:
            log_cb("NVENC render failed — retrying automatically with CPU encoder...")
        if progress_cb:
            progress_cb("Retrying with CPU encoder...", 0.05)
        ok = _execute_with_encoder(False)
        encoder_used = ENCODERS[codec][0]

    if not ok:
        perf.cancelled(cancel_event)
        raise RuntimeError("Video rendering failed. Check the activity log for FFmpeg details.")

    if settings.cache_dir:prune(settings.cache_dir,protected+[settings.output_path],settings.cache_mb*1048576)
    if progress_cb:
        progress_cb(f"Complete! Saved using {encoder_used}.", 1.0)
    return settings.output_path, encoder_used
