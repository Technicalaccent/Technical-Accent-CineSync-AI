"""Music director controls, offline lyrics, and manual timeline annotations."""
import os
from PySide6.QtCore import Signal, QSize
from PySide6.QtGui import QIcon, QColor
from PySide6.QtWidgets import (QFrame,QLabel,QPushButton,QCheckBox,QComboBox,QDoubleSpinBox,
    QVBoxLayout,QFormLayout,QHBoxLayout,QDialog,QListWidget,QListWidgetItem,QDialogButtonBox,
    QFontComboBox,QColorDialog,QMessageBox,QFileDialog,QGridLayout,QSizePolicy,QPlainTextEdit)
from ..director import Options,TAGS,RULES
from ..lyrics import parse


class SceneEditor(QDialog):
    def __init__(self,parent,scenes,notes,lyrics,time):
        super().__init__(parent)
        self.setWindowTitle("Manual scene tags and locked shot starts")
        self.resize(780,500)
        self.data=dict(notes)
        self.scenes=scenes
        self.row=-1
        layout=QHBoxLayout(self)
        self.items=QListWidget()
        self.items.setIconSize(QSize(115,65))
        layout.addWidget(self.items,1)
        for s in scenes:
            name=f"{os.path.basename(s.source_path)}\n{s.start_time:.2f} - {s.end_time:.2f} s"
            item=QListWidgetItem(QIcon(s.thumbnail_path or ""),name,self.items)
            item.setToolTip(f"Sharpness {s.sharpness:.2f} | Motion {s.motion_score:.2f} | Max faces {max([r[-1] for r in s.track] or [0])}")
        right=QVBoxLayout()
        layout.addLayout(right,1)
        self.fav=QCheckBox("Favorite scene")
        right.addWidget(self.fav)
        grid=QGridLayout()
        right.addLayout(grid)
        self.tags={}
        for i,tag in enumerate(TAGS):
            self.tags[tag]=QCheckBox(tag)
            grid.addWidget(self.tags[tag],i//2,i%2)
        right.addWidget(QLabel("Start this shot at a music timestamp"))
        self.time=QDoubleSpinBox()
        self.time.setRange(0,86400)
        self.time.setDecimals(3)
        self.time.setSuffix(" s")
        self.time.setValue(time)
        right.addWidget(self.time)
        self.lyric=QComboBox()
        self.lyric.setMinimumContentsLength(16)
        self.lyric.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.lyric.addItem("Use a lyric timestamp",None)
        for a,b,text in lyrics:
            self.lyric.addItem(f"{a:.3f}s  {text}",a)
        self.lyric.currentIndexChanged.connect(self.pick)
        right.addWidget(self.lyric)
        add=QPushButton("Add lock at this time")
        add.clicked.connect(self.add)
        right.addWidget(add)
        self.locks=QListWidget()
        right.addWidget(self.locks)
        remove=QPushButton("Remove selected lock")
        remove.clicked.connect(lambda:self.locks.takeItem(self.locks.currentRow()))
        right.addWidget(remove)
        buttons=QDialogButtonBox(QDialogButtonBox.Save|QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        right.addWidget(buttons)
        self.items.currentRowChanged.connect(self.select)
        self.items.setCurrentRow(0)

    def pick(self):
        if self.lyric.currentData() is not None:
            self.time.setValue(self.lyric.currentData())

    def add(self):
        text=f"{self.time.value():.3f}"
        if all(self.locks.item(i).text()!=text for i in range(self.locks.count())):
            self.locks.addItem(text)

    def store(self):
        if self.row<0:
            return
        tags=tuple(k for k,w in self.tags.items() if w.isChecked())
        times=tuple(sorted(float(self.locks.item(i).text()) for i in range(self.locks.count())))
        self.data[self.scenes[self.row].clip_id]=(tags,self.fav.isChecked(),times)

    def select(self,row):
        self.store()
        self.row=row
        tags,fav,times=self.data.get(self.scenes[row].clip_id,((),False,()))
        for k,w in self.tags.items():
            w.setChecked(k in tags)
        self.fav.setChecked(fav)
        self.locks.clear()
        self.locks.addItems([f"{v:.3f}" for v in times])

    def accept(self):
        self.store()
        super().accept()


class MusicPanel(QFrame):
    changed=Signal()
    scenes=Signal()
    report=Signal()

    def __init__(self,camera,visual):
        super().__init__()
        self.setObjectName("PanelCard")
        self.notes={}
        self.cues=()
        self.color="#FFFFFF"
        box=QVBoxLayout(self)
        heading=QLabel("Music Intelligence")
        heading.setObjectName("SectionTitle")
        box.addWidget(heading)
        def check(text,value):
            c=QCheckBox(text)
            c.setChecked(value)
            c.toggled.connect(lambda *_: self.changed.emit())
            box.addWidget(c)
            return c
        self.enable=check("Automatic intelligent editing",False)
        self.controls=QFrame()
        box.addWidget(self.controls)
        self.enable.toggled.connect(self.controls.setEnabled)
        self.controls.setEnabled(False)
        form=QFormLayout(self.controls)
        form.setContentsMargins(0,0,0,0)
        def spin(label,value,lo=0,hi=100,step=5):
            field=QDoubleSpinBox()
            field.setRange(lo,hi)
            field.setDecimals(2 if step<1 else 0)
            field.setSingleStep(step)
            field.setSuffix(" %" if step==5 else " s" if step<1 else "")
            field.setValue(value)
            field.setKeyboardTracking(False)
            field.valueChanged.connect(lambda *_: self.changed.emit())
            form.addRow(label,field)
            return field
        def combo(label,items):
            field=QComboBox()
            field.addItems(items)
            field.currentIndexChanged.connect(lambda *_: self.changed.emit())
            form.addRow(label,field)
            return field
        self.beat=spin("Beat sensitivity",50)
        self.energy=spin("Energy sensitivity",50)
        self.bass=spin("Bass sensitivity",50)
        self.intensity=spin("Edit intensity",55)
        self.interval=combo("Beat interval",["Adaptive","1","2","4","8"])
        self.repeats=spin("Max repeats",-1,-1,999,1)
        self.repeats.setSpecialValueText("Unlimited")
        self.repeats.setToolTip("0 allows each scene once. Locks count toward this limit.")
        self.minimum=spin("Minimum clip",.75,.25,60,.25)
        self.maximum=spin("Maximum clip",7,.25,60,.25)
        self.shortage=combo("Short footage",["Reuse","Shorten","Slow motion"])
        self.shortage.setToolTip("Reuse respects max repeats. Slow motion allows down to 55% speed.")
        self.transitions=spin("Transition rate",80)
        self.romantic=spin("Romantic priority",65)
        for label,panel in (("Camera rate",camera),("VFX rate",visual)):
            control=spin(label,panel.frequency.value())
            control.valueChanged.connect(panel.frequency.setValue)
            panel.frequency.valueChanged.connect(control.setValue)
            control.setToolTip("Linked to the corresponding panel. Enable that effect panel to render.")
        self.crop=check("Subject-aware cropping",True)
        self.protect=check("Face and close-up protection",True)
        self.enable.toggled.connect(self.crop.setEnabled)
        self.enable.toggled.connect(self.protect.setEnabled)
        self.crop.setEnabled(False)
        self.protect.setEnabled(False)
        self.reduced=check("Reduced flash",True)
        self.reduced.toggled.connect(visual.reduced.setChecked)
        visual.reduced.toggled.connect(self.reduced.setChecked)
        def button(label,callback):
            b=QPushButton(label)
            b.clicked.connect(callback)
            box.addWidget(b)
            return b
        button("Music analysis estimates",self.report.emit)
        button("Tag scenes and lock moments",self.scenes.emit)
        self.summary=QLabel()
        self.summary.setWordWrap(True)
        box.addWidget(self.summary)
        self.sync=check("Lyrics synchronization",False)
        button("Import LRC or SRT",self.load)
        self.sub=check("Burn in lyric subtitles",False)
        style=QFormLayout()
        box.addLayout(style)
        self.font=QFontComboBox()
        self.font.setMinimumContentsLength(7)
        self.font.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.font.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
        self.font.setCurrentText("Segoe UI")
        self.font.currentFontChanged.connect(lambda *_: self.changed.emit())
        style.addRow("Font",self.font)
        form=style
        self.size=spin("Size at 720p",34,10,96,1)
        self.position=combo("Position",["Bottom","Middle","Top"])
        self.animation=combo("Animation",["Fade","None","Rise"])
        self.color_btn=button("Text color #FFFFFF",self.pick_color)
        self.update_summary()

    def reset(self,name):
        self.enable.setChecked(name in RULES or any(note[2] for note in self.notes.values()))
        if name in RULES:
            _,_,power,freq,priority=RULES[name]
            self.intensity.setValue(power)
            self.transitions.setValue(freq)
            self.romantic.setValue(priority)
            self.interval.setCurrentIndex(0)
            if name=="Romantic Lyrics Sync":
                self.sync.setChecked(True)

    def update_summary(self):
        locks=sum(len(m[2]) for m in self.notes.values())
        self.summary.setText(f"Locked starts: {locks}  |  Lyric cues: {len(self.cues)}")

    def pick_color(self):
        color=QColorDialog.getColor(QColor(self.color),self)
        if color.isValid():
            self.color=color.name()
            self.color_btn.setText("Text color "+self.color)
            self.changed.emit()

    def load(self):
        path,_=QFileDialog.getOpenFileName(self,"Import lyrics","","Local lyrics (*.lrc *.srt)")
        if not path:
            return
        try:
            self.cues=parse(path)
        except (OSError,ValueError,IndexError) as exc:
            QMessageBox.warning(self,"Lyrics",str(exc))
            return
        self.sync.setChecked(True)
        self.update_summary()
        self.changed.emit()

    def snapshot(self):
        return Options(enabled=self.enable.isChecked(),beat=int(self.beat.value()),energy=int(self.energy.value()),
            bass=int(self.bass.value()),intensity=int(self.intensity.value()),repeats=int(self.repeats.value()),
            minimum=self.minimum.value(),maximum=self.maximum.value(),
            interval=(0,1,2,4,8)[self.interval.currentIndex()],transitions=int(self.transitions.value()),
            romantic=int(self.romantic.value()),crop=self.crop.isChecked(),protect=self.protect.isChecked(),
            reduced=self.reduced.isChecked(),shortage=("reuse","shorten","slow")[self.shortage.currentIndex()],
            notes=tuple((cid,*v) for cid,v in self.notes.items()),
            lyrics=self.cues if self.sync.isChecked() else (),
            style=(self.font.currentFont().family(),int(self.size.value()),self.color,
                   self.position.currentText(),self.animation.currentText()) if self.sub.isChecked() else ())

    def show_analysis(self,a):
        if not a:
            QMessageBox.information(self,"Music","Import music first.")
            return
        dialog=QDialog(self)
        dialog.setWindowTitle("Estimated structure and events - not verified song sections")
        dialog.resize(680,460)
        layout=QVBoxLayout(dialog)
        text=QPlainTextEdit()
        text.setReadOnly(True)
        lines=["All labels are estimates. Vocal energy can also come from instruments.",
               "Downbeats assume four beats per bar. Times are in seconds.",""]
        for s in a.sections:
            labels=[s["kind"],s["voice"]]
            if s["repeated"]:
                labels.append("Repeat?")
            if s.get("climax"):
                labels.append("Climax?")
            lines.append(f"{s['start']:.2f} - {s['end']:.2f}   {s['bpm']:.1f} BPM   {s['energy']:.0%}   "+", ".join(labels))
        for key in ("rhythm_changes","drops","downbeats","strong_beats","bass_hits","kicks","snares","onset_times","beat_times"):
            values=getattr(a,key)
            lines.append("\n"+key.replace("_"," ").title()+f" ({len(values)})")
            lines.append(", ".join(f"{v:.3f}" for v in values))
        text.setPlainText("\n".join(lines))
        layout.addWidget(text)
        dialog.exec()
