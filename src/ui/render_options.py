"""Studio render controls for the existing MP4 and proxy actions."""
from pathlib import Path
import json
from PySide6.QtCore import QTimer,QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox,QPlainTextEdit,QPushButton,QListWidget,QLabel)
from .library import panel,number,choice
from ..hardware import inspect

# aspect, resolution, fps, codec, quality, encoder effort
PRESETS={
    "Fast export":("16:9","1080p",30,"h264",24,"Fast"),
    "Balanced":("16:9","1080p",30,"h264",21,"Balanced"),
    "High quality":("16:9","1080p",30,"hevc",17,"Quality"),
    "Cinematic master":("16:9","4K",24,"hevc",14,"Master"),
    "Social media reels":("9:16","1080p",30,"h264",20,"Balanced"),
    "YouTube 1080p":("16:9","1080p",30,"h264",18,"Quality"),
    "YouTube 4K":("16:9","4K",30,"hevc",18,"Quality"),
    "Square":("1:1","1080p",30,"h264",20,"Balanced"),
    "Portrait":("4:5","1080p",30,"h264",20,"Balanced"),
}


def options(st):
    w,d=st.w,st.settings
    dlg,f=panel(w,"MP4 export settings")
    preset=choice(f,"Profile",["Custom",*PRESETS],"Custom")
    aspect=choice(f,"Shape",["16:9","9:16","1:1","4:5"],w._aspect_combo.currentText())
    res=choice(f,"Resolution",["720p","1080p","1440p","4K","Custom"],
               "Custom" if d.get("custom_width") else w._res_combo.currentText())
    width=number(f,"Custom width",d.get("custom_width") or 1920,64,4096,2)
    height=number(f,"Custom height",d.get("custom_height") or 1080,64,4096,2)
    def sizing():
        custom=res.currentText()=="Custom"
        width.setEnabled(custom)
        height.setEnabled(custom)
        aspect.setEnabled(not custom)
    res.currentTextChanged.connect(sizing)
    sizing()
    fps=choice(f,"FPS",["24","25","30","50","60","Source"],"Source" if d.get("match_source") else d["fps"])
    codec=choice(f,"Video",["h264","hevc","av1"],d["codec"])
    mode=d.get("processing","Automatic") if w._gpu_check.isChecked() else "CPU"
    if mode=="CPU" and w._gpu_check.isChecked():mode="Automatic"
    processing=choice(f,"Processing",["Automatic","CPU","Hybrid","NVIDIA"],mode)
    effort=choice(f,"Encoder effort",["Fast","Balanced","Quality","Master"],d.get("effort","Balanced"))
    fields={}
    for key,label,default,lo,hi,step in [
        ("crf_or_cq","CQ / CRF",21,1,50,1),("bitrate","Video kbps · 0 for quality",0,0,250000,500),
        ("audio_kbps","AAC kbps",192,64,320,16),("gain","Master gain %",100,0,200,1),
        ("threads","FFmpeg threads · 0 auto",0,0,64,1),("ram_mb","RAM estimate limit MiB",4096,256,65536,256),
        ("vram_mb","VRAM estimate limit MiB",4096,0,32768,256),("temp_mb","Temp budget MiB",32768,64,524288,512),
        ("cache_mb","Shot cache MiB",2048,0,65536,256)]:
        fields[key]=number(f,label,d.get(key,default),lo,hi,step)
    sample=choice(f,"Sample rate",["44100","48000"],d.get("sample_rate",48000))
    normalize=QCheckBox("Measure and normalize loudness")
    f.addRow(normalize)
    target=number(f,"Integrated LUFS",d.get("lufs") or -16,-35,-8,.5)
    normalize.toggled.connect(target.setEnabled)
    normalize.setChecked(bool(d.get("lufs")))
    target.setEnabled(normalize.isChecked())
    def apply(name):
        if name not in PRESETS:return
        a,r,t,c,q,e=PRESETS[name]
        for field,value in zip((aspect,res,fps,codec,effort),(a,r,t,c,e)):field.setCurrentText(str(value))
        fields["crf_or_cq"].setValue(q)
        fields["bitrate"].setValue(0)
    preset.currentTextChanged.connect(apply)
    if not dlg.exec():return
    result={key:int(field.value()) for key,field in fields.items()}
    if res.currentText()=="Custom":
        result.update(custom_width=int(width.value()),custom_height=int(height.value()))
    match=fps.currentText()=="Source"
    result.update(match_source=match,fps=30 if match else int(fps.currentText()),codec=codec.currentText(),
        sample_rate=int(sample.currentText()),processing=processing.currentText(),effort=effort.currentText(),
        lufs=target.value() if normalize.isChecked() else 0)
    return result,aspect.currentText(),res.currentText()


def diagnostics(st):
    def done(report):
        dlg,form=panel(st.w,"Local hardware tests")
        dlg.resize(670,560)
        text=QPlainTextEdit()
        text.setReadOnly(True)
        text.setPlainText(json.dumps(report,indent=2))
        text.setMinimumHeight(400)
        form.addRow(text)
        dlg.exec()
    st.w._start_worker(lambda progress_cb,log_cb,cancel_event:inspect(cancel_event),done)


def review(st):
    w=st.w
    dlg,f=panel(w,"Render queue")
    dlg.resize(680,520)
    limit=number(f,"Parallel jobs · one GPU slot",st.monitor.limit,1,2)
    usage=QLabel()
    usage.setWordWrap(True)
    f.addRow(usage)
    items=QListWidget()
    f.addRow(items)
    def selected():
        return items.currentItem().toolTip() if items.currentItem() else None
    def refresh():
        usage.setText(st.monitor.resources)
        prev=selected()
        states=st.monitor.lines()
        pending=[cfg.output_path for _,cfg in list(st.queue)]
        items.clear()
        for path in dict.fromkeys(pending+list(states)):
            status=states.get(path,"Queued")
            if path in pending and status.startswith("Complete"):status="Queued"
            items.addItem(Path(path).name+"   /   "+status)
            row=items.item(items.count()-1)
            row.setToolTip(path)
            if path==prev:items.setCurrentItem(row)
    def button(label,fn):
        b=QPushButton(label)
        b.clicked.connect(lambda:st.guard(fn))
        f.addRow(b)
    def remove():
        if w._is_busy():raise ValueError("Cancel or wait before removing jobs.")
        path=selected()
        st.queue[:]=[(p,c) for p,c in st.queue if c.output_path!=path]
        st.monitor.states.pop(path,None)
        refresh()
    def open_folder():
        if selected() and not QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(selected()).parent))):
            raise ValueError("Could not open output folder.")
    def start():
        if w._is_busy():raise ValueError("A worker is already running.")
        if not st.queue:raise ValueError("No pending jobs.")
        st.monitor.limit=int(limit.value())
        st.run(st.queue)
    button("Run pending / retry failed",start)
    button("Cancel selected",lambda:st.monitor.cancel(selected()))
    button("Remove selected",remove)
    button("Open output folder",open_folder)
    f.addRow(QLabel("Close this panel to return to Studio. Rendering continues."))
    refresh()
    timer=QTimer(dlg)
    timer.timeout.connect(refresh)
    timer.start(650)
    dlg.exec()
    timer.stop()

