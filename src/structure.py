"""Estimates from onset intervals, spectral bands and short repeated motifs."""
from bisect import bisect_left
from dataclasses import replace
import numpy as np
from scipy.signal import find_peaks
from scipy.spatial import cKDTree


def window(values,a,b):
    return values[bisect_left(values,a):bisect_left(values,b)]


def local_grid(onsets,base,bpm,duration):
    # Prefer locally consistent attacks. Keep Librosa's grid for sparse passages.
    beats,tempo,changes = [],[],[]
    for t in np.arange(0,duration,4.):
        hi = min(duration,t+4)
        events = np.array(window(onsets,max(0,t-.75),hi+.75))
        gaps = np.diff(events)
        gaps = gaps[(gaps>.275)&(gaps<1.2)]
        local = window(base,t,hi)
        speed = bpm
        if len(gaps)>=3:
            period = float(np.median(gaps))
            regular = abs(gaps-period)<.065
            if regular.mean()>.56:
                period = float(np.median(gaps[regular]))
                speed = 60/period
                local = [float(v) for v in events if t<=v<hi]
        if tempo and abs(speed-tempo[-1][1])>max(10,tempo[-1][1]*.14):
            changes.append(float(t))
        tempo.append((float(t),round(speed,2)))
        for b in local:
            if not beats or b-beats[-1]>.24:
                beats.append(b)
    return beats or base,tempo,changes


def analyze_structure(y,sr,hop,onset_env,envelope,analysis,check):
    duration = analysis.duration
    beats,tempo,changes = local_grid(analysis.onset_times,analysis.beat_times,analysis.bpm,duration)
    rate = sr/hop
    peaks,props = find_peaks(envelope,distance=max(1,int(.18*rate)),prominence=.001)
    norm = max(.003,float(np.percentile(envelope,95)))
    bass = [(float(i/rate),float(p/norm)) for i,p in zip(peaks,props["prominences"])]
    def accent(t):
        j = round(t*rate)
        return float(np.max(onset_env[max(0,j-2):j+3],initial=0))
    scale = max(.01,float(np.percentile(onset_env,80)))
    accents = [(t,accent(t)/scale) for t in beats]
    kicks = [t for t,p in bass if p>.23 and accent(t)>.45*scale]
    snares = []
    for t in analysis.onset_times:
        part = y[int(t*sr):int((t+.095)*sr)]
        if len(part)>32 and np.std(np.diff(part))>.23*np.std(part) and accent(t)>.6*scale:
            snares.append(t)
    downbeats = []
    for i in range(0,len(beats),16):
        group = accents[i:i+16]
        if len(group)<4:
            continue
        scores = [p+float(bool(window(kicks,t-.09,t+.09))) for t,p in group]
        phase = max(range(4),key=lambda j:sum(scores[j::4]))
        downbeats.extend(t for t,_ in group[phase::4])

    features,sections = [],[]
    step = min(4.,max(1.,duration/12))
    for i,t in enumerate(np.arange(0,duration,step)):
        check()
        t = float(t)
        stop = min(t+step,duration)
        block = y[int(t*sr):int(stop*sr)]
        # Short windows bound FFT memory independently of track length.
        frames = np.pad(block,(0,(-len(block))%1024)).reshape(-1,1024)
        if not len(frames):
            frames = np.zeros((1,1024))
        spectra = np.abs(np.fft.rfft(frames*np.hanning(1024)))**2
        bands = np.add.reduceat(spectra,[0,6,12,24,48,96,160,250],axis=1)
        share = bands/(1e-10+bands.sum(axis=1,keepdims=True))
        voice = float(np.mean((share[:,2:6].sum(axis=1)>.58)&(share[:,6:].sum(axis=1)<.32)))
        contour = np.array([analysis.energy_at(t+step*j/8) for j in range(8)])
        energy = float(contour.mean())
        feat = np.r_[share.mean(axis=0),np.diff(contour),np.std(share,axis=0)]
        features.append(feat/(np.linalg.norm(feat)+1e-8))
        sections.append(dict(start=t,end=stop,energy=energy,
            voice="Vocal?" if voice>.47 and energy>.08 else "Instrumental?",
            repeated=False,kind="Quiet" if energy<.29 else "Rhythm",
            bpm=tempo[min(len(tempo)-1,int(t/4))][1]))
    tree = cKDTree(features)
    for i,section in enumerate(sections):
        distances,indices = tree.query(features[i],k=min(8,len(features)))
        section["repeated"] = any(abs(i-int(j))>=2 and dist<.24 and section["energy"]>.15
                                  for dist,j in zip(np.atleast_1d(distances),np.atleast_1d(indices)))
        if section["repeated"] and section["energy"]>.58:
            section["kind"]="Chorus?"
    candidates = []
    candidates_times = [v for v,_ in bass]
    for t,p in bass:
        if t<.85 or p<.2:
            continue
        before = analysis.energy_at(t-.8)
        after = analysis.energy_at(t+.42)
        if after>.53 and after-before>.24:
            previous = [q for _,q in bass[bisect_left(candidates_times,t-1.6):bisect_left(candidates_times,t-.1)]]
            candidates.append((p-max(previous,default=0)*.75+.5*(after-before),t))
    drops = []
    for score,t in sorted(candidates,reverse=True):
        if all(abs(t-d)>2.5 for d in drops):
            drops.append(t)
    drops.sort()
    for i,s in enumerate(sections):
        t = s["start"]
        if i==0:
            s["kind"]="Intro"
        elif i==len(sections)-1:
            s["kind"]="Outro"
        elif window(drops,t,s["end"]):
            s["kind"]="Drop"
        elif (analysis.energy_at(s["end"])-analysis.energy_at(t)>.17 or
              (i+1<len(sections) and sections[i+1]["energy"]>s["energy"]+.2 and s["energy"]>.16)):
            s["kind"]="Build"
        elif window(drops,s["end"],s["end"]+5.) and analysis.energy_at(s["end"])-analysis.energy_at(t)>.045:
            s["kind"]="Build"
    if len(sections)>2:
        peak=max(sections[1:-1],key=lambda s:s["energy"])
        if peak["energy"]>.55:
            peak["climax"]=True
    analysis.beat_times=beats
    analysis.tempo_map=tempo
    analysis.rhythm_changes=changes
    analysis.downbeats=downbeats
    analysis.kicks,analysis.snares=kicks,snares
    analysis.sections,analysis.drops=sections,drops
    analysis.bass_scores,analysis.accent_scores=bass,accents
    analysis.strong_beats=[t for t,p in accents if p>=1]
    return analysis


def tune(audio,options):
    if not options or not options.enabled:
        return audio
    return replace(audio,
        strong_beats=[t for t,p in audio.accent_scores if p>=1.75-options.beat*.015] if audio.accent_scores else audio.strong_beats,
        bass_hits=[t for t,p in audio.bass_scores if p>=.51-options.bass*.0048] if audio.bass_scores else audio.bass_hits,
        energy_values=[min(1.,max(0.,v+(options.energy-50)*.006)) for v in audio.energy_values])


def section_at(audio,t):
    if not audio.sections:
        return {}
    i = int(t/max(.001,audio.sections[0]["end"]))
    return audio.sections[min(len(audio.sections)-1,max(i,0))]
