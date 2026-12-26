"""Synthetic timing, pacing, compatibility, and decoded-stream tests."""
import os
os.environ["QT_QPA_PLATFORM"]="offscreen"
import json
from pathlib import Path
import socket
import subprocess
import tempfile
import threading
from time import perf_counter
from unittest.mock import patch
from dataclasses import asdict, replace
import cv2
import numpy as np
import soundfile as sf
from synthetic import pulse_track
from src.audio_analyzer import analyze_audio, _CACHE
from src.auto_edit import generate, STYLES
from src.director import Options
from src.models import SceneClip, ExportSettings
from src.renderer import render_edit_plan
from src.video_analyzer import probe_video_file
from src import project


def clicks(path, duration=16):
    sr = 22050
    samples = np.zeros(sr*duration)
    t = np.arange(3300)/sr
    beats = np.arange(.5,duration-.25,.5)
    for i,stamp in enumerate(beats):
        pos = round(stamp*sr)
        samples[pos:pos+len(t)] = (.8 if i%4==0 else .54)*np.sin(2*np.pi*95*t)*np.exp(-23*t)
    sf.write(path,samples,sr)
    return beats


def analysis(root):
    path = str(root/"clicks.wav")
    truth = clicks(path)
    before = perf_counter()
    a = analyze_audio(path)
    elapsed = perf_counter()-before
    error = np.array([min(abs(t-b) for b in a.beat_times) for t in truth])
    print("pulse BPM",a.bpm,"recall 50ms",np.mean(error<.05),"median ms",1000*np.median(error),a.confidence)
    assert abs(a.bpm-120)<3 and np.mean(error<.05)>.9
    assert a.silence and a.silence[0][0]==0
    assert len(a.features[0])==5 and np.isfinite(a.features).all()
    assert len(a.beat_confidence)==len(a.beat_times) and max(a.beat_confidence)>.65
    assert a.sections[0]["kind"]=="Intro" and a.sections[-1]["kind"]=="Outro"
    _CACHE.clear()
    start = perf_counter()
    with patch("src.audio_analyzer._decode_to_mono_wav",side_effect=AssertionError("cache miss")):
        cached = analyze_audio(path)
    print("analysis and disk cache seconds",elapsed,perf_counter()-start)
    assert cached.beat_times==a.beat_times
    silent = str(root/"silence.wav")
    sf.write(silent,np.zeros(22050*3),22050)
    silence = analyze_audio(silent)
    assert silence.confidence["beats"]==0 and silence.silence[0][1]>=2.98
    varied = str(root/"varied.wav")
    pulse_track(varied)
    b = analyze_audio(varied)
    print("tempo",b.tempo_map,"sections",[s["kind"] for s in b.sections])
    assert max(abs(v[1]-expected) for v,expected in zip(b.tempo_map,(80,80,100,100,150,150,90,90)))<4
    assert b.rhythm_changes and any(s.get("climax") for s in b.sections)
    assert all(s["estimated"] and 0<=s["confidence"]<=1 for s in b.sections)
    return b


def decisions(a):
    clips = [SceneClip(str(i),f"scene{i}.mp4",i,0,10,30,640,360,quality_score=.01 if i==0 else .7,
                       motion_score=i/12) for i in range(12)]
    signatures = set()
    for name,style in STYLES.items():
        cfg = Options(minimum=style.minimum,maximum=style.maximum,transitions=style.transitions,
                      motion=style.motion,effects=style.effects,ramp=style.ramp,reduced=False)
        plan = generate(a,clips,name,cfg,91,{})
        assert asdict(plan)==asdict(generate(a,clips,name,cfg,91,{}))
        assert abs(plan.music_duration-a.duration)<.001
        assert all(s.clip_id!="0" and cfg.minimum-.001<=s.timeline_duration<=cfg.maximum+.001 for s in plan.segments)
        for s,n in zip(plan.segments,plan.segments[1:]):
            assert s.timeline_end==n.timeline_start and s.clip_id!=n.clip_id
            assert 0<=s.transition_duration<=.4*min(s.timeline_duration,n.timeline_duration)+.0001
        signatures.add(tuple((s.timeline_end,s.transition_to_next,s.edits.get("camera")) for s in plan.segments))
        print(name,len(plan.segments),sorted({k for s in plan.segments for k in s.beat_effects}))
    assert len(signatures)==len(STYLES)
    custom = Options(spacing=(12,8,6),custom_move="float",custom_slow=.8)
    gentle = generate(a,clips,"Custom",custom,13,{})
    rapid = generate(a,clips,"Custom",replace(custom,spacing=(2,1,1)),13,{})
    assert len(gentle.segments)<len(rapid.segments)
    gentle.segments[0].locked = True
    regen = generate(a,clips,"Action",Options(minimum=.35,maximum=2.8),72,{},gentle)
    assert regen.segments[0].timeline_end==gentle.segments[0].timeline_end
    assert regen.segments[0].clip_id==gentle.segments[0].clip_id
    assert all(s.edits.get("camera") in ("","float") for s in gentle.segments)
    opts = Options(ordered=True,minimum=.4,maximum=3)
    plan = generate(a,clips,"EDM",opts,123,{})
    assert [s.clip_id for s in plan.segments[:4]]==["1","2","3","4"]
    locked = plan.segments[2]
    locked.locked = True
    new = generate(a,clips,"EDM",opts,124,{},plan)
    saved = next(s for s in new.segments if s.locked)
    assert (saved.clip_id,saved.timeline_start,saved.timeline_end)==(locked.clip_id,locked.timeline_start,locked.timeline_end)


def fixtures(root):
    video = str(root/"scene.mp4")
    score = str(root/"master.wav")
    clicks(score,6)
    subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=size=480x270:rate=30:duration=7",
                    "-f","lavfi","-i","sine=frequency=910:sample_rate=48000:duration=7",
                    "-c:v","libx264","-preset","ultrafast","-c:a","aac",video],check=True)
    return video,score


def end_to_end(root):
    video,score = fixtures(root)
    a = analyze_audio(score)
    clips = [SceneClip(str(i),video,i,i*3,(i+1)*3,30,480,270,quality_score=.8) for i in range(2)]
    cfg = Options(minimum=.6,maximum=2,transitions=85,motion=30,ramp=100)
    mix = dict(original=75,music=60,normalize=True,duck=True,crossfade=.08,fade_in=.18,fade_out=.3)
    plan = generate(a,clips,"Action",cfg,42,mix)
    # Guarantee at least one matching video/audio time warp in this render.
    plan.segments[0].beat_effects = ["speed_ramp"]
    plan.segments[0].edits["beat_strength"] = .6
    doc = project.document([probe_video_file(video)],a,{video:clips},plan,{})
    project.write_json(root/"edit.json",doc)
    loaded = project.load(root/"edit.json")[3]
    assert loaded.mix==mix and loaded.profile=="Action"
    for key in ("mix","profile"):
        doc["plan"].pop(key)
    for key in ("features","confidence","feature_step","silence","beat_confidence"):
        doc["analysis"].pop(key)
    project.write_json(root/"v2.json",doc)
    assert not project.load(root/"v2.json")[3].mix
    path = str(root/"result.mp4")
    settings = ExportSettings(path,resolution="720p",fps=30,use_gpu=False,audio_fade_out=0)
    cancel = threading.Event()
    cancel.set()
    try:
        render_edit_plan(plan,settings,cancel_event=cancel)
        raise AssertionError("cancel ignored")
    except RuntimeError as exc:
        assert "cancel" in str(exc).lower() and not Path(path).exists()
    cancel.clear()
    def interrupt(msg,fraction):
        if fraction>=.9:
            cancel.set()
    try:
        render_edit_plan(loaded,replace(settings,is_preview=True,proxy=.5),progress_cb=interrupt,cancel_event=cancel)
        raise AssertionError("mid-render cancellation ignored")
    except RuntimeError as exc:
        assert "cancel" in str(exc).lower() and not Path(path).exists()
    start = perf_counter()
    render_edit_plan(loaded,settings,log_cb=print)
    print("render seconds",perf_counter()-start)
    streams = json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-of","json",path]))["streams"]
    assert {s["codec_type"] for s in streams}=={"audio","video"}
    assert all(abs(float(s["duration"])-6)<.05 for s in streams)
    audio_seconds = float(next(s for s in streams if s["codec_type"]=="audio")["duration"])
    print("Mixed audio duration",audio_seconds)
    assert abs(audio_seconds-6)<.002
    reader = cv2.VideoCapture(path)
    count = 0
    while True:
        ok,frame = reader.read()
        if not ok:
            break
        assert frame.std()>2
        count += 1
    reader.release()
    assert count==180
    data = np.frombuffer(subprocess.check_output(["ffmpeg","-v","error","-i",path,
                         "-ac","1","-ar","8000","-f","f32le","-"]),"<f4")
    spectrum = abs(np.fft.rfft(data[8000:40000]))
    print("audio peak",abs(data).max(),"energy at 95/910 Hz",spectrum[380],spectrum[3640])
    assert max(abs(data))<1 and spectrum[380]>12 and spectrum[3640]>12
    assert data[:240].std()<data[9000:9240].std()
    return video,score


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as directory, patch.object(socket.socket,"connect",side_effect=AssertionError("network")):
        root = Path(directory).resolve()
        decisions(analysis(root))
        end_to_end(root)
        print("PASS offline Python music analysis, profiles, timeline, compatibility, cancellation and decoded mix")
