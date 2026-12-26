"""Interactive layers sharing Studio history, beat snapping and the preview clock."""
from pathlib import Path
from PySide6.QtCore import Qt, QRect
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QToolButton, QLabel,
    QScrollArea, QInputDialog, QSlider)
from .. import tracks
from .bin_panel import MEDIA
from .library import panel, number, choice

ROW = 32
RULER = 23
ORDER = ("FX", "V3", "V2", "V1", "A1", "A2", "A3")


class Canvas(QWidget):
    def __init__(self, view):
        super().__init__()
        self.view = view
        self.st = view.st
        self.setFixedHeight(ROW*len(ORDER)+RULER)
        self.setAcceptDrops(True)
        self.press = None
        self.setToolTip("Drag to move · Drag either edge to trim · Double-click to inspect")

    def x(self, time):
        return round(time*self.width()/self.st.t._plan.music_duration)

    def time(self, x):
        return self.st.t._plan.music_duration*max(0, min(1, x/self.width()))

    def rect_for(self, clip):
        start = self.x(clip["start"])
        return QRect(start, ORDER.index(clip["lane"])*ROW+1+RULER,
                     max(1, self.x(clip["start"]+clip["length"])-start), ROW-2)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#101421"))
        plan = self.st.t._plan
        if not plan:
            p.setPen(QColor("#b5bfd6"))
            p.drawText(self.rect(), Qt.AlignCenter, "Build a sequence with Auto Edit to add layers")
            return
        step = next((s for s in (.1,.25,.5,1,2,5,10,30,60,120,300,600,1800) if self.x(s)>65),3600)
        p.setPen(QColor("#a7b4ce"))
        for i in range(int(plan.music_duration/step)+1):
            t = i*step
            x = self.x(t)
            if x < event.rect().left()-65 or x > event.rect().right():
                continue
            p.drawLine(x,14,x,RULER-1)
            p.drawText(x+4,15,f"{int(t//60):02}:{t%60:05.2f}")
        for j, lane in enumerate(ORDER):
            p.fillRect(0, ROW*j+1+RULER, self.width(), ROW-2, QColor("#1a2030"))
        for t in self.st.w._audio_analysis.beat_times:
            p.fillRect(self.x(t), RULER, 1, self.height(), QColor("#374054"))
        waves = {a["path"]:a["peaks"] for a in self.st.audio_bin}
        waves[plan.music_path] = self.st.w._audio_analysis.waveform_peaks

        def block(c, label, selected=False):
            r = self.rect_for(c)
            if not r.intersects(event.rect()):
                return
            lane = c["lane"]
            color = {"F":"#7349ac","V":"#305998","A":"#1d646b"}[lane[0]]
            p.fillRect(r, QColor(color if tracks.active(plan, lane) else "#353946"))
            peaks = waves.get(c.get("path"), [])
            if len(peaks):
                p.setPen(QColor("#63c6c3"))
                visible = r.intersected(event.rect())
                for x in range(visible.left(), visible.right(), 2):
                    sec = (x-r.left())/r.width()*c["length"]*c.get("speed",1)+c.get("in",0)
                    idx = min(len(peaks)-1, int(sec*len(peaks)/c["duration"]))
                    h = int(11*peaks[idx])
                    p.drawLine(x, r.center().y()-h, x, r.center().y()+h)
            p.setPen(QColor("#f1f4ff"))
            p.drawText(r.adjusted(5,0,-4,0), Qt.AlignVCenter, p.fontMetrics().elidedText(label, Qt.ElideRight, max(0,r.width()-9)))
            if selected:
                p.setPen(QPen(QColor("#eadcff"), 2))
                p.drawRect(r.adjusted(1,1,-1,-1))
        for s in plan.segments:
            block(dict(lane="V1", start=s.timeline_start, length=s.timeline_duration), Path(s.source_path).name)
        block(dict(lane="A1", path=plan.music_path, start=0, length=plan.music_duration,
                   duration=plan.music_duration), Path(plan.music_path).name)
        for i, c in enumerate(plan.layers):
            block(c, c.get("effect") or Path(c["path"]).name, self.view.selected == i)
        p.fillRect(self.x(self.st.t.playhead), 0, 2, self.height(), QColor("#ffcc8b"))

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(MEDIA) and self.st.t._plan:
            event.acceptProposedAction()

    def dropEvent(self, event):
        pos = event.position()
        if pos.y()<RULER:
            event.ignore()
            return
        lane = ORDER[(int(pos.y())-RULER)//ROW]
        path = bytes(event.mimeData().data(MEDIA)).decode()
        self.st.guard(lambda:self.view.insert(path, lane, self.time(pos.x())))
        event.acceptProposedAction()

    def mousePressEvent(self, event):
        plan = self.st.t._plan
        if not plan:
            return
        pos = event.position().toPoint()
        self.press = None
        self.view.selected = None
        for i in reversed(range(len(plan.layers))):
            r = self.rect_for(plan.layers[i])
            if r.contains(pos):
                self.view.selected = i
                self.press = (pos.x(), abs(pos.x()-r.left())<6, abs(pos.x()-r.right())<6)
                break
        self.st.seek(self.time(pos.x()))
        self.update()

    def mouseDoubleClickEvent(self, event):
        if self.view.selected is not None:
            self.st.guard(self.view.inspect)

    def mouseReleaseEvent(self, event):
        if not self.press or self.view.selected is None:
            return
        x, left, right = self.press
        self.press = None
        end = event.position().x()
        if abs(end-x)<3:
            return
        c = self.view.clip()
        delta = self.time(end)-self.time(x)
        if right:
            values = {"length":self.st.snap(c["start"]+c["length"]+delta)-c["start"]}
        else:
            start = self.st.snap(max(0, c["start"]+delta))
            values = {"start":start}
            if left:
                values["length"] = c["length"]+c["start"]-start
                if c["lane"]!="FX":
                    values["in"] = c.get("in",0)+(start-c["start"])*c.get("speed",1)
        self.st.guard(lambda:self.view.edit("update",values))


class Layers(QWidget):
    def __init__(self, studio):
        super().__init__()
        self.st = studio
        self.selected = None
        self.buttons = {}
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0,0,0,0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        inner = QWidget()
        row = QHBoxLayout(inner)
        row.setContentsMargins(0,0,0,0)
        row.setAlignment(Qt.AlignTop)
        names = QVBoxLayout()
        names.setSpacing(0)
        label = QLabel("TRACKS")
        label.setFixedHeight(RULER)
        label.setObjectName("MutedLabel")
        names.addWidget(label)
        for lane in ORDER:
            line = QHBoxLayout()
            line.setSpacing(2)
            lab = QLabel(lane)
            lab.setFixedSize(25,ROW)
            line.addWidget(lab)
            for key in ("mute", "solo", "lock"):
                b = QToolButton()
                b.setFixedSize(21,21)
                b.setText(key[0].upper())
                b.setToolTip(key.title()+" "+lane)
                b.clicked.connect(lambda _, l=lane, k=key:studio.guard(lambda:self.edit("flag",(l,k))))
                b.setCheckable(True)
                if lane == "FX" and key == "solo":
                    b.setVisible(False)
                    line.addSpacing(21)
                self.buttons[lane,key] = b
                line.addWidget(b)
            names.addLayout(line)
        row.addLayout(names)
        self.canvas = Canvas(self)
        row.addWidget(self.canvas,1)
        self.scroll.setWidget(inner)
        outer.addWidget(self.scroll)

    def sync(self):
        plan = self.st.t._plan
        if not plan or self.selected is not None and self.selected >= len(plan.layers):
            self.selected = None
        for (lane,key), button in self.buttons.items():
            button.setChecked(bool(plan and plan.track_flags.get(lane,{}).get(key)))
            button.setEnabled(bool(plan))
        self.canvas.update()

    def clip(self):
        if self.selected is None:
            raise ValueError("Select a layer clip")
        return self.st.t._plan.layers[self.selected]

    def edit(self, op, value=None):
        plan = self.st.t._plan
        if not plan:
            raise ValueError("Build the primary sequence first")
        if op not in ("flag","add"):
            self.clip()
        result = tracks.change(plan, self.selected, op, value)
        if op == "add":
            self.selected = len(result.layers)-1
        elif op == "remove":
            self.selected = None
        self.st.commit(result)

    def insert(self, path, lane, time):
        for src, kind, duration, _ in self.st.bin.rows():
            if src == path and lane in (kind[0]+"2",kind[0]+"3"):
                start = self.st.snap(time)
                self.edit("add", dict(path=src, lane=lane, start=start, duration=duration,
                          length=min(duration,self.st.t._plan.music_duration-start)))
                return
        raise ValueError("Drop video on V2 or V3 and audio on A2 or A3")

    def effect(self):
        if not self.st.t._plan:
            raise ValueError("Build a sequence first")
        name, ok = QInputDialog.getItem(self,"Adjustment layer","Effect", tracks.EFFECTS,0,False)
        if ok:
            start = self.st.t.playhead
            self.edit("add",dict(lane="FX",start=start,length=min(3,self.st.t._plan.music_duration-start),
                                 effect=name,amount=70))

    def inspect(self):
        c = self.clip()
        dlg, form = panel(self.st.w, c["lane"]+"  /  Layer properties")
        fields = {}
        def add(key,label,default,lo,hi,step=1):
            fields[key] = number(form,label,c.get(key,default),lo,hi,step)
        total = self.st.t._plan.music_duration
        add("start","Timeline start (s)",0,0,total,.01)
        add("length","Duration (s)",1,.04,total,.01)
        if c["lane"] == "FX":
            kind = choice(form,"Adjustment",tracks.EFFECTS,c["effect"])
        else:
            add("in","Source in (s)",0,0,c["duration"],.01)
            add("speed","Speed ×",1,.5,2,.05)
        if c["lane"].startswith("V"):
            for key in ("x","y"):
                add(key,key.upper()+" position %",0,-100,100)
            add("scale","Scale %",50,5,200)
            add("rotation","Rotation °",0,-180,180)
        amount = QSlider(Qt.Horizontal)
        amount.setRange(0,100)
        amount.setValue(c.get("amount",100))
        form.addRow({"A":"Volume","V":"Opacity","F":"Intensity"}[c["lane"][0]],amount)
        if dlg.exec():
            values = {k:v.value() for k,v in fields.items()}
            values["amount"] = amount.value()
            if c["lane"]=="FX":
                values["effect"] = kind.currentText()
            self.edit("update", values)
