"""Offline scene review and optional, undoable Studio actions."""
from copy import deepcopy
from pathlib import Path
from PySide6.QtCore import Qt,QSize
from PySide6.QtGui import QPixmap,QIcon,QPainter,QColor
from PySide6.QtWidgets import (QScrollArea,QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,
    QCheckBox,QLabel,QListWidget,QListWidgetItem,QPushButton,QComboBox,QProgressBar)
from .. import smart,timeline
from ..cinema import node,validate
from .library import number,choice


class SmartPanel(QScrollArea):
    def __init__(self,st):
        super().__init__()
        self.st,self.w=st,st.w
        self.folder=st.root/"smart-scenes"
        self.setWidgetResizable(True)
        body=QWidget()
        self.setWidget(body)
        box=QVBoxLayout(body)
        def actions(*pairs):
            row=QHBoxLayout()
            box.addLayout(row)
            for name,fn in pairs:
                button=QPushButton(name)
                button.clicked.connect(lambda _,f=fn:st.guard(f))
                row.addWidget(button)
        def form():
            f=QFormLayout()
            f.setRowWrapPolicy(QFormLayout.WrapLongRows)
            box.addLayout(f)
            return f
        actions(("Analyze media",self.analyze),("Cancel",self.w._on_cancel))
        self.progress=QProgressBar()
        box.addWidget(self.progress)
        f=form()
        self.threshold=number(f,"Cut threshold ↓ more cuts",27,5,90)
        self.minimum=number(f,"Minimum scene (s)",.6,.25,30,.05)
        self.detail=number(f,"Sharpness weight",.35,0,.9,.05)
        self.enabled=QCheckBox("Smart selection in AI Auto Edit")
        f.addRow(self.enabled)
        self.weight=number(f,"Style influence",1,.1,3,.1)
        self.floor=number(f,"Quality floor",st.auto.quality.value(),0,1,.01)
        self.floor.valueChanged.connect(st.auto.quality.setValue)
        st.auto.quality.valueChanged.connect(self.floor.setValue)
        self.rows=QListWidget()
        self.rows.setMinimumHeight(156)
        self.rows.setIconSize(QSize(74,48))
        self.rows.currentRowChanged.connect(self.show_scene)
        box.addWidget(self.rows)
        self.picture=QLabel()
        self.picture.setAlignment(Qt.AlignCenter)
        self.stats=QLabel()
        self.stats.setWordWrap(True)
        box.addWidget(self.picture)
        box.addWidget(self.stats)
        # Per-scene values live in SceneClip.analysis, separate from global settings.
        f=form()
        self.local={}
        self.local["review"]=choice(f,"Selection",["Auto","Include","Exclude"],"Auto")
        self.local["mode"]=choice(f,"Subject",["Group","Primary","Center","Manual"],"Group")
        for key,title,value,minimum,maximum in [
            ("response","Tracking response",.6,.05,1),("margin","Safe margin",.08,0,.5),
            ("x","Manual X",.5,0,1),("y","Manual Y",.5,0,1)]:
            self.local[key]=number(f,title,value,minimum,maximum,.01)
        self.aspect=choice(f,"Output shape",["16:9","9:16","1:1","4:5"],self.w._aspect_combo.currentText())
        self.aspect.currentTextChanged.connect(self.w._aspect_combo.setCurrentText)
        self.w._aspect_combo.currentTextChanged.connect(self.aspect.setCurrentText)
        self.aspect.currentTextChanged.connect(self.preview)
        for field in self.local.values():
            signal=field.currentTextChanged if isinstance(field,QComboBox) else field.valueChanged
            signal.connect(self.adjust)
        self.detail.valueChanged.connect(self.rescore)
        actions(("Apply crop to shot",self.apply_crop))
        actions(("Build scene timeline",self.assemble))
        actions(("Recommend for shot",self.recommend))
        self.picks=QComboBox()
        box.addWidget(self.picks)
        actions(("Apply suggestion",self.apply))
        actions(("Clear analysis cache",self.clear))
        self.clips=[]
        self.stats.setText("Analyze imported video. Yellow shows faces, teal shows the crop.")

    def showEvent(self,event):
        super().showEvent(event)
        self.refresh()

    def analyze(self):
        videos=list(self.w._video_infos)
        if not videos:raise ValueError("Import videos first.")
        args=(videos,self.folder,self.threshold.value(),self.minimum.value())
        def work(progress_cb,log_cb,cancel_event):
            return smart.scan(*args,cancel_event,progress_cb)
        def done(result):
            for path,clips in result.items():
                old=self.w._scene_cache.get(path,[])
                prior={(c.start_time,c.end_time):c for c in old}
                for c in clips:
                    before=prior.get((c.start_time,c.end_time))
                    if before:
                        for key in ("review","framing"):
                            if key in before.analysis:c.analysis[key]=before.analysis[key]
                # Avoid reassigning notes and existing edit references to new boundaries.
                used=set(self.w._music.notes)
                if self.st.t._plan:used.update(s.clip_id for s in self.st.t._plan.segments)
                for c in old:
                    if c.clip_id in used and not any(n.clip_id==c.clip_id and
                            (n.start_time,n.end_time)==(c.start_time,c.end_time) for n in clips):
                        raise ValueError("Scene boundaries changed for a used shot. Analyze with these settings in a new project.")
            self.w._scene_cache.update(result)
            self.st.revision+=1
            self.refresh()
            self.st.dirty=True
            self.w._set_status(f"Analyzed {len(self.clips)} scenes. {smart.detector().status}",1.)
        if self.w._is_busy():return
        self.progress.setValue(0)
        self.w._start_worker(work,lambda result:self.st.guard(lambda:done(result)))
        self.w._worker.progress.connect(self.report)

    def report(self,message,fraction):
        self.progress.setValue(round(100*fraction))

    def clear(self):
        def work(progress_cb,log_cb,cancel_event):
            return smart.clear(self.folder,cancel_event)
        def done(n):
            self.refresh()
            self.w._set_status(f"Removed {n} cache files. Project measurements retained.")
        self.w._start_worker(work,done)

    def refresh(self):
        self.clips=[c for c in self.st.scenes() if c.analysis]
        smart.duplicates(self.clips)
        self.rows.clear()
        for c in self.clips:
            item=QListWidgetItem(self.rows)
            if c.thumbnail_path:item.setIcon(QIcon(c.thumbnail_path))
        self.rescore()
        self.rows.setCurrentRow(0)

    def current(self):
        i=self.rows.currentRow()
        return self.clips[i] if 0<=i<len(self.clips) else None

    def rescore(self,*args):
        for i,c in enumerate(self.clips):
            c.quality_score=smart.quality(c,self.detail.value())
            c.track=smart.tracking(c,**c.analysis.get("framing",{}))
            self.rows.item(i).setText(f"{c.quality_score:.2f}  {Path(c.source_path).name}\n"
                                      f"{c.start_time:.2f} – {c.end_time:.2f} s   {c.analysis.get('review','Auto')}")
        self.preview()

    def show_scene(self,*args):
        c=self.current()
        if not c:
            self.picture.clear()
            self.stats.setText("Analyze imported video. Yellow shows faces, teal shows the crop.")
            return
        data=dict(mode="Group",response=.6,margin=.08,x=.5,y=.5,review=c.analysis.get("review","Auto"))
        data.update(c.analysis.get("framing",{}))
        for k,f in self.local.items():
            f.blockSignals(True)
            if isinstance(f,QComboBox):f.setCurrentText(data[k])
            else:f.setValue(data[k])
            f.blockSignals(False)
        self.preview()

    def adjust(self,*args):
        c=self.current()
        if not c:return
        c.analysis["review"]=self.local["review"].currentText()
        c.analysis["framing"]={k:f.currentText() if k=="mode" else f.value()
                               for k,f in self.local.items() if k!="review"}
        self.st.dirty=True
        self.st.revision+=1
        c.track=smart.tracking(c,**c.analysis["framing"])
        item=self.rows.currentItem()
        item.setText(item.text().rsplit("   ",1)[0]+"   "+c.analysis["review"])
        self.preview()

    def preview(self,*args):
        c=self.current()
        if not c:return
        d=c.analysis
        a,b=map(int,self.aspect.currentText().split(":"))
        rect=smart.crop_rect(c.track,c.source_width/c.source_height,a/b,d["middle"])
        warnings=d["warnings"]+(["Likely duplicate"] if d.get("duplicate") else [])
        self.stats.setText(f"{c.source_width}×{c.source_height} · {c.source_fps:g} fps · Quality {c.quality_score:.2f}\n"
            f"Sharpness {c.sharpness:.2f} · Light {c.brightness:.2f} · Contrast {d['contrast']:.2f} · Exposure {d['exposure']:.2f}\n"
            f"Motion {c.motion_score:.2f} · Stability {d['stability']:.2f} · Face visibility {d['visibility']:.0%} · Travel {d['travel']:.2f}\n"
            +("Teal crop · Yellow faces" if rect else "Wide group · fit with blurred fill")+"\n"+", ".join(warnings))
        for k in ("x","y"):self.local[k].setEnabled(self.local["mode"].currentText()=="Manual")
        pix=QPixmap(c.thumbnail_path or "")
        if pix.isNull():
            self.picture.setText("Analyze again to restore thumbnails.")
            return
        w,h=pix.width(),pix.height()
        painter=QPainter(pix)
        painter.setPen(QColor("#ffcb50"))
        row=min(d["samples"],key=lambda r:abs(r["time"]-d["middle"]))
        for l,t,r,bottom in row["faces"]:
            painter.drawRect(int(l*w),int(t*h),int((r-l)*w),int((bottom-t)*h))
        if rect:
            x,y,r,s=rect
            painter.setPen(QColor("#37ffe4"))
            painter.drawRect(int(x*w),int(y*h),int(r*w)-1,int(s*h)-1)
        painter.end()
        self.picture.setPixmap(pix.scaled(290,185,Qt.KeepAspectRatio,Qt.SmoothTransformation))

    def assemble(self):
        if self.st.t._plan:raise ValueError("Start a new timeline to keep your current edits intact.")
        if any(not all(c.analysis for c in self.w._scene_cache.get(v.path,[])) or not self.w._scene_cache.get(v.path) for v in self.w._video_infos):raise ValueError("Analyze all imported video first.")
        if not self.w._audio_analysis or not self.clips:raise ValueError("Analyze video and import music first.")
        clips=[c for c in self.clips if c.analysis.get("review")!="Exclude"]
        if not clips:raise ValueError("Include at least one scene.")
        self.st.commit(timeline.manual(self.w._audio_analysis,clips,"Wedding Cinematic",self.w._music.notes))

    def selected(self):
        s=self.st.selected()
        c=next((c for c in self.clips if c.clip_id==s.clip_id),None)
        if not c:raise ValueError("Analyze the selected shot first.")
        if s.locked or s.pinned or self.st.t._plan.track_flags.get("V1",{}).get("lock"):
            raise ValueError("Unlock the selected shot and track first.")
        return c,s

    def apply_crop(self):
        c,s=self.selected()
        if c is not self.current():raise ValueError("Select the same scene in the list and timeline.")
        plan=deepcopy(self.st.t._plan)
        row=plan.segments[s.index]
        row.track=deepcopy(c.track)
        row.source_ratio=c.source_width/c.source_height
        row.user_edited=plan.edited=True
        self.st.commit(plan)

    def recommend(self):
        c,s=self.selected()
        self.picks.clear()
        for kind,key in smart.suggestions(c,s):
            if kind=="cut" and s.index+1==len(self.st.t._plan.segments):continue
            self.picks.addItem(kind+" / "+key,(kind,key))

    def apply(self):
        c,s=self.selected()
        pick=self.picks.currentData()
        if not pick or tuple(pick) not in smart.suggestions(c,s):raise ValueError("Request suggestions for this shot first.")
        kind,key=pick
        if kind=="cut":
            self.st.edit("effect","transition-"+key,[s.index])
            return
        edits=deepcopy(s.edits)
        if kind=="time":
            if "velocity" in edits:raise ValueError("Clear the existing velocity map first.")
            edits["velocity"]={"mode":key,"ease":"Smoothstep"}
        else:
            n=node(kind+"/"+key,strength=.45)
            if key=="Impact shake":
                at=(s.bass_hits or s.strong_beats)[0]-s.timeline_start
                n.update(duration=.36,start=max(0,at-.18))
            stack=edits.setdefault("stack",[])
            if any(x["id"]==n["id"] for x in stack):raise ValueError("Already in the stack.")
            stack.append(n)
            validate(stack)
        self.st.edit("settings",edits,[s.index])
