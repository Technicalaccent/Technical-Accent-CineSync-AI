"""Enhancement workspace. Only snapshots of widget values cross into workers."""
from copy import deepcopy
from dataclasses import asdict,replace
from pathlib import Path
import tempfile
import time
from PySide6.QtCore import Qt,QTimer
from PySide6.QtWidgets import (QWidget,QScrollArea,QVBoxLayout,QHBoxLayout,QFormLayout,QLabel,
    QCheckBox,QPushButton,QComboBox,QListWidget,QFileDialog,QMessageBox,QProgressBar,QListWidgetItem)
from .library import choice,number
from ..enhance import Settings,PRESETS,layout,model_slots,enhance
from ..enhance_models import Registry,SLOTS,targets
from ..enhance_batch import Batch,Job,compare
from ..models import SceneClip
from ..renderer import render_edit_plan
from ..video_analyzer import probe_video_file
from .. import timeline


class EnhancePanel(QScrollArea):
    def __init__(self,st):
        super().__init__()
        self.st,self.w=st,st.w
        self.registry=Registry(st.root)
        self.batch=Batch(self.registry,st.root/"enhanced")
        self.last=None
        self.sources=[]
        self.setWidgetResizable(True)
        body=QWidget()
        self.setWidget(body)
        self.box=QVBoxLayout(body)
        self.actions(("Import video",self.choose),("Use shot",self.shot))
        self.input=QComboBox()
        self.input.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.box.addWidget(self.input)
        self.info=self.label("")
        self.form=QFormLayout()
        self.form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.box.addLayout(self.form)
        self.preset=choice(self.form,"Preset",list(PRESETS),"Custom")
        self.controls={}
        defaults=asdict(Settings())
        for key,title,items in [
            ("size","Output",["Original","720p","1080p","1440p","4K","2x","4x","Custom"]),
            ("rate","FPS",["Source","48","50","60","2x","4x","Custom"]),
            ("slow","Duration ×",["1","2","4"]),
            ("interpolation","Interpolation",["Off","FFmpeg motion","RIFE midpoint"]),
            ("quality","Motion quality",["Balanced","Fine"]),
            ("upscale","AI scaler",["Off",*list(SLOTS)[:3]]),
            ("device","Processing",["Automatic","CPU","NVIDIA preferred"])]:
            self.controls[key]=choice(self.form,title,items,defaults[key])
        for key,title,lo,hi,step in [
            ("width","Custom width",64,8192,2),("height","Custom height",64,8192,2),
            ("fps","Custom fps",1,240,.001),("strength","AI blend %",0,100,1),
            ("spatial","Spatial denoise",0,100,1),("temporal","Temporal denoise",0,100,1),
            ("block","Deblock",0,100,1),("band","Deband",0,100,1),
            ("sharp","Sharpen",0,100,1),("detail","Local detail",0,100,1),
            ("exposure","Lift shadows",0,100,1),("contrast","Contrast",-100,100,1),
            ("color","Saturation",-100,100,1),("face","GFPGAN blend %",0,70,1),
            ("tile","Tile px · 0 auto",0,1024,32),("threads","Worker threads",1,32,1)]:
            self.controls[key]=number(self.form,title,defaults[key],lo,hi,step)
        for key,label in [("deinterlace","Deinterlace"),("flicker","Reduce flicker"),
                          ("stabilize","Stabilize"),("half","Request FP16 on compatible DNN CUDA")]:
            field=QCheckBox(label)
            self.form.addRow(field)
            self.controls[key]=field
        self.label("Face recovery is off at zero. Generative restoration can change identity details. Review motion for flicker.")
        self.seconds=number(self.form,"Test length (s)",2,.25,10,.25)
        self.split=QCheckBox("Split test · original left / result right")
        self.split.setChecked(True)
        self.box.addWidget(self.split)
        self.actions(("Test segment",self.test),("Export file",self.export))
        self.actions(("Render and enhance project",self.project))
        self.actions(("Use result on timeline",self.apply_result))
        self.progress=QProgressBar()
        self.box.addWidget(self.progress)
        self.actions(("Cancel current task",self.w._on_cancel))
        self.label("BATCH · snapshots of current settings")
        self.list=QListWidget()
        self.list.setMinimumHeight(115)
        self.box.addWidget(self.list)
        self.actions(("Queue source",self.enqueue),("Queue files",self.enqueue_many))
        self.actions(("Run / retry",self.run),("Remove",self.remove))
        self.pause=QCheckBox("Pause after current job")
        self.pause.toggled.connect(lambda on:self.batch.pause.set() if on else self.batch.pause.clear())
        self.box.addWidget(self.pause)
        self.label("LOCAL MODELS · PyTorch / ONNX")
        self.slots=QComboBox()
        self.slots.addItems(list(SLOTS))
        self.box.addWidget(self.slots)
        self.model_text=self.label("")
        self.model_text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.actions(("Register folder",self.register),("Unregister",self.unregister))
        self.slots.currentTextChanged.connect(self.models)
        self.label("Only register trusted, self-contained ONNX files. Removing a registration keeps your original file.")
        self.preset.activated.connect(self.load_preset)
        self.input.currentIndexChanged.connect(self.update_info)
        import cv2 as cv
        self.cuda_half=getattr(cv.dnn,"DNN_TARGET_CUDA_FP16",None) in targets() if hasattr(cv,"dnn") else False
        self.changing=False
        for field in self.controls.values():
            signal=field.currentIndexChanged if isinstance(field,QComboBox) else field.toggled if isinstance(field,QCheckBox) else field.valueChanged
            signal.connect(self.changed)
        self.update_info()
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.populate)
        self.timer.setInterval(650)
        self.models()

    def actions(self,*pairs):
        row=QHBoxLayout()
        self.box.addLayout(row)
        for label,fn in pairs:
            b=QPushButton(label)
            b.clicked.connect(lambda _,f=fn:self.st.guard(f))
            row.addWidget(b)

    def label(self,text):
        l=QLabel(text)
        l.setTextFormat(Qt.PlainText)
        l.setWordWrap(True)
        self.box.addWidget(l)
        return l

    def showEvent(self,event):
        super().showEvent(event)
        self.refresh()
        self.models()
        self.populate()

    def settings(self):
        data={}
        for key,f in self.controls.items():
            if isinstance(f,QComboBox):data[key]=int(f.currentText()) if key=="slow" else f.currentText()
            elif isinstance(f,QCheckBox):data[key]=f.isChecked()
            else:data[key]=f.value() if key=="fps" else int(f.value())
        return Settings(**data)

    def restore(self,data):
        self.changing=True
        try:
            for key,value in {**asdict(Settings()),**data}.items():
                field=self.controls.get(key)
                if isinstance(field,QComboBox):field.setCurrentText(str(value))
                elif isinstance(field,QCheckBox):field.setChecked(bool(value))
                elif field is not None:field.setValue(float(value))
        finally:self.changing=False
        self.update_info()

    def changed(self,*args):
        if self.changing:return
        self.preset.setCurrentText("Custom")
        self.st.dirty=True
        self.update_info()

    def load_preset(self,*args):
        self.restore(PRESETS[self.preset.currentText()])
        self.st.dirty=True

    def refresh(self):
        old=self.input.currentText()
        self.sources=[(v,0.,v.duration) for v in self.w._video_infos]
        self.input.blockSignals(True)
        self.input.clear()
        for v,_,_ in self.sources:self.input.addItem(Path(v.path).name)
        self.input.setCurrentText(old)
        self.input.blockSignals(False)
        self.update_info()

    def shot(self):
        s=self.st.selected()
        v=next((v for v in self.w._video_infos if v.path==s.source_path),None)
        if not v or s.gap:raise ValueError("Select a source-backed V1 shot.")
        self.sources.append((v,s.source_start,s.source_duration))
        self.input.addItem(f"Shot {s.index+1} · raw source range")
        self.input.setCurrentIndex(len(self.sources)-1)

    def update_info(self,*args):
        c=self.settings()
        for key in ("width","height"):self.controls[key].setEnabled(c.size=="Custom")
        self.controls["fps"].setEnabled(c.rate=="Custom")
        self.controls["quality"].setEnabled(c.interpolation!="Off")
        for key in ("strength","tile"):self.controls[key].setEnabled(c.upscale!="Off")
        self.controls["half"].setEnabled(bool(model_slots(c)) and c.device!="CPU" and self.cuda_half)
        i=self.input.currentIndex()
        if not 0<=i<len(self.sources):
            self.info.setText("Import video or select a V1 shot.")
            return
        v,start,duration=self.sources[i]
        try:w,h,fps=layout(v,c)
        except ValueError as exc:
            self.info.setText(str(exc))
            return
        mib=(w*h*fps*.14+192000)*duration*c.slow/8/1048576
        self.info.setText(f"{v.width}×{v.height} · {v.fps:g} fps · {duration:.2f}s at {start:.2f}s\n"
                          f"→ {w}×{h} · {fps:g} fps · {duration*c.slow:.2f}s · ~{mib:.1f} MiB estimate")

    def choose(self):
        files=QFileDialog.getOpenFileNames(self,"Import videos","","Video (*.mp4 *.mkv *.mov *.webm *.avi *.m4v)")[0]
        if files:self.st.bin.ingest(files)

    @staticmethod
    def available(row):
        if not row or not Path(row["path"]).is_file():
            return False
        if row.get("backend")=="torch":
            from ..learned import ROOT
            from importlib.util import find_spec
            packages=[("torch81","torch")]
            if row["version"].startswith("GFPGAN"):
                packages.extend([("face71","gfpgan"),("face71","basicsr"),("torch81","torchvision"),("aux71","PIL")])
            return all((ROOT/folder/name/"__init__.py").exists() or find_spec(name) for folder,name in packages)
        return True

    def allowed(self):
        if self.w._is_busy():raise ValueError("Wait for the current worker or cancel it.")
        c=self.settings()
        entries=self.registry.entries()
        missing=[k for k in model_slots(c) if not self.available(entries.get(k))]
        if missing:raise ValueError("See MODEL_INSTALLATION.md to register "+", ".join(missing)+" or disable the model.")
        if c.face and QMessageBox.question(self,"Face restoration","Generated details can change facial appearance. Proceed?")!=QMessageBox.Yes:
            raise ValueError("Face restoration cancelled.")
        return c

    def start(self,work,done):
        if self.w._is_busy():raise ValueError("Another task is running.")
        self.progress.setValue(0)
        self.w._start_worker(work,lambda result:self.st.guard(lambda:done(result)))
        self.w._worker.progress.connect(self.report)

    def report(self,msg,fraction):
        self.progress.setValue(round(100*fraction))

    def source(self):
        if self.input.currentIndex()<0:raise ValueError("Select a video first.")
        return self.sources[self.input.currentIndex()]

    def destination(self,name):
        path=QFileDialog.getSaveFileName(self,"New enhanced MP4",name+".mp4","MP4 (*.mp4)")[0]
        if path and not path.lower().endswith(".mp4"):path+=".mp4"
        return path

    def process(self,job,comparison=False):
        def work(progress_cb,log_cb,cancel_event):
            result=enhance(job.source,job.output,job.settings,self.registry,self.batch.cache,
                           progress_cb,log_cb,cancel_event,job.start,job.length)
            if comparison:
                path=Path(result).with_name(f"preview_{time.time_ns()}.mp4")
                try:return compare(job,path,cancel_event,log_cb)
                finally:Path(result).unlink(missing_ok=True)
            return result
        return work

    def test(self):
        v,t,d=self.source()
        c=self.allowed()
        path=str(Path(self.w._preview_dir)/f"preview_{time.time_ns()}.mp4")
        job=Job(v.path,path,c,t,min(d,self.seconds.value()))
        def done(result):
            self.w._owned_previews.add(result)
            self.st.offset=0
            self.w._preview_dirty=True
            self.st.p.load_video(result,auto_play=True)
            self.w._set_status("Enhancement test · "+Path(result).name,1)
        self.start(self.process(job,self.split.isChecked()),done)

    def finished(self,result):
        self.last=result
        self.w._last_export_path=result
        self.w._set_status("Verified enhanced file · "+result,1)

    def export(self):
        v,t,d=self.source()
        c=self.allowed()
        path=self.destination(Path(v.path).stem+"-enhanced")
        if path:self.start(self.process(Job(v.path,path,c,t,d)),self.finished)

    def project(self):
        if not self.w._edit_plan:raise ValueError("Build a timeline first.")
        plan=deepcopy(self.w._edit_plan)
        issues=timeline.problems(plan,self.st.scenes())
        if issues:raise ValueError(issues[0])
        c=self.allowed()
        path=self.destination("project-enhanced")
        if not path:return
        if Path(path).exists():raise ValueError("Choose a new output file.")
        cfg=self.st.config(path,**self.st.settings)
        def work(progress_cb,log_cb,cancel_event):
            with tempfile.TemporaryDirectory() as folder:
                base=replace(cfg,output_path=str(Path(folder)/"render.mp4"))
                source,_=render_edit_plan(plan,base,lambda m,f:progress_cb(m,.5*f),log_cb,cancel_event)
                return enhance(source,path,c,self.registry,self.batch.cache,lambda m,f:progress_cb(m,.5+.5*f),log_cb,cancel_event)
        self.start(work,self.finished)

    def apply_result(self):
        path=self.last
        i=self.list.currentRow()
        if 0<=i<len(self.batch.jobs) and self.batch.jobs[i].state=="Complete":path=self.batch.jobs[i].output
        if not path:raise ValueError("Export an enhanced file first.")
        plan=self.w._edit_plan
        if plan:
            s=self.st.selected()
            if s.locked or s.pinned or plan.track_flags.get("V1",{}).get("lock"):
                raise ValueError("Unlock the destination shot first.")
            message=f"Replace shot {s.index+1} with {Path(path).name}, retaining its slot and effects?"
        elif self.w._audio_analysis:
            message=f"Build a rough cut from {Path(path).name}?"
        else:raise ValueError("Import music before building a timeline.")
        if QMessageBox.question(self,"Use enhanced media",message)!=QMessageBox.Yes:return
        def work(progress_cb,log_cb,cancel_event):
            return probe_video_file(path)
        def done(v):
            if self.w._edit_plan is not plan:raise ValueError("Timeline changed. Select again.")
            from hashlib import sha256
            scene=SceneClip("enh-"+sha256(v.path.encode()).hexdigest()[:16],v.path,0,0,v.duration,v.fps,v.width,v.height)
            if plan:
                if v.duration+.045<s.timeline_duration*s.speed_factor:raise ValueError("Enhanced media is too short for this shot.")
                result=deepcopy(plan)
                shot=result.segments[s.index]
                shot.source_path,shot.clip_id,shot.source_start=v.path,scene.clip_id,0.
                shot.scene_index=0
                shot.source_duration=s.timeline_duration*s.speed_factor
                shot.source_ratio=v.width/v.height
                shot.track=[]
                shot.gap=False
                shot.user_edited=result.edited=True
            else:result=timeline.manual(self.w._audio_analysis,[scene],"Wedding Cinematic",{})
            if not any(x.path==v.path for x in self.w._video_infos):self.w._video_infos.append(v)
            rows=self.w._scene_cache.setdefault(v.path,[])
            if not any(x.clip_id==scene.clip_id for x in rows):rows.append(scene)
            self.st.commit(result)
        self.start(work,done)

    def enqueue(self):
        v,t,d=self.source()
        c=self.allowed()
        path=self.destination(Path(v.path).stem+"-enhanced")
        if path:self.batch.add(Job(v.path,path,c,t,d))
        self.populate()

    def enqueue_many(self):
        c=self.allowed()
        files=QFileDialog.getOpenFileNames(self,"Queue videos","","Video (*.mp4 *.mkv *.mov *.avi *.webm *.m4v)")[0]
        if not files:return
        folder=QFileDialog.getExistingDirectory(self,"Output directory")
        if not folder:return
        for file in files:
            path=Path(folder)/(Path(file).stem+"-enhanced.mp4")
            n=1
            while path.exists() or any(Path(j.output)==path for j in self.batch.jobs):
                n+=1
                path=Path(folder)/(Path(file).stem+f"-enhanced-{n}.mp4")
            self.batch.add(Job(file,str(path),c))
        self.populate()

    def populate(self):
        index=self.list.currentRow()
        self.list.clear()
        for job in self.batch.jobs:
            item=QListWidgetItem(f"{job.state} · {Path(job.output).name}",self.list)
            item.setToolTip(job.output+"\n"+str(job.settings))
        self.list.setCurrentRow(index)
        if not self.w._is_busy():self.timer.stop()

    def remove(self):
        if self.w._is_busy():raise ValueError("Wait for batch processing to finish.")
        i=self.list.currentRow()
        if i>=0:self.batch.jobs.pop(i)
        self.populate()

    def run(self):
        if not any(j.state!="Complete" for j in self.batch.jobs):raise ValueError("No pending jobs.")
        def done(results):
            self.populate()
            if results:self.last=results[-1]
            failed=sum(j.state=="Failed" for j in self.batch.jobs)
            self.w._set_status(f"Batch · {len(results)} verified · {failed} failed · see activity log")
        self.start(self.batch.run,done)
        self.timer.start()

    def models(self,*args):
        slot=self.slots.currentText()
        entries=self.registry.entries()
        row=entries.get(slot)
        for key in ("interpolation","upscale"):
            combo=self.controls[key]
            for index in range(combo.count()):
                label=combo.itemText(index)
                if label in SLOTS:
                    item=combo.model().item(index)
                    ready=self.available(entries.get(label))
                    item.setEnabled(ready)
                    item.setToolTip(label if ready else "See MODEL_INSTALLATION.md")

        for i,name in enumerate(PRESETS):
            missing=[k for k in model_slots(Settings(**PRESETS[name])) if not self.available(entries.get(k))]
            item=self.preset.model().item(i)
            item.setEnabled(not missing)
            item.setToolTip("Requires "+", ".join(missing) if missing else name)
        if not row:
            self.model_text.setText("No local model registered. See MODEL_INSTALLATION.md for the folder format.")
        else:
            status="Registered" if self.available(row) else "Missing file or runtime. See MODEL_INSTALLATION.md"
            self.model_text.setText(f"{status} · {row.get('backend','ONNX')} · {row['version']} · {row['size']/1048576:.1f} MiB\n"
                f"{row['path']}\nLicense supplied by user · {row['license']}\nSHA-256 {row['sha256']}")

    def register(self):
        folder=QFileDialog.getExistingDirectory(self,"Trusted folder containing model.onnx and model.json")
        if not folder:return
        def done(slot):
            self.slots.setCurrentText(slot)
            self.models()
            self.w._set_status("Registered · CPU tensor check passed · "+slot,1)
        self.start(lambda progress_cb,log_cb,cancel_event:self.registry.import_folder(folder,cancel_event),done)

    def unregister(self):
        if self.w._is_busy():raise ValueError("Wait for current processing to stop.")
        self.registry.remove(self.slots.currentText())
        self.models()

