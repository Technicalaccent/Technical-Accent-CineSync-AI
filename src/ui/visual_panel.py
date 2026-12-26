"""Visual settings for the existing scrollable inspector."""
from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QFrame,QVBoxLayout,QFormLayout,QLabel,QCheckBox,QComboBox,
    QPushButton,QColorDialog,QDoubleSpinBox,QSizePolicy,QHBoxLayout)
from ..visual import Visual, LIBRARY, LABELS, STYLES, compatible, PARTICLES


class VisualPanel(QFrame):
    changed = Signal()
    audition = Signal()

    def __init__(self,preset):
        super().__init__()
        self.setObjectName("PanelCard")
        self.updating = True
        box = QVBoxLayout(self)
        title = QLabel("Visual Effects")
        title.setObjectName("SectionTitle")
        box.addWidget(title)
        self.enable = QCheckBox("Enable visual effects")
        self.reduced = QCheckBox("Reduced flash")
        self.reduced.setToolTip("Softens bright accents and disables beat flashes and rhythmic brightness pulses while VFX is enabled. Does not filter flashes in source footage.")
        box.addWidget(self.enable)
        box.addWidget(self.reduced)
        def combo(title):
            field = QComboBox()
            field.setMinimumContentsLength(9)
            field.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            field.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed)
            field.setAccessibleName(title)
            box.addWidget(QLabel(title))
            box.addWidget(field)
            return field
        self.category = combo("Category")
        self.category.addItems(["All",*LIBRARY])
        self.mode = combo("Primary effect")
        self.extra = [combo("Second layer"),combo("Third layer")]
        for field in self.extra:
            field.addItem("None","")
            for k,v in LABELS.items():
                field.addItem(v,k)
            field.currentIndexChanged.connect(self.notify)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setObjectName("MutedLabel")
        box.addWidget(self.note)
        form = QFormLayout()
        box.addLayout(form)
        def spin(name,low,high,step,unit):
            field = QDoubleSpinBox()
            field.setRange(low,high)
            field.setDecimals(0 if step>=1 else 2)
            field.setSingleStep(step)
            field.setSuffix(unit)
            field.setKeyboardTracking(False)
            form.addRow(name,field)
            field.valueChanged.connect(self.notify)
            return field
        self.intensity = spin("Intensity",0,100,5," %")
        self.opacity = spin("Opacity",0,100,5," %")
        self.duration = spin("Duration",.25,12,.25," s")
        self.speed = spin("Animation",.25,3,.05," ×")
        self.density = spin("Particle density",1,100,5," %")
        self.frequency = spin("Clip frequency",0,100,5," %")
        self.position = QComboBox()
        self.position.addItems(["Auto","Centre","Top","Bottom","Left","Right"])
        form.addRow("Position",self.position)
        self.position.currentIndexChanged.connect(self.notify)
        row = QHBoxLayout()
        self.tint = QPushButton("Effect color")
        self.tint.clicked.connect(self.choose_color)
        clear = QPushButton("Original color")
        clear.clicked.connect(lambda:self.colorize(""))
        row.addWidget(self.tint)
        row.addWidget(clear)
        box.addLayout(row)
        self.sync = QCheckBox("Sync to music")
        box.addWidget(self.sync)
        self.preview = QPushButton("Preview effect layers")
        self.preview.clicked.connect(self.audition.emit)
        box.addWidget(self.preview)
        reset = QPushButton("Reset visual effects")
        reset.clicked.connect(lambda:self.reset(self.preset))
        box.addWidget(reset)
        info = QLabel("Local 2D simulations. Preview plays one silent clip at full frequency. Choose None for both extra layers to isolate a manual effect.")
        info.setObjectName("MutedLabel")
        info.setWordWrap(True)
        box.addWidget(info)
        for toggle in (self.enable,self.reduced,self.sync):
            toggle.toggled.connect(self.notify)
        self.category.currentIndexChanged.connect(self.populate)
        self.mode.currentIndexChanged.connect(self.notify)
        self.reset(preset)

    def populate(self):
        self.mode.blockSignals(True)
        self.mode.clear()
        self.mode.addItem("Automatic • music & style","auto")
        self.mode.addItem("Random","random")
        for k,name in LIBRARY.get(self.category.currentText(),LABELS).items():
            self.mode.addItem(name,k)
        self.mode.blockSignals(False)
        self.notify()

    def choose_color(self):
        c = QColorDialog.getColor(QColor(self.color or "#ffcd67"),self,"Visual effect color")
        if c.isValid():
            self.colorize(c.name())

    def colorize(self,value):
        self.color = value
        self.tint.setText(value or "Effect color")
        self.notify()

    def notify(self):
        if self.updating:
            return
        primary = self.mode.currentData()
        keys = [primary] if primary in LABELS else []
        for field in self.extra:
            field.blockSignals(True)
            for i in range(1,field.count()):
                field.model().item(i).setEnabled(compatible(keys,field.itemData(i)))
            if field.currentData() and not compatible(keys,field.currentData()):
                field.setCurrentIndex(0)
            if field.currentData():
                keys.append(field.currentData())
            field.blockSignals(False)
        self.density.setEnabled(primary not in LABELS or bool(PARTICLES.intersection(keys)))
        self.note.setText("Up to three compatible layers. Automatic and random modes skip conflicting layers." if primary not in LABELS else
                          " + ".join(LABELS[k] for k in keys))
        self.preview.setEnabled(self.enable.isChecked() and self.intensity.value()>0 and self.opacity.value()>0)
        self.changed.emit()

    def reset(self,preset):
        self.preset = preset
        self.updating = True
        style = STYLES.get(preset)
        self.enable.setChecked(bool(style))
        self.reduced.setChecked(True)
        self.sync.setChecked(True)
        self.category.setCurrentIndex(0)
        self.populate()
        for field in self.extra:
            field.setCurrentIndex(0)
        self.intensity.setValue(style[-2] if style else 65)
        self.frequency.setValue(style[-1] if style else 65)
        self.opacity.setValue(80)
        self.duration.setValue(4)
        self.speed.setValue(1)
        self.density.setValue(55)
        self.position.setCurrentIndex(0)
        self.colorize("")
        self.updating = False
        self.notify()

    def snapshot(self,seed):
        return Visual(enabled=self.enable.isChecked(),mode=self.mode.currentData(),
                      layers=tuple(c.currentData() for c in self.extra if c.currentData()),
                      intensity=int(self.intensity.value()),opacity=int(self.opacity.value()),
                      duration=self.duration.value(),speed=self.speed.value(),density=int(self.density.value()),
                      frequency=int(self.frequency.value()),position=self.position.currentText(),color=self.color,
                      sync=self.sync.isChecked(),reduced=self.reduced.isChecked(),seed=seed,
                      category=self.category.currentText())
