"""Six-lane beat-anchored timeline with selection and track-aware drops."""
from pathlib import Path
from bisect import bisect_right
from PySide6.QtCore import Qt,Signal,QRect
from PySide6.QtGui import QColor,QPainter,QPen
from PySide6.QtWidgets import QWidget,QToolTip
from ..models import TRANSITION_LABELS
from ..catalog import TRACKS,CATALOG,MOVES,LABELS

MIME="application/x-amvs-effect"
LANES=("Video","Transitions","Camera","VFX","Music","Lyrics")
COLORS=("#285578","#83552f","#126960","#674990","#324677","#77405b")


class TimelineWidget(QWidget):
    transitionToggleRequested=Signal(int)
    selection=Signal()
    seek=Signal(float)
    moved=Signal(int)
    dropped=Signal(int,str)
    resizeCut=Signal(int,float)
    inspect=Signal()

    def __init__(self,parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setFixedHeight(158)
        self._plan=None
        self.ends=[]
        self.selected=set()
        self.playhead=0.
        self.scale=1.
        self.press=None
        self.edge=False
        self.snap_beats=True
        self.snap_edges=True
        self.setMinimumWidth(320)

    def set_edit_plan(self,plan):
        self._plan=plan
        self.ends=[s.timeline_end for s in plan.segments] if plan else []
        self.selected={i for i in self.selected if plan and i<len(plan.segments)}
        self.update()

    def x(self,t):
        return 84+round((self.width()-88)*t/self._plan.music_duration)

    def seconds(self,x):
        return max(0.,min(1.,(x-84)/max(1,self.width()-88)))*self._plan.music_duration

    def target(self,x,y):
        if self._plan and 26<=y<52 and x>=84:
            t=self.seconds(x)
            for s in self._plan.segments[:-1]:
                if s.transition_to_next!="cut" and abs(t-s.timeline_end)<=s.transition_duration/2:return s.index
        return self.at(x)

    def at(self,x):
        if not self._plan or x<84:return -1
        t=self.seconds(x)
        return min(bisect_right(self.ends,t),len(self.ends)-1)

    def mousePressEvent(self,e):
        i=self.target(e.position().x(),e.position().y())
        if i<0:return
        pos=e.position().toPoint()
        row=pos.y()//26
        self.press=(pos,i,row)
        if row==0 and i>0 and abs(self.x(self._plan.segments[i].timeline_start)-pos.x())<=4:
            i-=1
            self.press=(pos,i,row)
        self.edge=row==0 and abs(self.x(self._plan.segments[i].timeline_end)-pos.x())<=6
        if e.modifiers() & Qt.ShiftModifier and self.selected:
            self.selected.update(range(min(i,min(self.selected)),max(i,max(self.selected))+1))
        elif e.modifiers() & Qt.ControlModifier:self.selected.symmetric_difference_update({i})
        elif i not in self.selected or len(self.selected)==1:self.selected={i}
        self.selection.emit()
        self.seek.emit(self.seconds(pos.x()))
        self.update()

    def mouseDoubleClickEvent(self,e):
        i=self.target(e.position().x(),e.position().y())
        if i>=0:
            if int(e.position().y())//26==1:self.transitionToggleRequested.emit(i)
            else:self.inspect.emit()

    def mouseReleaseEvent(self,e):
        if not self.press:return
        p,i,row=self.press
        self.press=None
        x=e.position().x()
        j=self.at(x)
        if row==0 and abs(p.x()-x)>5 and j>=0:
            if self.edge:self.resizeCut.emit(i,self.seconds(x))
            elif j!=i:self.moved.emit(j)
        elif not e.modifiers() and j==i and len(self.selected)>1:
            self.selected={i}
            self.selection.emit()
        self.update()

    def mouseMoveEvent(self,e):
        i=self.target(e.position().x(),e.position().y())
        if i<0:return
        s=self._plan.segments[i]
        edge=e.position().y()<26 and abs(self.x(s.timeline_end)-e.position().x())<6
        self.setCursor(Qt.SizeHorCursor if edge else Qt.PointingHandCursor)
        if not self.press:
            self.setToolTip(f"Clip {i+1} | {s.timeline_start:.3f} – {s.timeline_end:.3f} s\n"
                f"{Path(s.source_path).name} from {s.source_start:.3f}s | {s.speed_factor:.2f}x\n"
                "Drag a shot to reorder. Drag its right edge to trim. Ctrl/Shift adds to selection. Double-click to inspect.")

    def dragEnterEvent(self,e):
        if e.mimeData().hasFormat(MIME):e.acceptProposedAction()

    def dragMoveEvent(self,e):
        uid=bytes(e.mimeData().data(MIME)).decode(errors="ignore")
        if uid in CATALOG and TRACKS[uid.split("-",1)[0]]==int(e.position().y())//26 and self.at(e.position().x())>=0:
            e.acceptProposedAction()
        else:e.ignore()

    def dropEvent(self,e):
        self.dragMoveEvent(e)
        if e.isAccepted():
            self.dropped.emit(self.target(e.position().x(),e.position().y()),bytes(e.mimeData().data(MIME)).decode())

    def paintEvent(self,e):
        p=QPainter(self)
        p.fillRect(self.rect(),QColor("#0b0e14"))
        font=p.font();font.setPixelSize(11);p.setFont(font)
        for i,name in enumerate(LANES):
            p.setPen(QColor("#b9c3d7"))
            p.drawText(5,26*i+17,name)
            p.fillRect(84,26*i,self.width()-84,24,QColor("#161c29"))
        plan=self._plan
        if not plan:
            p.drawText(96,17,"Auto Edit or build a manual timeline")
            return
        def block(lane,a,b,label,color=None,selected=False):
            rect=QRect(self.x(a),26*lane+1,max(1,self.x(b)-self.x(a)-1),22)
            if not e.rect().intersects(rect):return
            p.fillRect(rect,QColor(color or COLORS[lane]))
            if selected:
                p.setPen(QPen(QColor("#ffe0a4"),2));p.drawRect(rect.adjusted(1,1,-1,-1))
            if rect.width()>16:
                p.setPen(QColor("#f5f6fe"))
                p.drawText(rect.adjusted(4,0,-2,0),Qt.AlignVCenter,p.fontMetrics().elidedText(label,Qt.ElideRight,rect.width()-6))
        first=max(0,bisect_right(self.ends,self.seconds(e.rect().left()))-1)
        last=bisect_right(self.ends,self.seconds(e.rect().right()))+2
        visible=plan.segments[first:last]
        for s in visible:
            a,b,i=s.timeline_start,s.timeline_end,s.index
            flags=("L " if s.locked else "")+("T " if s.pinned else "")+("P " if s.protected else "")
            count=sum(n["enabled"] for n in s.edits.get("stack",[]))
            if count:flags+=f"FX{count} "
            if "velocity" in s.edits:flags+=s.edits["velocity"]["mode"]+" "
            block(0,a,b,flags+("GAP" if s.gap else f"{i+1} {Path(s.source_path).stem}"),"#992f44" if s.gap else None,i in self.selected)
            if s.transition_to_next!="cut" and i<len(plan.segments)-1:
                block(1,b-s.transition_duration/2,b+s.transition_duration/2,TRANSITION_LABELS.get(s.transition_to_next,""))
            if i in plan.camera_marks:
                key,mid,left,right=plan.camera_marks[i]
                block(2,a+mid-left,a+mid+right,MOVES[key])
            if i in plan.visual_marks:block(3,a+s.edits.get("start",0),min(b,a+s.edits.get("end",b-a))," + ".join(LABELS[k] for k in plan.visual_marks[i]))
        block(4,0,plan.music_duration,Path(plan.music_path).name)
        for s in visible:
            for beat in s.segment_beats:p.fillRect(self.x(beat),120,1,8,QColor("#83b8ee"))
        for a,b,text in plan.lyrics:
            if a<plan.music_duration:block(5,a,min(plan.music_duration,b),text)
        p.fillRect(self.x(self.playhead),0,2,self.height(),QColor("#ffdf93"))
