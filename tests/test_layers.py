"""Layer composition, project migration and offscreen desktop smoke test."""
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import tempfile
import time
import subprocess
from pathlib import Path
import numpy as np
import cv2
import soundfile as sf
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtCore import Qt, QMimeData, QUrl, QPointF
from PySide6.QtGui import QDropEvent
from synthetic import sources
from src import project, timeline, tracks
from src.models import SceneClip, ExportSettings
from src.renderer import render_edit_plan
from src.ui.main_window import MainWindow
from src.ui.styles import DARK_STYLESHEET


def smoke():
    app = QApplication([])
    from PySide6.QtGui import QFontDatabase
    for font in ("segoeui","segoeuib","consola"):
        QFontDatabase.addApplicationFont(os.path.join(os.environ["SystemRoot"],"Fonts",font+".ttf"))
    app.setStyle("Fusion")
    app.setStyleSheet(DARK_STYLESHEET)
    errors = []
    QMessageBox.warning = lambda w,title,msg: errors.append(msg)
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        video, pulse = sources(root)
        tone = str(root/"tone.wav")
        score = str(root/"score.wav")
        sf.write(score,sf.read(pulse,frames=4*48000)[0],48000)
        sf.write(tone,.12*np.sin(2*np.pi*440*np.arange(4*48000)/48000),48000)
        overlay = str(root/"crimson.mp4")
        writer = cv2.VideoWriter(overlay,cv2.VideoWriter_fourcc(*"mp4v"),24,(320,180))
        for _ in range(96):
            card = np.full((180,320,3),(35,27,22),np.uint8)
            cv2.rectangle(card,(3,3),(316,176),(240,238,224),2)
            cv2.circle(card,(160,90),52,(20,35,226),-1,cv2.LINE_AA)
            cv2.putText(card,"CINE / 02",(18,27),cv2.FONT_HERSHEY_SIMPLEX,.55,(240,238,224),1,cv2.LINE_AA)
            cv2.putText(card,"24 FPS",(235,159),cv2.FONT_HERSHEY_SIMPLEX,.55,(240,238,224),1,cv2.LINE_AA)
            writer.write(card)
        writer.release()
        w = MainWindow(folder)
        w.resize(1440,900)
        w.show()
        st = w.studio

        def wait():
            limit = time.monotonic()+120
            while w._worker and time.monotonic()<limit:
                app.processEvents()
                time.sleep(.02)
            assert not w._worker and not errors, errors

        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(p) for p in (video,overlay,score,tone)])
        st.bin.dropEvent(QDropEvent(QPointF(4,4),Qt.CopyAction,mime,Qt.LeftButton,Qt.NoModifier))
        wait()
        assert st.bin.items.count()==4 and st.bin.icons[video]
        st.bin.search.setText("tone")
        assert st.bin.items.count()==1
        st.bin.search.clear()
        assert len(st.audio_bin)==2 and max(st.audio_bin[1]["peaks"])>0
        audio = w._audio_analysis
        scenes = [SceneClip(str(i),video,i,2*i,2*i+2,24,640,360) for i in range(2)]
        w._scene_cache = {video:scenes}
        plan = timeline.manual(audio,scenes,"Romantic Cinematic",{})
        w._apply_new_plan(plan)
        old = st.data()
        for key in ("layers","track_flags"):
            del old["plan"][key]
        del old["settings"]["audio_bin"]
        project.write_json(root/"legacy.json",old)
        assert not project.load(root/"legacy.json")[3].layers
        dock_action = next(a for a in w.menuBar().actions() if a.text()=="Panels").menu().actions()[1]
        dock_action.trigger()
        assert st.effects_dock.widget() is st.library
        dock_action.trigger()
        assert w.tabs.indexOf(st.library)==1
        st.switch.click()
        view = st.layers
        st.t.snap_beats = st.t.snap_edges = False
        from src.ui.bin_panel import MEDIA
        from src.ui.layer_view import RULER, ROW
        app.processEvents()
        payload = QMimeData()
        payload.setData(MEDIA, overlay.encode())
        view.canvas.dropEvent(QDropEvent(QPointF(view.canvas.width()/8, RULER+2*ROW+2),
                                       Qt.CopyAction,payload,Qt.LeftButton,Qt.NoModifier))
        assert st.t._plan.layers[0]["lane"] == "V2"
        view.edit("update",dict(start=.5,length=2.,rotation=10,scale=40,amount=100))
        view.edit("update",dict(start=.75,length=1.75))
        st.undo(False)
        assert view.clip()["start"]==.5
        view.edit("split",1.5)
        assert st.t._plan.layers[1]["in"]==1
        st.undo(False)
        assert len(st.t._plan.layers)==1
        st.undo(True)
        view.edit("flag",("V2","lock"))
        try:
            view.edit("remove")
            raise AssertionError("Lock bypassed")
        except ValueError:
            pass
        view.edit("flag",("V2","lock"))
        view.insert(tone,"A2",1)
        view.edit("update",dict(length=2,speed=1.25))
        view.edit("flag",("A2","solo"))
        view.edit("add",dict(lane="FX",start=2.5,length=1,effect="Monochrome",amount=100))
        view.edit("flag",("FX","mute"))
        assert not tracks.active(st.t._plan,"FX")
        st.undo(False)
        assert tracks.active(st.t._plan,"FX")
        st.path = root/"layers.amvs.json"
        st.autosave()
        assert project.load(st.recovery)[3].layers == st.t._plan.layers
        st.save()
        st.restore(st.path)
        assert len(st.t._plan.layers)==4 and not tracks.active(st.t._plan,"A1")
        path = str(root/"mix.mp4")
        render_edit_plan(st.t._plan,ExportSettings(path,resolution="720p",use_gpu=False,
                         apply_color_grade=False,audio_fade_out=0),log_cb=print)
        cap = cv2.VideoCapture(path)
        def frame(t):
            cap.set(cv2.CAP_PROP_POS_MSEC,t*1000)
            ok, image = cap.read()
            assert ok
            return image.astype(float)
        b,g,r = frame(1.2)[360,640]
        assert r>190 and b<45 and g<50,(b,g,r)
        assert np.mean(np.ptp(frame(3),axis=2)) < 5
        cap.release()
        samples = np.frombuffer(subprocess.check_output(["ffmpeg","-v","error","-i",path,
                            "-ac","1","-ar","8000","-f","f32le","-"]),"<f4")
        assert samples[:6000].std()<.002 and samples[10000:16000].std()>.03
        st.preview()
        wait()
        assert not w._preview_dirty
        for _ in range(35):
            app.processEvents()
            time.sleep(.025)
        st.p._player.pause()
        st.seek(1.25)
        for _ in range(15):
            app.processEvents()
            time.sleep(.02)
        assert st.p._still.image is not None
        assert abs(st.t.playhead-1.25)<.06
        if os.environ.get("CINESYNC_SCREENSHOT"):
            assert w.grab().save(os.environ["CINESYNC_SCREENSHOT"])
        w.close()
        app.processEvents()
    print("PASS mixed drop, layers, lock, split, undo, recovery, v2 load, pixels, sound and preview")


if __name__ == "__main__":
    smoke()
