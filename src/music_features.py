"""Measured envelopes and heuristic confidence. No model or network dependencies."""
from dataclasses import asdict
from pathlib import Path
import hashlib
import json
import os
import tempfile

import numpy as np
from scipy.signal import windows


def cache_path(key):
    digest = hashlib.sha256(repr(("features-3", key)).encode()).hexdigest()
    return Path(__file__).resolve().parents[1]/".cache"/"analysis"/(digest+".json")


def store(path, analysis):
    """Atomic, best-effort local cache. Media paths come from the caller on read."""
    temp = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf8") as f:
            temp = Path(f.name)
            data = asdict(analysis)
            data.pop("path")
            json.dump(data, f, allow_nan=False, default=lambda x:x.item())
        os.replace(f.name, path)
        for old in sorted(path.parent.glob("*.json"), key=lambda p:p.stat().st_mtime)[:-32]:
            old.unlink(missing_ok=True)
    except (OSError, ValueError, TypeError):
        if temp is not None:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass


def measure(a, y, sr, check):
    # Non-overlapping 50 ms windows. Bound FFT workspace even for long soundtracks.
    n = round(sr*.05)
    freqs = np.fft.rfftfreq(n, 1/sr)
    taper = windows.hann(n)
    bands = [(freqs>=lo)&(freqs<hi) for lo,hi in ((30,160),(160,2500),(2500,10000))]
    rows = []
    previous = np.zeros(len(freqs))
    for start in range(0,len(y),256*n):
        check()
        block = y[start:start+256*n]
        frames = np.pad(block,(0,(-len(block))%n)).reshape(-1,n)
        rms = np.sqrt(np.mean(frames**2,axis=1))
        spectrum = np.abs(np.fft.rfft(frames*taper,axis=1))/n
        flux = np.maximum(0,np.diff(spectrum,axis=0,prepend=previous[None,:])).sum(axis=1)
        previous = spectrum[-1].copy()
        energy = [np.sqrt((spectrum[:,mask]**2).sum(axis=1)) for mask in bands]
        rows.append(np.column_stack((rms,*energy,flux)))
    data = np.concatenate(rows)
    times = np.arange(len(data))*n/sr
    a.feature_step = n/sr
    a.features = data.round(6).tolist()
    silent = data[:,0] < .00316  # -50 dBFS
    edges = np.flatnonzero(np.diff(np.r_[False,silent,False]))
    a.silence = [[round(i*n/sr,4),round(min(a.duration,j*n/sr),4)]
                 for i,j in edges.reshape(-1,2) if (j-i)*n/sr >= .34]
    scaled = np.clip(data/np.maximum(.001,np.percentile(data,95,axis=0)),0,1)
    arousal = scaled @ np.array([.44,.16,.1,.1,.2])
    arousal[silent] = 0
    for section in a.sections:
        i,j = np.searchsorted(times,[section["start"],section["end"]])
        section["intensity"] = round(float(np.mean(arousal[i:j])),4) if j>i else 0.
        section["estimated"] = True
        section["confidence"] = round(min(.75,.22+.23*section["repeated"]+
                                                .25*abs(section["energy"]-.5)),3)
    # A regular grid alone is insufficient evidence. Require a local positive spectral change.
    confidence = []
    beats = np.asarray(a.beat_times)
    for index,t in enumerate(beats):
        i = int(t*sr/n)
        nearby = scaled[max(0,i-1):i+2]
        attack = float(nearby[:,4].max(initial=0))
        regular = 0
        if 0 < index < len(beats)-1:
            regular = max(0,1-abs(2*t-beats[index-1]-beats[index+1])/.09)
        score = attack*(.68+.32*regular)
        confidence.append(round(float(score),3))
    a.beat_confidence = confidence
    a.confidence = {"beats":round(float(np.mean(confidence)),3) if confidence else 0.,
                    "sections":round(float(np.mean([s["confidence"] for s in a.sections])),3) if a.sections else 0.}
    # Refine a steady pulse by measuring many intervals, avoiding hop-size BPM quantization.
    if len(beats)>=8 and a.confidence["beats"]>.52:
        intervals = np.diff(beats)
        period = np.median(intervals)
        if np.mean(abs(intervals-period)<.05)>.85:
            stride = min(12,len(beats)-1)
            span = np.median(beats[stride:]-beats[:-stride])
            if span>0:
                a.bpm = round(float(60*stride/span),2)
    return a
