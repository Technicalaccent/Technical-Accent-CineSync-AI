"""Decode both sides of every new overlap on two static, contrasting sources."""
from synthetic import chart,sources
from synthetic import verify
from src.cinema import TRANSITIONS
from src.models import EditPlan,EditSegment,ExportSettings
from src.renderer import render_edit_plan
from pathlib import Path
import cv2 as cv
import numpy as np
import tempfile,time


def run(root):
    _,audio=sources(root)
    clips=[]
    for i,a in enumerate([chart(),255-chart()[:,::-1]]):
        path=str(root/f"still{i}.mp4")
        out=cv.VideoWriter(path,cv.VideoWriter_fourcc(*"mp4v"),24,(640,360))
        for _ in range(48):out.write(a)
        out.release()
        clips.append(path)
    names=list(TRANSITIONS)+["cut","cut"]
    rows=[EditSegment(i,str(i),clips[i%2],0,0,2/3,i*2/3,(i+1)*2/3,
            transition_to_next=k,transition_duration=.42,section="manual")
          for i,k in enumerate(names)]
    plan=EditPlan("Wedding Cinematic",audio,len(rows)*2/3,120,rows)
    start=time.monotonic()
    path,enc=render_edit_plan(plan,ExportSettings(str(root/"test.mp4"),is_preview=True,
                     proxy=.5,apply_color_grade=False),log_cb=print)
    print(enc,time.monotonic()-start)
    verify(path,plan.music_duration,(320,180))
    movie=cv.VideoCapture(path)
    frames=[]
    while True:
        ok,a=movie.read()
        if not ok:break
        frames.append(a)
    movie.release()
    assert len(frames)==16*len(rows)
    sheet=[]
    for i,key in enumerate(names[:-1]):
        j=(i+1)*16
        delta=[cv.absdiff(frames[j+d],frames[j+8*np.sign(d)]).mean() for d in (-1,1)]
        print(key,delta)
        assert (max(delta)<4 if key=="cut" else min(delta)>4),key
        for d in range(-5,6):
            assert frames[j+d].mean()>5 or key=="black_fade",key
        thumb=cv.resize(frames[j],(160,90))
        cv.putText(thumb,key,(2,82),0,.45,(20,20,20),3)
        cv.putText(thumb,key,(2,82),0,.45,(245,245,245))
        sheet.append(thumb)
    Path(".cache").mkdir(exist_ok=True)
    cv.imwrite(".cache/transitions4.jpg",np.vstack([np.hstack(sheet[i:i+4]) for i in range(0,len(sheet),4)]))


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as d:run(Path(d))
