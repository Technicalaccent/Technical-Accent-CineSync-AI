"""Locally generated visual charts and timing signals."""
import json, subprocess
import cv2
import numpy as np
import soundfile as sf


def chart():
    h,w = 360,640
    a = np.zeros((h,w,3),np.uint8)
    for i in range(h):
        a[i] = (158-i//5, 96+i//4, 35+i//2)
    cv2.circle(a,(423,120),60,(154,231,255),-1,cv2.LINE_AA)
    for i in range(16):
        x = i*44
        top = int(172+38*np.sin(i*1.8))
        cv2.rectangle(a,(x,top),(x+40,280),(95,68,45),-1)
        for y in range(top+8,270,14):
            for j in (6,18,30):
                cv2.rectangle(a,(x+j,y),(x+j+4,y+5),(136,197,239),-1)
    cv2.rectangle(a,(0,270),(640,360),(61,46,40),-1)
    for i in range(-10,11):
        cv2.line(a,(320+i*16,270),(320+i*70,360),(116,103,85),1,cv2.LINE_AA)
    for y in (274,283,300,330):
        cv2.line(a,(0,y),(640,y),(116,103,85),1)
    for x in (78,562):
        cv2.line(a,(x,58),(x,350),(42,33,22),9)
        cv2.circle(a,(x,58),17,(173,249,255),-1,cv2.LINE_AA)
    cv2.rectangle(a,(265,108),(375,263),(59,61,218),-1)
    cv2.circle(a,(320,161),32,(215,242,255),3,cv2.LINE_AA)
    cv2.putText(a,"02",(294,174),0,1.3,(230,245,255),2,cv2.LINE_AA)
    cv2.putText(a,"STUDIO",(278,233),0,.72,(230,245,255),2,cv2.LINE_AA)
    return a


def sources(root):
    video = str(root/'scene.mp4')
    audio = str(root/'pulse.wav')
    writer = cv2.VideoWriter(video, cv2.VideoWriter_fourcc(*"mp4v"),24,(640,360))
    a = chart()
    for i in range(96):
        frame = a.copy()
        cv2.circle(frame,(100+i*5,310),10,(49,187,254),-1,cv2.LINE_AA)
        writer.write(frame)
    writer.release()
    t = np.arange(48000*24)/48000
    sf.write(audio, .14*np.sin(2*np.pi*75*t)*np.exp(-22*(t%.5)),48000)
    return video,audio


def verify(path, seconds, dims):
    data = json.loads(subprocess.check_output(["ffprobe","-v","error","-show_entries",
        "stream=width,height,duration,nb_frames","-of","json",path]))["streams"]
    print(data)
    assert len(data)==2 and all(abs(float(s["duration"])-seconds)<.002 for s in data)
    assert (data[0]["width"],data[0]["height"]) == dims


def pulse_track(path):
    sr=22050
    t=np.arange(32*sr)/sr
    rng=np.random.default_rng(74)
    signal=np.zeros_like(t)
    for j,bpm in enumerate((80,100,150,90)):
        for i,stamp in enumerate(np.arange(j*8,(j+1)*8,60/bpm)):
            start=round(stamp*sr)
            dt=t[:int(sr*.245)]
            gain=[.065,.105+.024*i,.82,.09][j]
            noise=rng.normal(0,.17,len(dt)) if i%2 else 0
            hit=np.sin(2*np.pi*(69+13*np.exp(-dt*22))*dt)+noise
            signal[start:start+len(dt)]+=gain*(1 if i%4==0 else .79)*hit*np.exp(-13*dt)
    sf.write(path,signal,sr)
