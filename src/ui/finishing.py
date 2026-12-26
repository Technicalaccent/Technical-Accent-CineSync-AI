"""Clip finishing controls. Edits are committed through Studio's undoable plan snapshots."""
from copy import deepcopy
import json
from pathlib import Path
import cv2 as cv
import numpy as np
from PySide6.QtCore import Qt,QSize,QTimer
from PySide6.QtGui import QIcon,QImage,QPixmap
from PySide6.QtWidgets import (QDialog,QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,QListWidget,
    QListWidgetItem,QComboBox,QCheckBox,QLineEdit,QPushButton,QLabel,QScrollArea,QAbstractItemView,
    QFileDialog,QTabWidget)
from .library import panel,number,choice
from ..cinema import REGISTRY,EASING,Stack,node,validate,curve,PULSE
from ..grading import LOOKS,SIGNED,POSITIVE,signature
from ..models import TRANSITION_LABELS,EditSegment
from ..velocity import MODES
from ..packs import PACKS,finish


def pack(st):
    if not st.t._plan:
        raise ValueError("Generate a sequence first.")
    dlg,form=panel(st.w,"Cinematic pack · unlocked shots")
    preset=choice(form,"Pack",list(PACKS),next(iter(PACKS)))
    strength=number(form,"Strength %",75,0,100)
    rate=number(form,"Accent frequency %",65,0,100)
    interval=number(form,"Cooldown (s)",1.5,.5,30,.1)
    form.addRow(QLabel("Replaces earlier pack nodes. Locked and protected shots stay intact."))
    if dlg.exec():
        name=preset.currentText()
        plan=finish(st.t._plan,st.w._audio_analysis,name,st.w._plan_seed_counter,
                    rate.value()/100,interval.value(),strength.value()/100,st.w._visual.reduced.isChecked())
        if name=="Social Media Viral":st.w._aspect_combo.setCurrentText("9:16")
        st.commit(plan)


def thumbnail(uid):
    y,x=np.mgrid[:54,:96]
    frame=np.stack((50+x*2,45+y*3,190-x),axis=2).astype(np.uint8)
    cv.circle(frame,(62,18),12,(120,224,255),-1)
    for j in range(9):
        cv.rectangle(frame,(j*12,30+j%3*4),(j*12+9,54),(36,26,20),-1)
    if uid not in ("grade/Cube LUT","grade/Manual"):
        shot=EditSegment(0,"thumb","",0,0,1,0,1,edits={"stack":[node(uid)]})
        engine=Stack(None,shot,reduced=False)
        engine.render(np.roll(frame,9,1),0)
        frame=engine.render(frame,.03 if uid=="overlay/Impact light" else .55)
    return QIcon(QPixmap.fromImage(QImage(frame.data,96,54,frame.strides[0],QImage.Format_BGR888).copy()))


class DropStack(QListWidget):
    def __init__(self,owner):
        super().__init__(owner)
        self.owner=owner
        self.setDragDropMode(QAbstractItemView.DropOnly)
        self.setAcceptDrops(True)

    def dragEnterEvent(self,event):
        if event.source() is self.owner.library:event.acceptProposedAction()

    def dragMoveEvent(self,event):
        self.dragEnterEvent(event)

    def dropEvent(self,event):
        if event.source() is self.owner.library:
            event.setDropAction(Qt.CopyAction)
            event.accept()
            self.owner.st.guard(self.owner.add)


class Finishing(QDialog):
    def __init__(self,st,shot):
        super().__init__(st.w)
        self.st,self.shot=st,shot
        self.edits=deepcopy(shot.edits)
        self.nodes=deepcopy(self.edits.get("stack",[]))
        self.current=-1
        self.setWindowTitle("Finishing stack  /  Shot "+str(shot.index+1))
        screen=self.screen().availableGeometry()
        self.resize(min(980,screen.width()-32),min(680,screen.height()-60))
        root=QVBoxLayout(self)
        center=QHBoxLayout()
        root.addLayout(center,1)
        left=QVBoxLayout()
        center.addLayout(left,2)
        self.query=QLineEdit(placeholderText="Search finishing nodes")
        self.group=QComboBox()
        self.group.addItems(["All","Grade","Camera","Overlay","Favorites","Recent"])
        self.library=QListWidget()
        self.library.setIconSize(QSize(64,36))
        for w in (self.query,self.group,self.library):left.addWidget(w)
        self.query.textChanged.connect(self.refresh)
        self.group.currentTextChanged.connect(self.refresh)
        self.library.itemDoubleClicked.connect(lambda _:self.st.guard(self.add))
        self.buttons(left,[("Add",self.add),("Favorite",self.favorite)])
        mid=QVBoxLayout()
        center.addLayout(mid,2)
        mid.addWidget(QLabel("Stack · rendered top to bottom"))
        self.library.setDragEnabled(True)
        self.library.setDefaultDropAction(Qt.CopyAction)
        self.list=DropStack(self)
        mid.addWidget(self.list)
        self.list.currentRowChanged.connect(self.select)
        self.buttons(mid,[("Up",lambda:self.shift(-1)),("Down",lambda:self.shift(1)),("Remove",self.remove)])
        self.buttons(mid,[("Reset node",self.reset),("Edit grade",self.grade)])
        self.tabs=QTabWidget()
        center.addWidget(self.tabs,3)
        form=self.page("Node")
        self.enabled=QCheckBox("Enabled")
        form.addRow(self.enabled)
        self.fields={}
        for key,label,v,lo,hi,step in [
            ("strength","Intensity",.8,0,1,.01),("opacity","Opacity",1,0,1,.01),
            ("start","Start (s)",0,0,shot.timeline_duration,.01),
            ("duration","Length (0 = rest)",0,0,shot.timeline_duration,.01),
            ("speed","Clock ×",1,.1,5,.1),("scale","Scale",1,1,2,.01),
            ("rotation","Rotation °",0,-45,45,.5),("seed","Noise seed",42,0,2147483647,1)]:
            self.fields[key]=number(form,label,v,lo,hi,step)
        self.direction=choice(form,"Motion",["Forward","Opposite"],"Forward")
        self.ease=choice(form,"Easing",EASING,"Smoothstep")
        self.blend=choice(form,"Blend",["Normal","Screen","Multiply","Add"],"Normal")
        self.keys=QLineEdit()
        form.addRow("Strength keys",self.keys)
        hint=QLabel("Normalized time and strength pairs, e.g. [[0,0],[0.5,1],[1,0]]. Motion is 2D. Reduced flash follows Visual Effects.")
        hint.setWordWrap(True)
        form.addRow(hint)
        form=self.page("Cut")
        self.transitions=QComboBox()
        self.transitions.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        for key,title in TRANSITION_LABELS.items():
            if key not in ("auto","random"):self.transitions.addItem(title,key)
        last=shot.index==len(st.t._plan.segments)-1
        self.transitions.setCurrentIndex(self.transitions.findData("cut" if last else shot.transition_to_next))
        self.transitions.setEnabled(not last)
        form.addRow("To next shot",self.transitions)
        self.duration=number(form,"Seconds",shot.transition_duration or .5,.08,3,.01)
        self.power=number(form,"Intensity",self.edits.get("transition_intensity",st.w._current_trans_intensity()),0,1,.01)
        self.phase=choice(form,"Pulse easing",EASING,self.edits.get("transition_ease","Smoothstep"))
        self.transitions.currentIndexChanged.connect(self.cut_changed)
        self.cut_changed()
        form=self.page("Time")
        vel=self.edits.get("velocity",{})
        self.mode=choice(form,"Playback",MODES,vel.get("mode","Normal"))
        self.rife=QCheckBox("Use registered RIFE midpoint · CPU")
        self.rife.setChecked(bool(vel.get("rife")))
        form.addRow(self.rife)
        self.hold=number(form,"Hold position",vel.get("hold",.5),0,1,.01)
        self.timing=choice(form,"Easing",EASING,vel.get("ease","Smoothstep"))
        self.map=QLineEdit(json.dumps(vel.get("keys",[[0,0],[.5,.2],[1,1]])))
        form.addRow("Position keys",self.map)
        self.mode.currentTextChanged.connect(self.time_changed)
        self.time_changed()
        note=QLabel("Velocity uses normalized time and source position. Nonlinear modes mute this shot’s V1 sound. Use Edit → Trim source for pitch-preserving constant speed (25–200% picture).")
        note.setWordWrap(True)
        form.addRow(note)
        self.buttons(root,[("Apply",self.commit),("Apply + preview",lambda:self.commit(True)),
                           ("Before",self.before),("Cancel",self.reject)])
        self.icons={}
        self.refresh()
        self.relist(0)
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.bake)
        self.timer.start(35)

    def time_changed(self):
        mode=self.mode.currentText()
        self.rife.setEnabled(mode not in ("Normal","Freeze","Reverse"))
        self.map.setEnabled(mode=="Custom velocity")
        self.hold.setEnabled(mode=="Freeze")
        self.timing.setEnabled(mode in ("Custom velocity","Boomerang"))

    def cut_changed(self):
        key=self.transitions.currentData()
        self.phase.setEnabled(key in PULSE)
        self.duration.setEnabled(key!="cut")
        self.power.setEnabled(key in PULSE or key in ("film_burn","light_leak","spin","prism","rgb_glitch","zoom_in","zoom_out","whip_pan","cross_zoom","radial_blur","motion_blur","tunnel_zoom","dreamy_blur","cinematic_blur"))

    def buttons(self,parent,items):
        row=QHBoxLayout()
        parent.addLayout(row)
        for label,fn in items:
            b=QPushButton(label)
            b.clicked.connect(lambda _,f=fn:self.st.guard(f))
            row.addWidget(b)

    def page(self,title):
        area=QScrollArea()
        area.setWidgetResizable(True)
        self.tabs.addTab(area,title)
        body=QWidget()
        area.setWidget(body)
        form=QFormLayout(body)
        form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        return form

    def refresh(self):
        if hasattr(self,"timer"):self.timer.start()
        self.library.clear()
        group=self.group.currentText()
        prefs=self.st.prefs
        keys=prefs.get("finRecent",[]) if group=="Recent" else REGISTRY
        for key in keys:
            if key not in REGISTRY or self.query.text().lower() not in key.lower():continue
            if group=="Favorites" and key not in prefs.get("finFav",[]):continue
            if group not in ("Favorites","Recent","All",REGISTRY[key]):continue
            item=QListWidgetItem(key.split("/")[1],self.library)
            item.setData(Qt.UserRole,key)
            if key in self.icons:item.setIcon(self.icons[key])
        self.library.setCurrentRow(0)

    def bake(self):
        for i in range(self.library.count()):
            item=self.library.item(i)
            key=item.data(Qt.UserRole)
            if key not in self.icons:
                self.icons[key]=thumbnail(key)
                item.setIcon(self.icons[key])
                return
        self.timer.stop()

    def favorite(self):
        if not self.library.currentItem():return
        key=self.library.currentItem().data(Qt.UserRole)
        fav=self.st.prefs.setdefault("finFav",[])
        if key in fav:fav.remove(key)
        else:fav.append(key)
        self.st.remember()
        self.refresh()


    def save_current(self):
        if self.current<0:return
        n=self.nodes[self.current]
        keys=json.loads(self.keys.text())
        curve(keys,0,self.ease.currentText())
        n.update({k:f.value() for k,f in self.fields.items()})
        n.update(enabled=self.enabled.isChecked(),direction=1-2*self.direction.currentIndex(),
                 blend=self.blend.currentText(),ease=self.ease.currentText(),keys=keys)

    def select(self,row):
        try:self.save_current()
        except Exception as exc:
            self.list.blockSignals(True)
            self.list.setCurrentRow(self.current)
            self.list.blockSignals(False)
            self.st.guard(lambda: self.save_current())
            return
        self.current=row
        self.tabs.setTabEnabled(0,row>=0)
        if row<0:return
        n=self.nodes[row]
        self.enabled.setChecked(n["enabled"])
        self.direction.setCurrentIndex(int(n["direction"]<0))
        self.ease.setCurrentText(n["ease"])
        self.blend.setCurrentText(n["blend"])
        self.keys.setText(json.dumps(n["keys"]))
        moving=n["id"].startswith("move/")
        name=n["id"].split("/")[1]
        self.direction.setEnabled(moving and (name not in ("Push in","Pull out","Slow zoom","Snap zoom","Crash zoom","Breathing")
                                  or n["rotation"]!=0))
        for key,f in self.fields.items():
            f.setValue(n[key])
            if key in ("rotation","scale"):f.setEnabled(moving)
            if key=="seed":f.setEnabled(name in ("Grain","Film dust","Scratches","Bokeh field","Analog noise") or n["id"].startswith("grade/"))
            if key=="speed":f.setEnabled(moving or n["id"].split("/")[1] in
                ("Warm leak","Edge burn","Lens star","Film dust","Bokeh field","Scratches","Grain","Analog noise"))

    def relist(self,row):
        self.current=-1
        self.list.blockSignals(True)
        self.list.clear()
        self.list.addItems([n["id"] for n in self.nodes])
        self.list.setCurrentRow(min(row,len(self.nodes)-1))
        self.list.blockSignals(False)
        self.select(self.list.currentRow())

    def add(self):
        self.save_current()
        if not self.library.currentItem():return
        if len(self.nodes)>=12:raise ValueError("Twelve nodes maximum.")
        n=node(self.library.currentItem().data(Qt.UserRole))
        if n["id"]=="grade/Cube LUT":
            path=QFileDialog.getOpenFileName(self,"Import LUT","","3D LUT (*.cube)")[0]
            if not path:return
            signature(path)
            n["lut"]=path
        if n["id"]=="overlay/Impact light" and self.st.w._visual.reduced.isChecked():
            raise ValueError("Reduced flash is on. Impact light is suppressed.")
        self.nodes.append(n)
        self.relist(len(self.nodes)-1)
        self.tabs.setCurrentIndex(0)
        if n["id"]=="grade/Manual":self.grade()

    def grade(self):
        if self.current<0 or not self.nodes[self.current]["id"].startswith("grade/"):
            raise ValueError("Select a grade in the stack.")
        n=self.nodes[self.current]
        defaults=LOOKS.get(n["id"].split("/")[1],{})
        dlg,form=panel(self,"Color adjustments")
        fields={k:number(form,k.title(),n["params"].get(k,defaults.get(k,0)),
                         -100 if k in SIGNED else 0,100) for k in SIGNED+POSITIVE}
        if dlg.exec():n["params"]={k:f.value() for k,f in fields.items()}

    def shift(self,delta):
        self.save_current()
        i=self.current
        j=i+delta
        if i>=0 and 0<=j<len(self.nodes):
            self.nodes.insert(j,self.nodes.pop(i))
            self.relist(j)

    def reset(self):
        if self.current<0:return
        old=self.nodes[self.current]
        self.nodes[self.current]=node(old["id"],**{k:old[k] for k in ("lut","pack") if k in old})
        self.relist(self.current)

    def remove(self):
        if self.current>=0:
            self.nodes.pop(self.current)
            self.relist(self.current)

    def before(self):
        self.reject()
        self.st.preview(True,True)

    def commit(self,preview=False):
        self.save_current()
        validate(self.nodes)
        if any(n["enabled"] and n["start"]>=self.shot.timeline_duration for n in self.nodes):
            raise ValueError("Start each active node before the shot ends.")
        self.edits["stack"]=self.nodes
        mode=self.mode.currentText()
        if mode=="Normal":self.edits.pop("velocity",None)
        else:
            keys=json.loads(self.map.text()) if mode=="Custom velocity" else []
            if keys:curve(keys,0,self.timing.currentText())
            elif mode=="Custom velocity":raise ValueError("Enter position keys.")
            self.edits["velocity"]=dict(mode=mode,hold=self.hold.value(),keys=keys,ease=self.timing.currentText())
            if self.rife.isEnabled() and self.rife.isChecked():
                if "RIFE midpoint" not in self.st.enhance.registry.entries():
                    raise ValueError("Register RIFE in AI Enhance first.")
                self.edits["velocity"]["rife"]=True
        key=self.transitions.currentData() or "cut"
        self.edits.update(transition_intensity=self.power.value(),transition_ease=self.phase.currentText())
        plan=self.st.t._plan
        self.st.edit("paste",(self.edits,key,self.duration.value() if key!="cut" else 0,
                              self.shot.beat_effects),[self.shot.index])
        if self.st.t._plan is plan:return
        recent=[n["id"] for n in reversed(self.nodes)]+self.st.prefs.get("finRecent",[])
        self.st.prefs["finRecent"]=list(dict.fromkeys(recent))[:24]
        self.st.remember()
        self.accept()
        if preview:QTimer.singleShot(0,lambda:self.st.preview(True,False,key!="cut"))

