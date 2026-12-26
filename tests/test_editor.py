"""Interactive tracks and edit invariants. No source media required."""
import os,sys,tempfile
os.environ["QT_QPA_PLATFORM"]="offscreen"
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication,QMessageBox,QDialog
from PySide6.QtCore import Qt,QTimer,QMimeData,QPoint,QPointF
from PySide6.QtGui import QDropEvent
from PySide6.QtTest import QTest
from src.ui.main_window import MainWindow
from src.ui.timeline_widget import MIME
from src.timeline import manual,change,problems,snap
from src.models import AudioAnalysis,SceneClip
app=QApplication([])
errors=[]
QMessageBox.warning=lambda w,title,msg:errors.append(msg)
with tempfile.TemporaryDirectory() as folder:
    w=MainWindow(folder)
    w.show()
    a=AudioAnalysis("song.wav",6,48000,120,[i*.5 for i in range(12)],[],[0,6],[.1,.9],[.25]*100)
    w._audio_analysis=a
    scenes=[SceneClip(str(i),f"{i}.mp4",i,0,2,24,640,360) for i in range(5)]
    plan=manual(a,scenes,"Romantic Cinematic",{})
    def op(p,key,value=None,ids=(0,)):return change(p,a,ids,key,value,scenes)
    assert snap(.95,plan,a)==1 and snap(2.03,plan,a,False)==2
    assert problems(op(plan,"delete"),scenes)
    assert not problems(op(op(plan,"delete"),"replace",scenes[-1]),scenes)
    assert op(plan,"trim",(0,1)).segments[0].speed_factor==.5
    assert len(op(plan,"duplicate").segments)==4
    assert len(op(plan,"split",.5).segments)==4
    assert op(plan,"boundary",1).segments[1].timeline_start==1
    for kind in ("lock","pin","protect"):
        p=op(plan,kind)
        try:op(p,"split",.5)
        except ValueError:pass
        else:raise AssertionError(kind)
        q=op(p,"regenerate",ids=[0,1])
        assert q.segments[0].clip_id=="0" and q.segments[1].clip_id!="1"
    st=w.studio
    st.commit(plan)
    t=st.t
    app.processEvents()
    def at(v):return QPoint(t.x(v),10)
    QTest.mousePress(t,Qt.LeftButton,Qt.NoModifier,at(.5))
    QTest.mouseRelease(t,Qt.LeftButton,Qt.NoModifier,at(3))
    assert t._plan.segments[0].clip_id=="1"
    QTest.mouseClick(t,Qt.LeftButton,Qt.ControlModifier,at(3))
    assert t.selected=={0,1}
    QTest.mouseClick(t,Qt.LeftButton,Qt.NoModifier,at(.5))
    assert t.selected=={0}
    mime=QMimeData()
    mime.setData(MIME,b"vfx-gold")
    for y,ok in [(8,False),(85,True)]:
        event=QDropEvent(QPointF(t.x(.5),y),Qt.CopyAction,mime,Qt.LeftButton,Qt.NoModifier)
        t.dropEvent(event)
        assert event.isAccepted()==ok
    assert t._plan.visual_marks[0]==("gold",)
    st.edit("effect","camera-in")
    QTimer.singleShot(150,lambda:app.activeModalWidget().accept())
    st.inspect()
    assert "end_rotation" in st.copy()[0]
    st.edit("paste",st.copy(),[1])
    assert t._plan.segments[0].edits==t._plan.segments[1].edits
    st.zoom(2)
    assert t.scale==2
    st.loop.trigger()
    assert st.p._player.loops()==-1
    assert not errors,errors
    w.close()
    print("PASS snapping, gaps, trimming, split, duplicate, boundary, regeneration, protection, drag, selection, drops, properties, paste, zoom and loop")
