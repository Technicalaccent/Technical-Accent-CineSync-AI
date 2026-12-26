"""Music editing assistant. All heavy jobs use the existing Studio worker."""
from dataclasses import replace
from pathlib import Path
import secrets
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QScrollArea,QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,
    QDialog,QDialogButtonBox,QListWidget,QListWidgetItem,QAbstractItemView,
    QLabel,QPushButton,QComboBox,QCheckBox,QSpinBox,QDoubleSpinBox,QSlider,QPlainTextEdit)
from ..camera import MOVES
from ..auto_edit import STYLES, generate
from ..audio_analyzer import analyze_audio
from ..tracks import validate


class AutoPanel(QScrollArea):
    def __init__(self, studio):
        super().__init__()
        self.st = studio
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        self.setWidget(body)
        box = QVBoxLayout(body)
        w = studio.w
        title = QLabel("AI AUTO EDIT")
        title.setObjectName("SectionTitle")
        box.addWidget(title)

        def actions(*pairs):
            row = QHBoxLayout()
            for label,action in pairs:
                b = QPushButton(label)
                b.clicked.connect(lambda _,f=action:studio.guard(f))
                row.addWidget(b)
            box.addLayout(row)
            return b

        actions(("Add videos",w._on_add_videos),("Music",w._on_add_music))
        actions(("Analyze music",self.analyze),("Waveform",self.waveform))
        self.summary = QLabel("Import music or select a master in Bin.")
        self.summary.setWordWrap(True)
        box.addWidget(self.summary)
        self.report = QPlainTextEdit()
        self.report.setReadOnly(True)
        self.report.setStyleSheet("QPlainTextEdit {background:#101624;color:#dce7ff;border:1px solid #34405b;border-radius:5px;padding:4px}")
        self.report.setFixedHeight(104)
        box.addWidget(self.report)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        box.addLayout(form)
        self.style_box = QComboBox()
        self.style_box.addItems(list(STYLES))
        self.style_box.setMinimumContentsLength(8)
        self.style_box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        form.addRow("Style",self.style_box)

        def number(label,initial,lo,hi,step=.05):
            field = QDoubleSpinBox()
            field.setRange(lo,hi)
            field.setSingleStep(step)
            field.setValue(initial)
            form.addRow(label,field)
            return field

        def slider(label,value,maximum=100):
            field = QSlider(Qt.Horizontal)
            field.setRange(0,maximum)
            field.setValue(value)
            row = QHBoxLayout()
            row.addWidget(field,1)
            text = QLabel(str(value))
            text.setMinimumWidth(24)
            field.valueChanged.connect(lambda v:text.setText(str(v)))
            row.addWidget(text)
            form.addRow(label,row)
            return field

        self.custom = QWidget()
        custom = QFormLayout(self.custom)
        custom.setContentsMargins(0,0,0,0)
        for field, label, value in (("low","Quiet beats",8),("mid","Mid beats",4),("high","Peak beats",2)):
            entry = QSpinBox()
            entry.setRange(1,32)
            entry.setValue(value)
            setattr(self,field,entry)
            custom.addRow(label,entry)
        self.slow_rate = QDoubleSpinBox()
        self.slow_rate.setRange(.55,1)
        self.slow_rate.setSingleStep(.05)
        self.slow_rate.setValue(.85)
        custom.addRow("Quiet speed",self.slow_rate)
        self.movement = QComboBox()
        self.movement.addItem("Adaptive","")
        for key,label in MOVES.items():
            self.movement.addItem(label,key)
        self.movement.setMinimumContentsLength(6)
        self.movement.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.movement.currentIndexChanged.connect(self.changed)
        custom.addRow("Movement",self.movement)
        form.addRow(self.custom)
        self.sync = slider("Beat sync %",85)
        self.freq = slider("Transitions %",50)
        self.fx = slider("Effects %",45)
        self.camera = slider("Camera %",45)
        self.ramp = slider("Speed ramps %",25)
        self.minimum = number("Min shot (s)",.6,.25,60)
        self.maximum = number("Max shot (s)",6,.25,60)
        self.quality = number("Quality floor",.2,0,1)
        self.order = QCheckBox("Follow video order")
        order_button = QPushButton("Arrange sources…")
        order_button.clicked.connect(lambda:studio.guard(self.arrange))
        form.addRow(order_button)
        self.slow = QCheckBox("Allow slow motion")
        self.slow.setChecked(True)
        self.fixed = QCheckBox("Fixed seed")
        self.fixed.setChecked(True)
        for check in (self.order,self.slow,self.fixed):
            form.addRow(check)
        self.seed = QSpinBox()
        self.seed.setRange(0,2147483646)
        self.seed.setValue(42)
        form.addRow("Seed",self.seed)
        self.music = slider("Music %",90,150)
        self.original = slider("V1 sound %",0)
        self.fade_in = number("Fade in (s)",.2,0,10)
        self.fade_out = number("Fade out (s)",.6,0,10)
        self.crossfade = number("V1 crossfade (s)",.08,0,.5,.01)
        self.normalize = QCheckBox("Dynamic normalization")
        self.duck = QCheckBox("Duck music under V1 sound")
        form.addRow(self.normalize)
        form.addRow(self.duck)
        actions(("Apply audio mix",self.apply_mix))
        actions(("Generate",self.generate),("Regenerate",lambda:self.generate(True))).setObjectName("PrimaryButton")
        actions(("Preview",studio.preview),("Export",studio.export))
        self.style_box.currentTextChanged.connect(self.defaults)
        self.defaults(self.style_box.currentText())
        for field in vars(self).values():
            if isinstance(field,(QSpinBox,QSlider,QDoubleSpinBox)):
                field.valueChanged.connect(self.changed)
            elif isinstance(field,QCheckBox):
                field.toggled.connect(self.changed)
        self.style_box.currentTextChanged.connect(self.changed)

    def changed(self,*args):
        self.st.dirty = True

    def defaults(self,name):
        self.custom.setVisible(name=="Custom")
        style = STYLES[name]
        for field,key in [(self.freq,"transitions"),(self.fx,"effects"),(self.camera,"motion"),
                          (self.ramp,"ramp"),(self.minimum,"minimum"),(self.maximum,"maximum")]:
            field.setValue(getattr(style,key))

    def arrange(self):
        w = self.st.w
        if not w._video_infos:
            raise ValueError("Add videos before arranging sources.")
        dialog = QDialog(w)
        dialog.setWindowTitle("Drag videos into playback order")
        dialog.resize(430,360)
        layout = QVBoxLayout(dialog)
        items = QListWidget()
        items.setDragDropMode(QAbstractItemView.InternalMove)
        layout.addWidget(items)
        for i,v in enumerate(w._video_infos):
            entry = QListWidgetItem(Path(v.path).name,items)
            entry.setToolTip(v.path)
            entry.setData(Qt.UserRole,i)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec():
            w._video_infos = [w._video_infos[items.item(i).data(Qt.UserRole)] for i in range(items.count())]
            self.order.setChecked(True)
            self.st.dirty = True
            w._refresh_video_list()

    def waveform(self):
        if self.st.switch.isChecked():
            self.st.switch.setChecked(False)
            return
        wave = self.st.w._waveform_widget
        wave.setVisible(wave.isHidden())

    def refresh(self):
        a = self.st.w._audio_analysis
        self.report.clear()
        if not a:
            self.summary.setText("Import music or select a master in Bin.")
            return
        confident = sum(p>=.65 for p in a.beat_confidence)
        bpm = f"{a.bpm:.1f} BPM" if confident else "Tempo uncertain"
        self.summary.setText(f"{Path(a.path).name} · {bpm} · {a.duration:.2f} s\n{len(a.beat_times)} grid beats · {confident} strong detections")
        lines = [f"Beat confidence {a.confidence.get('beats',0):.0%} · {len(a.onset_times)} onsets",
                 f"Estimated kicks {len(a.kicks)} · snares {len(a.snares)}",
                 f"Silences {len(a.silence)} · tempo changes {len(a.rhythm_changes)}","Estimated sections"]
        for s in a.sections:
            label = "Climax" if s.get("climax") else s["kind"]
            lines.append(f"{s['start']:.1f}s  {label}  ·  {s.get('confidence',0):.0%}")
        if a.silence:
            lines.append("Silence (s) " + ", ".join(f"{left:g}–{right:g}" for left,right in a.silence[:12]))
        lines.append("Strong beat times (s)")
        lines.append(", ".join(f"{t:.3f}" for t,p in zip(a.beat_times,a.beat_confidence) if p>=.65))
        self.report.setPlainText("\n".join(lines))

    def analyze(self):
        w = self.st.w
        if not w._audio_analysis:
            return w._on_add_music()
        path = w._audio_analysis.path
        def work(progress_cb,log_cb,cancel_event):
            return analyze_audio(path,progress_cb,cancel_event)
        def done(result):
            w._audio_analysis = result
            w._waveform_widget.set_audio(result)
            w._waveform_widget.set_edit_plan(w._edit_plan)
            self.st.dirty = True
            self.refresh()
        w._start_worker(work,done)

    def mix(self):
        return dict(music=self.music.value(),original=self.original.value(),
                    fade_in=self.fade_in.value(),fade_out=self.fade_out.value(),
                    crossfade=self.crossfade.value(),normalize=self.normalize.isChecked(),
                    duck=self.duck.isChecked())

    def apply_mix(self):
        if not self.st.t._plan:
            raise ValueError("Generate a timeline first.")
        self.st.commit(replace(self.st.t._plan,mix=self.mix(),edited=True))

    def generate(self,again=False):
        st,w = self.st,self.st.w
        if not w._video_infos or not w._audio_analysis:
            raise ValueError("Import video and music first.")
        if self.minimum.value()>self.maximum.value():
            raise ValueError("Minimum shot length exceeds maximum.")
        name = self.style_box.currentText()
        if again and self.fixed.isChecked():
            self.seed.setValue((self.seed.value()+1)%2147483647)
        if not self.fixed.isChecked():
            self.seed.setValue(secrets.randbelow(2147483647))
        seed = self.seed.value()
        mix = self.mix()
        slow = self.slow.isChecked()
        previous = w._edit_plan
        opts = replace(w._music.snapshot(),beat=self.sync.value(),motion=self.camera.value(),
                       spacing=(self.low.value(),self.mid.value(),self.high.value()),
                       custom_move=self.movement.currentData(),custom_slow=self.slow_rate.value(),
                       effects=self.fx.value(),ramp=self.ramp.value(),ordered=self.order.isChecked(),
                       minimum=self.minimum.value(),maximum=self.maximum.value(),
                       quality=self.quality.value(),transitions=self.freq.value(),
                       romantic=STYLES[name].priority if name!="Custom" else int(w._music.romantic.value()))
        if name=="Custom":
            opts = replace(opts,interval=0)
        if st.smart.enabled.isChecked():
            opts=replace(opts,smart_weight=st.smart.weight.value(),crop=True)
        mode = w._current_transition_id() if name=="Custom" else "auto"
        duration = w._current_trans_duration()
        audio = w._audio_analysis

        def work(progress_cb,log_cb,cancel_event):
            analysis = audio if audio.features else analyze_audio(audio.path,cancel_event=cancel_event)
            clips = w._scan_scenes(progress_cb,log_cb,cancel_event)
            progress_cb("Scheduling shots and music cues",.9)
            plan = generate(analysis,clips,name,opts,seed,mix,previous,mode,duration,slow,cancel_event)
            validate(plan)
            progress_cb("Timeline ready",1.)
            return analysis,plan

        def done(result):
            analysis,plan = result
            w._audio_analysis = analysis
            w._waveform_widget.set_audio(analysis)
            w._plan_seed_counter = seed
            # Preserve global controls so Generate with the same seed is repeatable.
            if name=="Social Media Reels":
                w._aspect_combo.setCurrentText("9:16")
            w._beat_fx_check.setChecked(True)
            st.switch.setChecked(False)
            st.commit(plan)
            self.refresh()
            w._set_status(f"{name} · {len(plan.segments)} shots · seed {seed}",1.)

        w._start_worker(work,done)
