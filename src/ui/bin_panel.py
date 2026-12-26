"""Mixed-media project bin. Decode thumbnails and waveform summaries off the UI thread."""
from pathlib import Path
import subprocess
import numpy as np
from PySide6.QtCore import Qt, QMimeData, QSize, Signal, QThreadPool, QRunnable, QObject
from PySide6.QtGui import QDrag, QPixmap, QIcon
from PySide6.QtWidgets import (QWidget, QListWidget, QListWidgetItem, QVBoxLayout,
    QHBoxLayout, QLineEdit, QComboBox, QPushButton, QFileDialog, QLabel)
from ..audio_analyzer import probe_audio_file, analyze_audio
from ..video_analyzer import probe_video_file
from ..output import local

MEDIA = "application/x-cinesync-source"
AUDIO = {".wav", ".mp3", ".m4a", ".flac", ".aac", ".ogg"}
VIDEO = {".mp4", ".mkv", ".mov", ".webm", ".avi", ".m4v"}


def summarize(path, cancel):
    duration, rate, channels, codec = probe_audio_file(path)
    peaks = np.zeros(512)
    count = max(1, round(duration * 8000))
    cmd = ["ffmpeg", "-loglevel", "error", "-protocol_whitelist", "file", "-i", path,
           "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as proc:
        pos = 0
        try:
            while data := proc.stdout.read(65536):
                if cancel.is_set():
                    raise RuntimeError("Import cancelled")
                samples = np.abs(np.frombuffer(data, "<i2").astype(float))
                bins = np.minimum(511, (pos+np.arange(len(samples)))*512//count)
                np.maximum.at(peaks, bins, samples)
                pos += len(samples)
            if proc.wait() or not pos:
                raise ValueError("Could not decode " + path)
        finally:
            if proc.poll() is None:
                proc.kill()
    return dict(path=path, duration=duration, info=f"{rate} Hz · {channels} ch · {codec}",
                peaks=(peaks/max(1, peaks.max())).round(3).tolist())


def thumbnail(path):
    result = subprocess.run(["ffmpeg", "-loglevel", "error", "-protocol_whitelist", "file",
        "-i", path, "-frames:v", "1", "-vf", "scale=144:82:force_original_aspect_ratio=decrease",
        "-f", "image2pipe", "-vcodec", "mjpeg", "-"], capture_output=True, timeout=20,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return result.stdout


class ThumbnailResult(QObject):
    ready = Signal(str, bytes)


class ThumbnailJob(QRunnable):
    def __init__(self, path, result):
        super().__init__()
        self.path, self.result = path, result

    def run(self):
        try:
            data = thumbnail(self.path)
        except (OSError, subprocess.SubprocessError):
            data = b""
        from shiboken6 import isValid
        if isValid(self.result):
            self.result.ready.emit(self.path, data)


class Sources(QListWidget):
    def startDrag(self, actions):
        if self.currentItem():
            data = QMimeData()
            data.setData(MEDIA, self.currentItem().data(Qt.UserRole).encode())
            drag = QDrag(self)
            drag.setMimeData(data)
            drag.setPixmap(self.currentItem().icon().pixmap(72, 42))
            drag.exec(Qt.CopyAction)


class Bin(QWidget):
    def __init__(self, studio):
        super().__init__()
        self.st = studio
        self.icons = {}
        self.pending = set()
        self.result = ThumbnailResult()
        self.result.ready.connect(self.got_thumbnail)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(2)
        box = QVBoxLayout(self)
        self.search = QLineEdit(placeholderText="Search project media")
        box.addWidget(self.search)
        row = QHBoxLayout()
        self.kind, self.order = QComboBox(), QComboBox()
        self.kind.addItems(["All media", "Video", "Audio"])
        self.order.addItems(["Name", "Duration", "Size"])
        for widget in (self.kind, self.order):
            row.addWidget(widget)
            widget.currentIndexChanged.connect(self.refresh)
        box.addLayout(row)
        self.search.textChanged.connect(self.refresh)
        self.items = Sources()
        self.items.setDragEnabled(True)
        self.items.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.items.setTextElideMode(Qt.ElideMiddle)
        self.items.setIconSize(QSize(72, 42))
        box.addWidget(self.items)
        hint = QLabel("Drop files here. Drag media to V2 / V3 or A2 / A3 in Layers.")
        hint.setWordWrap(True)
        box.addWidget(hint)
        row = QHBoxLayout()
        for text, fn in [("Import", self.choose), ("Use music", self.music), ("Remove", self.remove)]:
            button = QPushButton(text)
            button.clicked.connect(lambda checked=False, f=fn: studio.guard(f))
            row.addWidget(button)
        box.addLayout(row)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        self.st.guard(lambda: self.ingest([u.toLocalFile() for u in event.mimeData().urls()]))
        event.acceptProposedAction()

    def choose(self):
        self.ingest(QFileDialog.getOpenFileNames(self, "Import local media", "",
            "Media ("+" ".join("*"+s for s in sorted(VIDEO|AUDIO))+")")[0])

    def ingest(self, paths):
        st, w = self.st, self.st.w
        existing = set(map(local, st.sources()))
        files = [str(p) for p in dict.fromkeys(map(local, paths)) if p not in existing]
        if not files or w._is_busy():
            return
        need_music = not w._audio_analysis

        def task(progress_cb, log_cb, cancel_event):
            videos, audio, icons, music = [], [], {}, None
            for i, path in enumerate(files):
                if cancel_event.is_set():
                    raise RuntimeError("Import cancelled")
                progress_cb("Reading "+Path(path).name, i/len(files))
                ext = Path(path).suffix.lower()
                if ext in AUDIO:
                    audio.append(summarize(path, cancel_event))
                    if need_music and music is None:
                        music = analyze_audio(path, cancel_event=cancel_event)
                elif ext in VIDEO:
                    videos.append(probe_video_file(path))
                    icons[path] = thumbnail(path)
                else:
                    raise ValueError("Unsupported media " + path)
            return videos, audio, icons, music

        def done(result):
            videos, audio, icons, music = result
            self.icons.update(icons)
            st.audio_bin.extend(audio)
            w._video_infos.extend(videos)
            if music:
                w._accept_music(music)
            if w._edit_plan:
                w._edit_plan.edited = True
            w._refresh_video_list()
            w._update_button_states()
            st.dirty = True
            w._set_status(f"Imported {len(files)} sources", 1.)
        w._start_worker(task, done)

    def rows(self):
        w = self.st.w
        for v in w._video_infos:
            yield v.path, "Video", v.duration, f"{v.width}×{v.height} · {v.fps:.2f} fps · {v.codec}"
        for a in self.st.audio_bin:
            yield a["path"], "Audio", a["duration"], a["info"]
        a = w._audio_analysis
        if a and not any(i["path"] == a.path for i in self.st.audio_bin):
            yield a.path, "Audio", a.duration, f"{a.bpm:.1f} BPM"

    def got_thumbnail(self, path, data):
        self.pending.discard(path)
        if any(v.path == path for v in self.st.w._video_infos):
            self.icons[path] = data
            pix = QPixmap()
            if pix.loadFromData(data):
                for index in range(self.items.count()):
                    item = self.items.item(index)
                    if item.data(Qt.UserRole) == path:
                        item.setIcon(QIcon(pix))

    def refresh(self):
        self.items.clear()
        rows = []
        for path, kind, duration, info in self.rows():
            p = Path(path)
            if self.search.text().casefold() not in p.name.casefold() or self.kind.currentText() not in ("All media", kind):
                continue
            size = p.stat().st_size if p.is_file() else 0
            rows.append((p.name.casefold(), duration, size, path, kind, info))
        for _, dur, size, path, kind, info in sorted(rows, key=lambda r:r[self.order.currentIndex()]):
            item = QListWidgetItem(f"{Path(path).name}   {dur:.2f}s\n{info}")
            item.setToolTip(f"{path}\n{size/1048576:.2f} MiB")
            item.setData(Qt.UserRole, path)
            pix = QPixmap()
            if kind == "Video" and path not in self.icons and path not in self.pending and size:
                self.pending.add(path)
                self.pool.start(ThumbnailJob(path, self.result))
            if path in self.icons and pix.loadFromData(self.icons[path]):
                item.setIcon(QIcon(pix))
            else:
                from .workspace import line_icon
                item.setIcon(line_icon([[(x,12-h),(x,12+h)] for x,h in
                                        [(3,2),(6,5),(9,9),(12,4),(15,7),(18,4),(21,2)]]))
            self.items.addItem(item)

    def selected(self):
        if not self.items.currentItem():
            raise ValueError("Select media first")
        return self.items.currentItem().data(Qt.UserRole)

    def music(self):
        path = self.selected()
        if Path(path).suffix.lower() not in AUDIO:
            raise ValueError("Choose an audio file")
        if self.st.w._edit_plan:
            raise ValueError("Start a new project to replace the timing master, or add an audio layer.")
        self.st.w._load_music(path)

    def remove(self):
        path, st = self.selected(), self.st
        w, plan = st.w, st.w._edit_plan
        if plan and (path == plan.music_path or any(s.source_path == path for s in plan.segments)
                     or any(c.get("path") == path for c in plan.layers)):
            raise ValueError("This source is in use on the timeline.")
        st.audio_bin = [a for a in st.audio_bin if a["path"] != path]
        if w._audio_analysis and w._audio_analysis.path == path:
            w._audio_analysis = None
            st.auto.refresh()
            w._waveform_widget.set_audio(None)
            w._music_name_label.setText("No music")
            w._bpm_badge.clear()
            st.p.stop_and_clear_source()
        self.icons.pop(path, None)
        w._video_infos = [v for v in w._video_infos if v.path != path]
        w._scene_cache.pop(path, None)
        st.clear_history()
        st.dirty = True
        w._refresh_video_list()
        w._update_button_states()
