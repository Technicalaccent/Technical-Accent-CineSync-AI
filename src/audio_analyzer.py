"""Offline music analyzer using FFmpeg, SoundFile, NumPy, SciPy, and Librosa."""

from __future__ import annotations

from collections import OrderedDict
from copy import deepcopy
from .structure import analyze_structure
import json

_CACHE = OrderedDict()
import os
import subprocess
import tempfile
import threading
from typing import Callable, Optional, Tuple

import librosa
import numpy as np
import soundfile as sf
from scipy.ndimage import gaussian_filter1d

from .models import AudioAnalysis

ProgressCallback = Callable[[str, float], None]


def _get_creation_flags() -> int:
    if os.name == "nt":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return 0


def probe_audio_file(path: str) -> Tuple[float, int, int, str]:
    """Return (duration_s, sample_rate, channels, codec_name) using ffprobe."""
    if not os.path.isfile(path):
        raise FileNotFoundError(f"Music file not found: {path}")

    cmd = [
        "ffprobe","-protocol_whitelist","file",
        "-v",
        "error",
        "-select_streams",
        "a:0",
        "-show_entries",
        "stream=codec_name,sample_rate,channels,duration:format=duration",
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
        raise RuntimeError(f"ffprobe failed on audio '{path}': {res.stderr.strip()}")

    data = json.loads(res.stdout or "{}")
    streams = data.get("streams") or []
    fmt = data.get("format") or {}
    if not streams:
        raise ValueError(f"No audio stream found in file: {path}")

    st = streams[0]
    dur_str = fmt.get("duration") or st.get("duration") or "0"
    duration = float(dur_str)
    sample_rate = int(st.get("sample_rate") or 44100)
    channels = int(st.get("channels") or 2)
    codec = str(st.get("codec_name") or "unknown")
    return duration, sample_rate, channels, codec


def _decode_to_mono_wav(input_path: str, target_sr: int = 22050) -> Tuple[np.ndarray, int]:
    """Decode any audio file (MP3, WAV, etc.) locally to mono float32 samples."""
    ext = os.path.splitext(input_path)[1].lower()
    if ext == ".wav" and os.path.getsize(input_path)<64*1024*1024:
        try:
            y, sr = sf.read(input_path, dtype="float32", always_2d=True)
            mono = y.mean(axis=1)
            if sr != target_sr and len(mono) > 0:
                mono = librosa.resample(mono, orig_sr=sr, target_sr=target_sr)
                sr = target_sr
            return mono.astype(np.float32), int(sr)
        except Exception:
            pass  # Fall back to ffmpeg decoding for unusual WAV encodings

    with tempfile.TemporaryDirectory(prefix="amvs_audio_") as tmpdir:
        tmp_wav = os.path.join(tmpdir, "decoded.wav")
        cmd = [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-protocol_whitelist","file","-i",
            input_path,
            "-vn",
            "-ac",
            "1",
            "-ar",
            str(target_sr),
            "-c:a",
            "pcm_f32le",
            tmp_wav,
        ]
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            creationflags=_get_creation_flags(),
        )
        if res.returncode != 0:
            raise RuntimeError(f"FFmpeg audio decode failed: {res.stderr.strip()}")
        y, sr = sf.read(tmp_wav, dtype="float32")
        return np.asarray(y, dtype=np.float32), int(sr)


def _compute_waveform_peaks(y: np.ndarray, num_bins: int = 1200) -> list[float]:
    """Compute normalized absolute peak amplitude bins for waveform rendering."""
    if len(y) == 0:
        return []
    bins = min(num_bins, max(1, len(y)))
    edges = np.linspace(0, len(y), bins + 1, dtype=np.int64)
    peaks = np.zeros(bins, dtype=np.float32)
    for i in range(bins):
        s, e = edges[i], edges[i + 1]
        if e > s:
            peaks[i] = float(np.max(np.abs(y[s:e])))
    max_val = float(peaks.max())
    if max_val > 1e-6:
        peaks /= max_val
    return [float(v) for v in peaks]


def analyze_audio(
    path: str,
    progress_cb: Optional[ProgressCallback] = None,
    cancel_event: Optional[threading.Event] = None,
    waveform_bins: int = 1200,
) -> AudioAnalysis:
    """Analyze a local MP3/WAV track for BPM, beats, onsets, energy curve, and waveform."""

    def _report(msg: str, frac: float) -> None:
        if progress_cb:
            progress_cb(msg, frac)

    def _check_cancel() -> None:
        if cancel_event and cancel_event.is_set():
            raise RuntimeError("Operation cancelled by user.")

    _check_cancel()
    stat = os.stat(path)
    cache_key = (os.path.abspath(path),stat.st_mtime_ns,stat.st_size,waveform_bins)
    if cache_key in _CACHE:
        _report("Using cached music analysis",1.)
        return deepcopy(_CACHE[cache_key])
    from .music_features import cache_path, measure, store
    disk = cache_path(cache_key)
    try:
        cached = AudioAnalysis(path=path, **json.loads(disk.read_text(encoding="utf8")))
        if cached.features and len(cached.beat_times)==len(cached.beat_confidence):
            _report("Using cached music analysis",1.)
            return cached
    except (OSError, TypeError, ValueError):
        pass
    _report("Probing audio metadata...", 0.05)
    duration, orig_sr, channels, codec = probe_audio_file(path)
    _check_cancel()

    _report("Decoding audio locally...", 0.15)
    analysis_sr = 22050
    y, sr = _decode_to_mono_wav(path, target_sr=analysis_sr)
    if len(y) == 0:
        raise ValueError("Audio file contains no samples.")

    # Use decoded duration only if ffprobe duration was missing/invalid
    decoded_duration = float(len(y)) / float(sr)
    if duration <= 0.0:
        duration = decoded_duration
    _check_cancel()

    _report("Computing waveform peaks...", 0.35)
    waveform_peaks = _compute_waveform_peaks(y, num_bins=waveform_bins)
    _check_cancel()

    _report("Detecting beats and BPM...", 0.55)
    hop_length = 512
    # Bound the largest spectrogram, with context on both sides of each seam.
    def feature_blocks(extract):
        width = 1024*hop_length
        parts = []
        for first in range(0,len(y),width):
            _check_cancel()
            lo=max(0,first-12*hop_length)
            samples=y[lo:first+width+12*hop_length]
            data=extract(samples)
            offset=(first-lo)//hop_length
            parts.append(data[offset:offset+1024].copy())
        return np.concatenate(parts)
    onset_env = feature_blocks(lambda a:librosa.onset.onset_strength(y=a,sr=sr,hop_length=hop_length))
    tempo, beat_frames = librosa.beat.beat_track(
        onset_envelope=onset_env,
        sr=sr,
        hop_length=hop_length,
        trim=False,
    )
    bpm = float(np.atleast_1d(tempo)[0]) if np.size(tempo) > 0 else 120.0
    if not np.isfinite(bpm) or bpm < 20.0:
        bpm = 120.0

    beat_times = librosa.frames_to_time(beat_frames, sr=sr, hop_length=hop_length)
    beat_times = [float(t) for t in beat_times if 0.0 <= t <= duration]

    # Fallback evenly spaced beat grid if track is very ambient / short
    if len(beat_times) < 2 and duration > 0.5:
        interval = 60.0 / max(bpm, 40.0)
        beat_times = [float(t) for t in np.arange(0.0, duration, interval)]
    _check_cancel()

    _report("Detecting rhythmic onsets...", 0.75)
    onset_frames = librosa.onset.onset_detect(
        onset_envelope=onset_env,
        sr=sr,
        hop_length=hop_length,
        backtrack=False,
    )
    onset_times = librosa.frames_to_time(onset_frames, sr=sr, hop_length=hop_length)
    onset_times = [float(t) for t in onset_times if 0.0 <= t <= duration]
    _check_cancel()

    from scipy.signal import butter, sosfilt, find_peaks
    band=butter(4,[35,145],fs=sr,btype="bandpass",output="sos")
    envelope=feature_blocks(lambda a:librosa.feature.rms(y=sosfilt(band,a),frame_length=1536,hop_length=hop_length)[0])
    peaks, _ = find_peaks(envelope, distance=max(1, int(.24*sr/hop_length)),
                          prominence=max(.003, float(np.percentile(envelope, 95))*.27))
    bass_hits = [float(i*hop_length/sr) for i in peaks]
    threshold = max(.01, float(np.percentile(onset_env, 80)))
    strong_beats = []
    for beat in beat_times:
        i = round(beat*sr/hop_length)
        if np.max(onset_env[max(0,i-2):i+3], initial=0) >= threshold:
            strong_beats.append(beat)

    _report("Analyzing musical energy curve...", 0.90)
    rms = feature_blocks(lambda a:librosa.feature.rms(y=a,frame_length=2048,hop_length=hop_length)[0])
    rms_smooth = gaussian_filter1d(rms, sigma=max(2.0, sr / hop_length * 0.4))
    p_low = float(np.percentile(rms_smooth, 5))
    p_high = float(np.percentile(rms_smooth, 98))
    if p_high - p_low > 1e-6:
        energy_norm = np.clip((rms_smooth - p_low) / (p_high - p_low), 0.0, 1.0)
    else:
        energy_norm = np.full_like(rms_smooth, 0.5)

    energy_times_arr = librosa.frames_to_time(
        np.arange(len(energy_norm)), sr=sr, hop_length=hop_length
    )
    # Downsample energy curve to ~10 Hz max so UI & planner stay lightweight
    step = max(1, int(len(energy_norm) / max(1, int(duration * 10))))
    energy_times = [float(t) for t in energy_times_arr[::step]]
    energy_values = [float(v) for v in energy_norm[::step]]

    _report("Estimating local tempo and sections...",.94)

    result = AudioAnalysis(
        path=path,
        duration=duration,
        sample_rate=orig_sr,
        bpm=round(bpm, 2),
        beat_times=beat_times, bass_hits=bass_hits, strong_beats=strong_beats,
        onset_times=onset_times,
        energy_times=energy_times,
        energy_values=energy_values,
        waveform_peaks=waveform_peaks,
        channels=channels,
        bit_depth_or_codec=codec,
    )

    result = analyze_structure(y,sr,hop_length,onset_env,envelope,result,_check_cancel)
    _report("Measuring bands, flux and beat confidence",.97)
    measure(result,y,sr,_check_cancel)
    _check_cancel()
    store(disk,result)
    _CACHE[cache_key] = deepcopy(result)
    while len(_CACHE)>4:
        _CACHE.popitem(last=False)
    _report(f"Analyzed {len(result.beat_times)} beats and {len(result.sections)} estimated sections",1.)
    return result
