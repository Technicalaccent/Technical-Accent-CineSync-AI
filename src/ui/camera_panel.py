"""Camera settings are snapshotted on the GUI thread before rendering."""
from dataclasses import replace
import os
import tempfile
import wave

from PySide6.QtCore import Signal, Qt
from PySide6.QtWidgets import (QFrame, QLabel, QVBoxLayout, QFormLayout, QComboBox,
    QPushButton, QCheckBox, QDoubleSpinBox, QDialog, QDialogButtonBox, QListWidget,
    QListWidgetItem, QSizePolicy)
from ..camera import Camera, MOVES, PROFILES
from ..models import EditSegment, EditPlan, ExportSettings
from ..renderer import render_edit_plan


class CameraPanel(QFrame):
    changed = Signal()
    audition = Signal()

    def __init__(self, preset):
        super().__init__()
        self.setObjectName("PanelCard")
        self.selected = ()
        self.plan = None
        box = QVBoxLayout(self)
        title = QLabel("Camera Motion")
        title.setObjectName("SectionTitle")
        box.addWidget(title)
        self.enable = QCheckBox("Enable camera effects")
        box.addWidget(self.enable)
        self.mode = QComboBox()
        self.mode.addItem("Automatic • music & preset", "auto")
        self.mode.addItem("Random movement", "random")
        for key,label in MOVES.items():
            self.mode.addItem(label,key)
        self.mode.setMinimumContentsLength(10)
        self.mode.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.mode.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Fixed)
        box.addWidget(self.mode)
        form = QFormLayout()
        box.addLayout(form)
        def control(name, low, high, step, suffix):
            field = QDoubleSpinBox()
            field.setRange(low, high)
            field.setDecimals(0 if step >= 1 else 2)
            field.setSingleStep(step)
            field.setSuffix(suffix)
            field.setKeyboardTracking(False)
            form.addRow(name,field)
            field.valueChanged.connect(self.notify)
            return field
        self.intensity = control("Intensity",0,100,5," %")
        self.speed = control("Speed",.35,2,.05," ×")
        self.speed.setToolTip("Adjust peak speed while keeping the move centred on its cue.")
        self.duration = control("Duration",.25,8,.25," s")
        self.frequency = control("Clip frequency",0,100,5," %")
        self.frequency.setToolTip("Share of eligible clips, rounded up. Use 100% for every selected clip.")
        self.blur = control("Motion blur",0,100,5," %")
        self.blur.setToolTip("Directional shutter sampling for camera travel and rotation.")
        self.sync = QCheckBox("Sync to bass and strong beats")
        box.addWidget(self.sync)
        for widget in (self.sync,self.enable):
            widget.toggled.connect(self.notify)
        self.mode.currentIndexChanged.connect(self.notify)
        self.scope = QPushButton("All clips • choose clips…")
        self.scope.clicked.connect(self.choose)
        box.addWidget(self.scope)
        self.preview = QPushButton("Preview camera on one clip")
        self.preview.clicked.connect(self.audition.emit)
        box.addWidget(self.preview)
        reset = QPushButton("Reset to preset defaults")
        reset.clicked.connect(lambda: self.reset(self.preset))
        box.addWidget(reset)
        note = QLabel("2D simulations only. Preview uses the first eligible clip at full frequency. Choose clips after Auto Edit.")
        note.setWordWrap(True)
        note.setObjectName("MutedLabel")
        box.addWidget(note)
        self.reset(preset)
        self.timeline(None)

    def notify(self):
        self.preview.setEnabled(self.enable.isChecked() and self.intensity.value()>0)
        self.changed.emit()

    def reset(self, preset):
        self.preset = preset
        base,_,strength,speed,freq = PROFILES[preset]
        self.blockSignals(True)
        self.enable.setChecked(bool(base))
        self.mode.setCurrentIndex(0)
        self.intensity.setValue(strength)
        self.speed.setValue(speed)
        self.duration.setValue(3)
        self.frequency.setValue(freq)
        self.blur.setValue(30)
        self.sync.setChecked(True)
        self.selected = ()
        self.scope.setText("All clips • choose clips…")
        self.blockSignals(False)
        self.notify()

    def timeline(self, plan):
        self.plan = plan
        self.scope.setEnabled(bool(plan))
        if not plan or any(i >= len(plan.segments) for i in self.selected):
            self.selected = ()
            self.scope.setText("All clips • choose clips…")

    def choose(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Camera • timeline clips")
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("Check timeline positions. None checked means all clips."))
        items = QListWidget()
        layout.addWidget(items)
        for s in self.plan.segments:
            item = QListWidgetItem(f"{s.index+1}   {s.timeline_start:.2f}s   {os.path.basename(s.source_path)}",items)
            item.setCheckState(Qt.Checked if s.index in self.selected else Qt.Unchecked)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec():
            self.selected = tuple(i for i in range(items.count()) if items.item(i).checkState()==Qt.Checked)
            self.scope.setText(f"{len(self.selected)} clips • edit selection…" if self.selected else "All clips • choose clips…")
            if self.selected:
                self.frequency.setValue(100)
            self.notify()

    def snapshot(self, seed):
        return Camera(self.enable.isChecked(), self.mode.currentData(), int(self.intensity.value()),
                      self.speed.value(), self.duration.value(), int(self.frequency.value()),
                      int(self.blur.value()), self.sync.isChecked(), self.selected, seed)


def audition_task(src, config, preset, aspect, gpu, path, bpm, visual=False):
    """Short silent preview using the actual selected source and its local beat grid."""
    def render(progress_cb, log_cb, cancel_event):
        duration = min(src.timeline_duration, max(1., config.duration))
        def local(values):
            return [t-src.timeline_start for t in values if t < src.timeline_start+duration]
        seg = replace(src, index=0, timeline_start=0, timeline_end=duration,
                      edits={},beat_effects=[], transition_to_next="cut", segment_beats=local(src.segment_beats),
                      bass_hits=local(src.bass_hits), strong_beats=local(src.strong_beats))
        with tempfile.TemporaryDirectory() as tmp:
            silence = os.path.join(tmp,"silence.wav")
            with wave.open(silence,"wb") as audio:
                audio.setparams((1,2,24000,0,"NONE",""))
                audio.writeframes(bytes(2*round(duration*24000)))
            plan = EditPlan(preset,silence,duration,bpm,[seg])
            settings = ExportSettings(path,aspect_ratio=aspect,use_gpu=gpu,is_preview=True,
                        apply_color_grade=False,
                        visual=replace(config,frequency=100) if visual else None,
                        camera=None if visual else replace(config,selected=(),frequency=100))
            return render_edit_plan(plan,settings,progress_cb,log_cb,cancel_event)
    return render
