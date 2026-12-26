"""Local strip browser and per-shot inspector."""
from pathlib import Path
from PySide6.QtWidgets import *
from PySide6.QtCore import Qt,QTimer,QSize,QMimeData
from PySide6.QtGui import QDrag,QPixmap,QIcon,QColor
from ..catalog import CATALOG,CATEGORIES,description,recommended,LABELS
from .timeline_widget import MIME


class Items(QListWidget):
    def startDrag(self,actions):
        if not self.currentItem():return
        mime=QMimeData()
        mime.setData(MIME,self.currentItem().data(Qt.UserRole).encode())
        drag=QDrag(self)
        drag.setMimeData(mime)
        drag.setPixmap(self.currentItem().icon().pixmap(96,54))
        drag.exec(Qt.CopyAction)


class Library(QWidget):
    def __init__(self,studio):
        super().__init__()
        self.studio=studio
        self.setMinimumWidth(250)
        self.setMaximumWidth(440)
        box=QVBoxLayout(self)
        self.query=QLineEdit(placeholderText="Search local effects")
        self.group=QComboBox()
        self.group.addItems(["All effects","Favorites","Recently used","Recommended"]+list(CATEGORIES))
        self.list=Items()
        self.list.setIconSize(QSize(84,48))
        self.list.setDragEnabled(True)
        self.list.setTextElideMode(Qt.ElideRight)
        self.display=QLabel()
        self.display.setAlignment(Qt.AlignCenter)
        self.display.setFixedHeight(90)
        self.note=QLabel()
        self.note.setWordWrap(True)
        self.note.setMinimumHeight(56)
        for w in [self.query,self.group,self.list,self.display,self.note]:box.addWidget(w)
        self.star=QPushButton()
        self.apply=QPushButton("Apply to selection")
        line=QHBoxLayout()
        line.addWidget(self.star);line.addWidget(self.apply)
        box.addLayout(line)
        row=QHBoxLayout()
        for title,fn in [("Finishing stack",studio.finishing),("Apply pack",studio.pack)]:
            button=QPushButton(title)
            button.clicked.connect(lambda _,f=fn:studio.guard(f))
            row.addWidget(button)
        box.addLayout(row)
        self.star.clicked.connect(self.favorite)
        self.apply.clicked.connect(lambda:studio.edit("effect",self.uid()))
        self.query.textChanged.connect(self.refresh)
        self.group.currentIndexChanged.connect(self.refresh)
        self.list.currentRowChanged.connect(self.describe)
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.animate)
        self.frame=0
        self.pix={}
        self.refresh()

    def showEvent(self,e):
        self.refresh()
        self.timer.start(115)

    def hideEvent(self,e):
        self.timer.stop()

    def uid(self):
        item=self.list.currentItem()
        return item.data(Qt.UserRole) if item else None

    def favorite(self):
        key=self.uid()
        fav=self.studio.prefs.setdefault("favorites",[])
        if key in fav:fav.remove(key)
        elif key:fav.append(key)
        self.studio.remember()
        if self.group.currentIndex()==1:self.refresh()
        else:self.describe()

    def describe(self):
        key=self.uid()
        self.note.setText(description(key) if key else "No matching effects.")
        self.star.setText("Unfavorite" if key in self.studio.prefs.get("favorites",[]) else "Favorite")
        for w in [self.apply,self.star]:w.setEnabled(bool(key))
        self.display.clear()

    def refresh(self):
        prev=self.uid()
        self.list.clear()
        n=self.group.currentIndex()
        prefs=self.studio.prefs
        keys=CATALOG
        if n==1:keys=prefs.get("favorites",[])
        if n==2:keys=prefs.get("used",[])
        if n==3:keys=recommended(self.studio.w._preset_combo.currentText())
        for k in dict.fromkeys(keys):
            if k not in CATALOG:continue
            name,groups=CATALOG[k]
            if (n>=4 and n-4 not in groups) or self.query.text().lower() not in (name+" "+k).lower():continue
            item=QListWidgetItem(name,self.list)
            item.setSizeHint(QSize(210,54))
            item.setToolTip(description(k))
            item.setData(Qt.UserRole,k)
            if k==prev:self.list.setCurrentItem(item)
        if not self.uid():self.list.setCurrentRow(0)
        self.describe()

    def animate(self):
        self.frame=(self.frame+1)%16
        for i in range(self.list.count()):
            item=self.list.item(i)
            current=item==self.list.currentItem()
            if not current and not self.list.visualItemRect(item).intersects(self.list.viewport().rect()):continue
            key=item.data(Qt.UserRole)
            if key not in self.pix:
                if len(self.pix)>24:self.pix.pop(next(iter(self.pix)))
                self.pix[key]=QPixmap(str(Path(__file__).resolve().parents[2]/"assets"/"effects"/(key+".jpg")))
            pic=self.pix[key].copy(0,90*self.frame,160,90)
            item.setIcon(QIcon(pic))
            if current:self.display.setPixmap(pic)


def panel(w,title):
    dlg=QDialog(w)
    dlg.setWindowTitle(title)
    dlg.resize(420,min(670,w.screen().availableGeometry().height()-70))
    layout=QVBoxLayout(dlg)
    area=QScrollArea()
    area.setWidgetResizable(True)
    inner=QWidget()
    form=QFormLayout(inner)
    form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
    area.setWidget(inner)
    layout.addWidget(area)
    buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
    buttons.accepted.connect(dlg.accept)
    buttons.rejected.connect(dlg.reject)
    layout.addWidget(buttons)
    return dlg,form


def number(form,title,value,lo,hi,step=1):
    x=QDoubleSpinBox()
    x.setDecimals(3 if step<1 else 0)
    x.setRange(lo,hi)
    x.setSingleStep(step)
    x.setValue(value)
    form.addRow(title,x)
    return x


def choice(form,title,values,val):
    x=QComboBox()
    x.addItems(values)
    x.setCurrentText(str(val))
    form.addRow(title,x)
    return x


def inspector(st,s):
    w=st.w
    dlg,f=panel(w,f"Clip {s.index+1}   /   Properties")
    e=dict(s.edits)
    plan=w._edit_plan
    f.addRow(QLabel(f"{s.timeline_start:.3f} – {s.timeline_end:.3f} s   ·   Clip-relative animation"))
    fields={}
    def add(k,label,value,lo,hi,step=1):
        fields[k]=number(f,label,e.get(k,value),lo,hi,step)
    add("start","Start (s)",0,0,s.timeline_duration,.05)
    add("end","End (s)",s.timeline_duration,0,s.timeline_duration,.05)
    ease=choice(f,"Interpolation",["Smooth","Linear","Ease in","Ease out"],e.get("ease","Smooth"))
    for k,value,lo,hi in [("scale",100,100,200),("rotation",0,-30,30),("glow",0,0,100),("mix",100,0,100)]:
        add(k,k.title()+" start",value,lo,hi)
        add("end_"+k,k.title()+" end",e.get(k,value),lo,hi)
    add("pan_x","Horizontal %",0,-100,100)
    add("pan_y","Vertical %",0,-100,100)
    add("alpha","Picture opacity %",100,0,100)
    cam=s.index in plan.camera_marks
    keys=list(plan.visual_marks.get(s.index,()))
    cfg=(w._visual if keys else w._camera)
    if cam or keys:
        add("intensity","Intensity %",cfg.intensity.value(),0,100)
        add("speed","Animation speed",cfg.speed.value(),.35,2,.05)
        add("duration","Duration (s)",cfg.duration.value(),.08,12,.05)
        sync=QCheckBox("Sync animation to beats")
        sync.setChecked(e.get("sync",cfg.sync.isChecked()))
        f.addRow(sync)
    if cam:
        add("blur","Motion blur %",w._camera.blur.value(),0,100)
        off=QCheckBox("Remove camera movement")
        f.addRow(off)
    if keys:
        add("opacity","VFX opacity %",w._visual.opacity.value(),0,100)
        add("density","Particle density %",w._visual.density.value(),1,100)
        pos=choice(f,"Overlay position",[w._visual.position.itemText(i) for i in range(w._visual.position.count())],e.get("position",w._visual.position.currentText()))
        tint=QPushButton(e.get("color",w._visual.color) or "Native colors")
        def pick():
            c=QColorDialog.getColor(QColor(tint.text()),dlg)
            if c.isValid():tint.setText(c.name())
        tint.clicked.connect(pick)
        f.addRow("Overlay tint",tint)
        layers=QListWidget()
        layers.setFixedHeight(105)
        layers.setDragDropMode(QAbstractItemView.InternalMove)
        for key in keys:QListWidgetItem(LABELS[key],layers).setData(Qt.UserRole,key)
        f.addRow("Drag to reorder",layers)
        remove=QPushButton("Remove selected layer")
        remove.clicked.connect(lambda:layers.takeItem(layers.currentRow()))
        f.addRow(remove)
    if s.transition_to_next!="cut" and s.index+1<len(plan.segments):
        dur=number(f,"Transition (s)",s.transition_duration,.08,3,.05)
        strength=number(f,"Transition %",100*e.get("transition_intensity",w._current_trans_intensity()),0,100)
    else:dur=None
    if not dlg.exec():return
    e.update({k:v.value() for k,v in fields.items()})
    if e["end"]<=e["start"]:raise ValueError("End must follow start.")
    e["ease"]=ease.currentText()
    if cam or keys:e["sync"]=sync.isChecked()
    if cam and off.isChecked():e["camera"]=""
    if keys:
        e["vfx"]=[layers.item(i).data(Qt.UserRole) for i in range(layers.count())]
        e["position"]=pos.currentText()
        e["color"]=tint.text() if tint.text().startswith("#") else ""
    if dur:e["transition_intensity"]=strength.value()/100
    st.edit("paste",(e,s.transition_to_next,dur.value() if dur else 0,s.beat_effects))
