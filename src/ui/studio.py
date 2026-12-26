"""Studio commands. Render jobs operate on snapshots of the displayed plan."""
from pathlib import Path
from .. import __app_name__
from copy import deepcopy
import json,time
from PySide6.QtWidgets import *
from PySide6.QtCore import Qt,QTimer
from PySide6.QtGui import QShortcut,QFont,QActionGroup
from .. import project,timeline
from ..models import ExportSettings
from ..structure import tune
from ..output import prune,local
from ..renderer import render_edit_plan
from .library import Library,inspector,panel,choice,number


class Studio:
    def __init__(self,w):
        self.w=w
        self.t=w._timeline_widget
        self.p=w._preview_widget
        self.root=Path(w._cache_dir)
        self.cache=self.root/"shots"
        self.recovery=self.root/"recovery.amvs.json"
        self.prefpath=self.root/"studio.json"
        try:self.prefs=json.loads(self.prefpath.read_text(encoding="utf8"))
        except (ValueError,OSError):self.prefs={}
        self.path=None
        self.dirty=False
        self.history=[]
        self.future=[]
        self.clipboard=None
        from ..jobs import Monitor
        self.monitor=Monitor()
        self.queue=[]
        self.revision=0
        self.proxy_size=""
        self.auto_proxy=QTimer(w)
        self.auto_proxy.setSingleShot(True)
        self.auto_proxy.timeout.connect(self.proxy_after_edit)
        self.offset=0
        self.proxy=1.
        self.mode="Semi-auto"
        self.settings=dict(codec="h264",fps=30,bitrate=0,crf_or_cq=21,audio_kbps=192)
        self.audio_bin = []
        from .auto_panel import AutoPanel
        self.auto = AutoPanel(self)
        from .smart_panel import SmartPanel
        self.smart=SmartPanel(self)
        from .enhance_panel import EnhancePanel
        self.enhance=EnhancePanel(self)
        self.defaults=deepcopy(self.controls())
        self.library=Library(self)
        w.tabs.addTab(self.library,"Effects")
        self.t.seek.connect(self.seek)
        self.t.dropped.connect(lambda i,k:self.edit("effect",k,[i]))
        self.t.moved.connect(lambda i:self.edit("move",i))
        self.t.resizeCut.connect(lambda i,x:self.edit("boundary",self.snap(x),[i]))
        self.t.inspect.connect(lambda:self.guard(self.inspect))
        self.menus()
        from .workspace import install
        install(self)
        w.tabs.addTab(self.auto,"AI Auto Edit")
        w.tabs.addTab(self.smart,"Smart Analysis")
        w.tabs.addTab(self.enhance,"AI Enhance")
        w.tabs.tabBar().setUsesScrollButtons(True)
        self.action(w.menuBar().addMenu("AI"),"Music auto edit",self.show_auto)
        self.timer=QTimer(w)
        self.last_snapshot=None
        self.timer.timeout.connect(self.periodic_save)
        self.timer.start(30000)
        if self.recovery.exists():
            w._set_status("Previous session available under Project > Recover autosave.")

    def show_auto(self):
        self.w.browser.show()
        self.w.tabs.setCurrentWidget(self.auto)

    def guard(self,fn):
        try:return fn()
        except Exception as ex:
            self.w._log(str(ex))
            QMessageBox.warning(self.w,__app_name__,str(ex))

    def action(self,menu,name,fn,key=None,checked=None):
        a=menu.addAction(name)
        if key:a.setShortcut(key)
        if checked is not None:a.setCheckable(True);a.setChecked(checked)
        a.triggered.connect(lambda _:self.guard(fn))
        return a

    def menus(self):
        w=self.w
        bar=w.menuBar()
        bar.setStyleSheet("QMenuBar,QMenu{background:#161e2b;color:#e8edf8} QMenuBar::item:selected,QMenu::item:selected{background:#32567a} QMenu::item{padding:6px 24px}")
        a=self.action
        m=bar.addMenu("Project")
        a(m,"New project",lambda:self.restore(None),"Ctrl+N")
        a(m,"Open project…",self.open,"Ctrl+O")
        a(m,"Save project",self.save,"Ctrl+S")
        a(m,"Save as…",lambda:self.save(True),"Ctrl+Shift+S")
        rec=m.addMenu("Recent projects")
        def recent():
            rec.clear()
            for path in self.prefs.get("recent",[]):a(rec,path,lambda p=path:self.restore(p))
        rec.aboutToShow.connect(recent)
        a(m,"Recover autosave",lambda:self.restore(self.recovery))
        a(m,"Clear rendered shot cache",self.cleanup)
        m=bar.addMenu("Mode")
        group=QActionGroup(w)
        self.modes={}
        for key in ["Full auto","Semi-auto","Manual"]:
            def setmode(k=key):
                self.mode=k
                self.dirty=True
                w._set_status(k+" selected. Press Auto Edit to build the timeline.")
            self.modes[key]=a(m,key,setmode,checked=key==self.mode)
            group.addAction(self.modes[key])
        m=bar.addMenu("Edit")
        a(m,"Undo",lambda:self.undo(False),"Ctrl+Z")
        a(m,"Redo",lambda:self.undo(True),"Ctrl+Y")
        a(m,"Clip properties…",self.inspect,"Ctrl+I")
        a(m,"Trim source…",self.trim)
        a(m,"Replace scene…",self.replace)
        a(m,"Split at playhead",lambda:self.edit("split",self.snap(self.t.playhead)),"Ctrl+K")
        for name,key,shortcut in [("Duplicate within slot","duplicate","Ctrl+D"),("Delete to gap","delete","Delete"),("Toggle clip lock","lock","Ctrl+L"),("Pin / unpin time","pin",None),("Toggle protection","protect",None),("Regenerate selected shots","regenerate",None)]:
            a(m,name,lambda k=key:self.edit(k),shortcut)
        m=bar.addMenu("Effects")
        a(m,"Finishing stack…",self.finishing,"Ctrl+Shift+F")
        a(m,"Cinematic pack…",self.pack)
        a(m,"Browse effects",lambda:self.browse())
        a(m,"Copy settings",lambda:setattr(self,"clipboard",self.copy()),"Ctrl+Shift+C")
        a(m,"Paste settings",lambda:self.edit("paste",self.clipboard),"Ctrl+Shift+V")
        a(m,"Reset clip effects",lambda:self.edit("paste",({},"cut",0,[])))
        a(m,"Save custom preset…",self.custom)
        a(m,"Apply custom preset…",lambda:self.custom(False))
        m=bar.addMenu("View")
        for title,attr in [("Snap to beats","snap_beats"),("Snap to cuts","snap_edges")]:
            a(m,title,lambda k=attr:setattr(self.t,k,not getattr(self.t,k)),checked=True)
        for label,factor in [("Zoom in",2),("Zoom out",.5),("Fit timeline",0)]:
            a(m,label,lambda f=factor:self.zoom(f))
        a(m,"Activity log",lambda:w.log_card.setVisible(w.log_card.isHidden()),checked=False)
        m=bar.addMenu("Playback")
        a(m,"Play / pause",self.p.toggle_play,"Space")
        for label,key in [("Frame","Ctrl"),("Clip","Alt"),("Beat","Shift")]:
            for d,k in [(-1,"Left"),(1,"Right")]:
                a(m,label+(" back" if d<0 else " forward"),lambda x=d,y=label:self.jump(x,y),key+"+"+k)
        video=self.p._video_widget
        a(m,"Full screen",self.p.fullscreen,"F11")
        self.esc=QShortcut("Esc",video)
        self.esc.activated.connect(lambda:video.setFullScreen(False))
        a(m,"Render selection",lambda:self.preview(True))
        a(m,"Render selected transition",lambda:self.preview(True,False,True))
        a(m,"Render selection without effects",lambda:self.preview(True,True))
        self.loop=a(m,"Loop rendered preview",self.looping,checked=False)
        a(m,"Proxy quality…",self.quality)
        self.auto_proxy_action=a(m,"Auto preview after edits",self.toggle_proxy,checked=False)
        m=bar.addMenu("Export")
        a(m,"Export MP4…",self.export)
        a(m,"Queue current edit…",lambda:self.export(True))
        a(m,"Review and run queue…",self.review)
        from .render_options import diagnostics
        a(m,"Test GPU and FFmpeg…",lambda:diagnostics(w.studio))

    def looping(self):
        self.p._player.setLoops(-1 if self.loop.isChecked() else 1)

    def clear_history(self):
        self.history.clear()
        self.future.clear()

    def cleanup(self):
        n=prune(self.cache,self.sources(),0)
        self.w._set_status(f"Removed {n} cached shots.")

    def sources(self):
        w=self.w
        return [a["path"] for a in self.audio_bin]+[v.path for v in w._video_infos]+([w._audio_analysis.path] if w._audio_analysis else [])

    def remember(self,path=None):
        if path:
            self.prefs["recent"]=[str(path)]+[p for p in self.prefs.get("recent",[]) if p!=str(path)][:9]
        project.write_json(self.prefpath,self.prefs)

    def fields(self):
        w=self.w
        for prefix,obj in [("",w),("camera",w._camera),("visual",w._visual),("music",w._music),("auto",self.auto),("smart",self.smart)]:
            for k,v in vars(obj).items():
                if isinstance(v,(QComboBox,QCheckBox,QSlider,QDoubleSpinBox,QSpinBox)):yield prefix+k,v
        for i,c in enumerate(w._visual.extra):yield "layer"+str(i),c

    def controls(self):
        w=self.w
        values={}
        for k,v in self.fields():
            if isinstance(v,QCheckBox):values[k]=v.isChecked()
            elif isinstance(v,QComboBox):values[k]=v.currentText()
            else:values[k]=v.value()
        from dataclasses import asdict
        return dict(values=values,enhancement=asdict(self.enhance.settings()),audio_bin=self.audio_bin,mode=self.mode,proxy=self.proxy,proxy_size=self.proxy_size,export=self.settings.copy(),
            notes=w._music.notes,cues=w._music.cues,color=w._music.color,tint=w._visual.color,
            scope=w._camera.selected,seed=w._plan_seed_counter,
            indices=None if w._selected_transition_indices is None else sorted(w._selected_transition_indices))

    def data(self):
        w=self.w
        return project.document(w._video_infos,w._audio_analysis,w._scene_cache,w._edit_plan,self.controls())

    def periodic_save(self):
        if self.w._is_busy() or not self.dirty or not self.sources():return
        # Avoid repeatedly serializing full scene arrays for an unchanged project.
        controls=deepcopy(self.controls())
        key=(id(self.w._edit_plan),self.revision,controls)
        if self.last_snapshot==key and self.recovery.is_file():return
        try:
            project.write_json(self.recovery,self.data())
            self.last_snapshot=key
        except Exception as exc:self.w._log("Recovery write failed. "+str(exc))

    def autosave(self):
        if self.dirty and not self.w._is_busy() and self.sources():
            try:project.write_json(self.recovery,self.data())
            except Exception as ex:self.w._log("Recovery write failed. "+str(ex))

    def save(self,ask=False):
        path=self.path
        if ask or not path:
            path=QFileDialog.getSaveFileName(self.w,"Save project",str(path or "Untitled.amvs.json"),f"{__app_name__} (*.amvs.json)")[0]
            if not path:return False
            if not path.lower().endswith(".amvs.json"):path+=".amvs.json"
        path=local(path)
        if path in map(local,self.sources()):raise ValueError("Source file protected.")
        project.write_json(path,self.data(),True)
        self.path=path
        self.dirty=False
        self.remember(path)
        self.w._set_status("Saved "+str(path))
        return True

    def open(self):
        path=QFileDialog.getOpenFileName(self.w,"Open local project","",f"{__app_name__} (*.amvs.json *.amvs.json.bak)")[0]
        if path:self.restore(path)

    def restore(self,path):
        w=self.w
        if self.dirty and self.sources():
            answer=QMessageBox.question(w,"Project","Save current changes first?",QMessageBox.Save|QMessageBox.Discard|QMessageBox.Cancel)
            if answer==QMessageBox.Cancel or (answer==QMessageBox.Save and not self.save()):return
        def link(p):return QFileDialog.getOpenFileName(w,"Relink original file — "+str(p))[0]
        videos,audio,scenes,plan,c=project.load(path,link) if path else ([],None,{},None,deepcopy(self.defaults))
        self.bin.icons.clear()
        self.audio_bin = c.get("audio_bin", [])
        self.layers.selected = None
        self.p.stop_and_clear_source()
        self.clear_history()
        self.t.selected.clear()
        w._edit_plan=w._audio_analysis=None
        w._music.notes={}
        w._music.cues=()
        w._video_infos=videos
        w._scene_cache=scenes
        self.mode=c["mode"]
        self.modes[self.mode].setChecked(True)
        self.proxy=c["proxy"]
        self.proxy_size=c.get("proxy_size","")
        self.settings=c["export"]
        for k,v in self.fields():
            values=c["values"]
            if k in ("smartaspect","smartfloor"):continue  # Mirrored from export and Auto Edit.
            if k.startswith("smart") and k not in values:values=self.defaults["values"]
            if k not in values:continue
            x=values[k]
            if isinstance(v,QCheckBox):v.setChecked(x)
            elif isinstance(v,QFontComboBox):v.setCurrentFont(QFont(x))
            elif isinstance(v,QComboBox):v.setCurrentText(x)
            else:v.setValue(x)
        w._music.notes={k:(tuple(tags),fav,tuple(times)) for k,(tags,fav,times) in c["notes"].items()}
        w._music.cues=tuple(map(tuple,c["cues"]))
        w._music.color=c["color"]
        w._music.color_btn.setText("Text color "+c["color"])
        w._music.update_summary()
        w._visual.colorize(c["tint"])
        w._plan_seed_counter=c["seed"]
        w._selected_transition_indices=None if c["indices"] is None else set(c["indices"])
        w._audio_analysis=audio
        self.auto.refresh()
        self.smart.refresh()
        self.enhance.preset.setCurrentText("Custom")
        self.enhance.restore(c.get("enhancement",{}))
        self.enhance.refresh()
        self.enhance.last=None
        w._bpm_badge.setText(f"{audio.bpm:.1f} BPM" if audio else "")
        w._music_name_label.setText(Path(audio.path).name if audio else "No music")
        w._waveform_widget.set_audio(tune(audio,w._music.snapshot()) if audio else None)
        w._waveform_widget.set_edit_plan(None)
        self.t.set_edit_plan(None)
        self.zoom(0)
        w._plan_summary_label.setText("Build a timeline with Auto Edit")
        w._invalidate_preview_cache()
        w._refresh_video_list()
        if audio:self.p.load_audio_only(audio.path)
        w._camera.selected=tuple(c["scope"])
        if w._camera.selected:w._camera.scope.setText(f"{len(w._camera.selected)} selected clips")
        if plan:w._apply_new_plan(plan)
        w._update_button_states()
        self.path=Path(path) if path and path!=self.recovery and not str(path).endswith(".bak") else None
        if self.path:self.remember(self.path)
        self.dirty=False
        self.position(0)
        w._set_status(f"Opened {Path(path).name}" if path else "New project")

    def zoom(self,f):
        self.t.scale=max(1,min(128,self.t.scale*f))
        self.t.setMinimumWidth(320 if self.t.scale==1 else int(self.w.track_scroll.viewport().width()*self.t.scale))

        self.layers.canvas.setMinimumWidth(250 if self.t.scale==1 else int(self.layers.scroll.viewport().width()*self.t.scale))

    def position(self,t):
        old=self.t.playhead
        self.t.playhead=t+self.offset
        if self.t._plan:
            self.t.playhead=max(0,min(self.t._plan.music_duration,self.t.playhead))
        self.w._waveform_widget.set_playhead(self.t.playhead)
        if self.t._plan and self.t._plan.music_duration:
            for at in (old,self.t.playhead):
                self.t.update(self.t.x(at)-3,0,8,self.t.height())
        if hasattr(self, "layers"):
            self.layers.canvas.update()
            seconds, frames = divmod(round(max(0,self.t.playhead)*24),24)
            self.w.clock.setText(f"{seconds//3600:02}:{seconds//60%60:02}:{seconds%60:02}:{frames:02}")

    def seek(self,t):
        if self.offset and t<self.offset:
            self.p._player.pause()
        if self.t._plan:
            t = max(0, min(t, self.t._plan.music_duration))
        if self.p._media_path and not self.w._preview_dirty and self.p._duration_ms:
            t = max(self.offset, min(t, self.offset+self.p._duration_ms/1000))
        self.p.seek_seconds(max(0,t-self.offset))
        self.position(t-self.offset)

    def jump(self,d,kind):
        if not self.t._plan:return
        t=self.t.playhead
        if kind=="Frame":
            self.p._player.pause()
            target=max(0,(round(t*24)+d)/24)
        else:
            values=self.w._audio_analysis.beat_times if kind=="Beat" else [s.timeline_start for s in self.t._plan.segments]
            target=min((v for v in values if d*(v-t)>.005),key=lambda v:abs(v-t),default=0 if d<0 else self.t._plan.music_duration)
        self.seek(target)

    def snap(self,t):
        return timeline.snap(t,self.t._plan,self.w._audio_analysis,self.t.snap_beats,self.t.snap_edges) if self.t._plan else t

    def scenes(self):
        return [s for v in self.w._video_infos for s in self.w._scene_cache.get(v.path,[])]

    def selected(self):
        if not self.t.selected or not self.t._plan:raise ValueError("Select a clip on the timeline.")
        return self.t._plan.segments[min(self.t.selected)]

    def inspect(self):
        if self.switch.isChecked():
            return self.layers.inspect()
        inspector(self,self.selected())

    def finishing(self):
        from .finishing import Finishing
        Finishing(self,self.selected()).exec()

    def pack(self):
        from .finishing import pack
        pack(self)

    def copy(self):
        s=self.selected()
        return deepcopy((s.edits,s.transition_to_next,s.transition_duration,s.beat_effects))

    def custom(self,save=True):
        presets=self.prefs.setdefault("presets",{})
        if save:
            name,ok=QInputDialog.getText(self.w,"Save clip settings","Preset name")
            if ok and name.strip():
                presets[name]=self.copy()
                self.remember()
        elif presets:
            name,ok=QInputDialog.getItem(self.w,"Apply preset","Settings",list(presets),0,False)
            if ok:self.edit("paste",presets[name])
        else:raise ValueError("Save a custom preset first.")

    def trim(self):
        s=self.selected()
        c=next((x for x in self.scenes() if x.clip_id==s.clip_id),None)
        if not c or s.gap:raise ValueError("Replace the gap first.")
        dlg,f=panel(self.w,"Trim to fit music slot")
        start=number(f,"Source in (s)",s.source_start,c.start_time,c.end_time,.04)
        end=number(f,"Source out (s)",s.source_start+s.source_duration,c.start_time,c.end_time,.04)
        if dlg.exec():self.edit("trim",(start.value(),end.value()),[s.index])

    def replace(self):
        self.selected()
        if any(v.path not in self.w._scene_cache for v in self.w._video_infos):
            self.w._start_worker(self.w._scan_scenes,lambda _:self.guard(self.replace))
            return
        scenes=self.scenes()
        if not scenes:raise ValueError("No scenes available. Add footage first.")
        items=[f"{i+1}  {Path(c.source_path).name}  {c.start_time:.2f} – {c.end_time:.2f}s" for i,c in enumerate(scenes)]
        name,ok=QInputDialog.getItem(self.w,"Replace selection","Scene",items,0,False)
        if ok:self.edit("replace",scenes[items.index(name)])

    def edit(self,op,value=None,ids=None):
        def run():
            if not self.t._plan:raise ValueError("Build a timeline first.")
            if self.switch.isChecked() and op in ("delete","split"):
                return self.layers.edit("remove" if op=="delete" else op,value)
            if op=="effect" and value in ("beat-beat_flash","beat-rhythmic_pulse") and self.w._visual.reduced.isChecked():
                raise ValueError("Reduced flash suppresses that effect. Choose another effect or change Reduced flash in Visual Effects.")
            if op=="paste" and not value:raise ValueError("Copy effect settings first.")
            if self.t._plan.track_flags.get("V1",{}).get("lock"):
                raise ValueError("Unlock V1 in Layers to edit the primary sequence")
            plan=timeline.change(self.t._plan,tune(self.w._audio_analysis,self.w._music.snapshot()),self.t.selected if ids is None else ids,op,value,self.scenes(),self.w._music.notes)
            if op=="regenerate":
                count=sum(s.clip_id!=old.clip_id for s,old in zip(plan.segments,self.t._plan.segments))
                if not count:raise ValueError("No unlocked shot has a suitable alternate. Add more footage or change the selection.")
                self.w._log(f"Replaced {count} shots. Locked, protected and unmatched shots kept.")
            self.commit(plan)
            if op=="effect":
                self.prefs["used"]=[value]+[k for k in self.prefs.get("used",[]) if k!=value][:29]
                self.remember()
        self.guard(run)

    def commit(self,plan,record=True):
        w=self.w
        if record:
            if w._edit_plan:self.history=(self.history+[w._edit_plan])[-30:]
            self.future.clear()
        w._invalidate_preview_cache()
        if plan.edited:
            w._selected_transition_indices={s.index for s in plan.segments[:-1] if s.transition_to_next!="cut"}
        w._apply_new_plan(plan)
        issues=timeline.problems(plan,self.scenes())
        w._set_status(issues[0] if issues else "Timeline updated. Render Preview to see changes.")
        if issues:w._log("  ".join(issues[:5]))
        elif self.auto_proxy_action.isChecked():self.auto_proxy.start(850)

    def toggle_proxy(self):
        if self.auto_proxy_action.isChecked():self.auto_proxy.start(850)
        else:self.auto_proxy.stop()

    def proxy_after_edit(self):
        if not self.auto_proxy_action.isChecked() or self.w._is_busy() or not self.t._plan:return
        if self.t.selected:self.preview(True)
        else:self.preview()

    def undo(self,redo):
        a,b=(self.future,self.history) if redo else (self.history,self.future)
        if a and self.t._plan:
            b.append(self.t._plan)
            self.commit(a.pop(),False)

    def build(self,after=None):
        w=self.w
        if self.t._plan and self.t._plan.track_flags.get("V1",{}).get("lock"):
            w._set_status("Unlock V1 before rebuilding the sequence.")
            return
        if self.t._plan and self.t._plan.edited and any(s.locked or s.pinned or s.protected for s in self.t._plan.segments):
            self.edit("regenerate",ids=range(len(self.t._plan.segments)))
            return
        if self.mode=="Full auto":
            for panel_ in [w._music,w._camera,w._visual]:panel_.enable.setChecked(True)
            w._camera.mode.setCurrentIndex(0)
            w._camera.selected=()
            w._visual.category.setCurrentIndex(0)
            w._visual.mode.setCurrentIndex(0)
        def task(progress_cb,log_cb,cancel_event):
            progress,log,cancel=progress_cb,log_cb,cancel_event
            if self.mode=="Manual":
                return timeline.manual(w._audio_analysis,w._scan_scenes(progress,log,cancel),w._job_options["preset_name"],w._music.notes)
            return w._build_plan_task(progress,log,cancel)
        def done(plan):
            if w._edit_plan:
                plan.mix = deepcopy(w._edit_plan.mix)
                plan.layers = deepcopy(w._edit_plan.layers)
                plan.track_flags = deepcopy(w._edit_plan.track_flags)
                plan.edited = bool(plan.layers or plan.track_flags)
            self.commit(plan)
            if after or self.mode=="Full auto":QTimer.singleShot(0,after or self.preview)
        w._start_worker(task,done)

    def quality(self):
        options=["Adaptive","360","480","720","Source","Draft 50%","Fine 150%"]
        current=self.proxy_size or ("Draft 50%" if self.proxy==.5 else "Fine 150%" if self.proxy==1.5 else "360")
        name,ok=QInputDialog.getItem(self.w,"Proxy quality","Short edge in pixels · 24 fps",options,options.index(current),False)
        if ok:
            self.proxy_size=name if name in options[:5] else ""
            self.proxy={"Draft 50%":.5,"Fine 150%":1.5}.get(name,1.)
            self.w._invalidate_preview_cache()

    def config(self,path,**opts):
        w=self.w
        if opts.get("is_preview"):
            opts.update({k:self.settings[k] for k in ("threads","processing","ram_mb","vram_mb","temp_mb","cache_mb") if k in self.settings})
            opts["preview_size"]=self.proxy_size
        return ExportSettings(str(path),w._aspect_combo.currentText(),w._res_combo.currentText(),use_gpu=w._gpu_check.isChecked(),
            camera=w._camera.snapshot(w._plan_seed_counter),visual=w._visual.snapshot(w._plan_seed_counter),
            transition_intensity=w._current_trans_intensity(),apply_color_grade=w._grade_check.isChecked(),
            beat_effects_enabled=w._beat_fx_check.isChecked(),cache_dir=str(self.cache),registry_root=str(self.root),**opts)

    def preview(self,selection=False,before=False,transition=False):
        self.guard(lambda:self.render_preview(selection,before,transition))

    def render_preview(self,selection,before,transition):
        w=self.w
        plan=w._edit_plan
        if not w._audio_analysis or not w._video_infos:raise ValueError("Import music and video.")
        if selection and not plan:raise ValueError("Select a timeline clip first.")
        if not plan or (not selection and not plan.edited and w._plan_signature!=w._current_plan_signature()):
            self.build(self.preview)
            return
        region=None
        if selection:
            first=self.selected().index
            last=first+1 if transition else max(self.t.selected)
            if last>=len(plan.segments):raise ValueError("Select a clip with a following transition.")
            region=first,last
        issues=timeline.problems(plan,self.scenes())
        if plan.edited and issues:
            if region:
                subset=deepcopy(plan)
                subset.segments=subset.segments[first:last+1]
                issues=timeline.problems(subset,self.scenes())
            if issues:raise ValueError(issues[0])
        if w._is_busy():return
        self.auto_proxy.stop()
        self.p.stop_and_clear_source()
        w._cleanup_old_previews("")
        cfg=self.config(Path(w._preview_dir)/f"preview_{time.time_ns()}.mp4",is_preview=True,region=region,proxy=self.proxy,bypass=before)
        revision=self.revision
        w._owned_previews.add(cfg.output_path)
        def done(result):
            if w._edit_plan is not plan or revision!=self.revision:
                w._set_status("Edit changed during rendering. Preview discarded.")
                return
            self.offset=plan.segments[region[0]].timeline_start if region else 0
            w._preview_dirty=False
            self.p.load_video(result[0],auto_play=True)
            w._set_status(("Before effects" if before else "Rendered preview")+"   /   "+result[1])
        self.looping()
        w._start_worker(lambda **args:render_edit_plan(plan,cfg,**args),done)

    def export(self,queue=False):
        self.guard(lambda:self.configure(queue))

    def configure(self,queue):
        w=self.w
        plan=w._edit_plan
        if not plan:raise ValueError("Build a timeline first.")
        issues=timeline.problems(plan,self.scenes())
        if issues and plan.edited:raise ValueError(issues[0])
        if not plan.edited and w._plan_signature!=w._current_plan_signature():
            self.build(lambda:self.export(queue))
            return
        from .render_options import options
        selected=options(self)
        if not selected:return
        config,aspect,res=selected
        folder=self.prefs.get("folder",str(Path(w._project_root)/"output"))
        path=QFileDialog.getSaveFileName(w,"Export MP4",str(Path(folder)/f"{__app_name__} - Music Video.mp4"),"MP4 (*.mp4)")[0]
        if not path:return
        path=local(path if path.lower().endswith(".mp4") else path+".mp4")
        if path in map(local,self.sources()) or self.root in path.parents:raise ValueError("Choose a destination outside source files and cache.")
        if any(path==Path(c.output_path) for p,c in self.queue):raise ValueError("Filename already queued.")
        self.prefs["folder"]=str(path.parent)
        self.remember()
        self.settings=config
        w._aspect_combo.setCurrentText(aspect)
        if res!="Custom":w._res_combo.setCurrentText(res)
        w._gpu_check.setChecked(config["processing"]!="CPU")
        w._plan_signature=w._current_plan_signature()
        self.dirty=True
        job=(deepcopy(plan),self.config(path,**self.settings))
        if queue:
            self.queue.append(job)
            w._set_status(f"{len(self.queue)} queued. Export > Review and run queue.")
        else:
            batch=[job]
            self.run(batch,recover=True)

    def review(self):
        from .render_options import review
        review(self)

    def run(self,jobs,recover=False):
        w=self.w
        if w._is_busy():raise ValueError("Wait for the current worker or cancel it.")
        if len(set(local(c.output_path) for _,c in jobs))!=len(jobs):raise ValueError("Duplicate output path.")
        inputs=set(map(local,self.sources()))
        for p,c in jobs:
            inputs.add(local(p.music_path))
            inputs.update(local(c["path"]) for c in p.layers if c["lane"] != "FX")
            inputs.update(local(s.source_path) for s in p.segments if not s.gap)
        if any(local(c.output_path) in inputs or (local(c.output_path).exists() and
                any(source.exists() and source.samefile(c.output_path) for source in inputs)) for p,c in jobs):raise ValueError("An output path matches media in this queue.")
        def task(progress_cb,log_cb,cancel_event):
            try:return self.monitor.execute(jobs,progress_cb,log_cb,cancel_event)
            finally:
                if recover:self.queue.extend(jobs)
        def done(result):
            w._last_export_path=result[0]
            w._set_status("Verified MP4   /   "+result[1]+"   /   "+result[0],1.)
        w._start_worker(task,done)
