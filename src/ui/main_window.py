"""Main desktop window for Technical Accent - CineSync AI."""

from __future__ import annotations

import datetime
import os
import subprocess
import threading
import time
from typing import Dict, List, Optional, Set

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QGuiApplication, QIcon, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from . import brand
from .. import __app_name__, __version__
from ..audio_analyzer import analyze_audio
from ..edit_planner import create_edit_plan
from ..models import (
    APPLY_TRANSITION_MODES,
    ASPECT_RATIOS,
    TRANSITION_LABELS,
    TRANSITION_TYPES,
    AudioAnalysis,
    EditPlan, EditSegment,
    ExportSettings,
    SceneClip,
    VideoInfo,
)
from ..presets import PRESET_NAMES, get_preset
from ..renderer import check_nvenc_available, render_edit_plan
from ..video_analyzer import detect_scenes_for_video, probe_video_file
from .music_panel import MusicPanel, SceneEditor
from ..structure import tune
from ..camera import choreography
from ..visual import schedule
from ..tracking import detector
from .visual_panel import VisualPanel
from .camera_panel import CameraPanel, audition_task
from .preview_widget import PreviewWidget
from .timeline_widget import TimelineWidget
from .waveform_widget import WaveformWidget
from .workers import TaskWorker


def _fmt_dur(seconds: float) -> str:
    s = max(0, int(round(seconds)))
    m, sec = divmod(s, 60)
    return f"{m:02d}:{sec:02d}"


class MainWindow(QMainWindow):
    """Modern dark-mode studio window for automatic beat-synced video editing."""

    def __init__(self, project_root: Optional[str] = None) -> None:
        super().__init__()
        self.setWindowTitle(f"{__app_name__} v{__version__}")
        self.setWindowIcon(brand.icon())
        self.setMinimumSize(780, 460)
        self._apply_screen_aware_geometry()

        self._project_root = project_root or os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        self._cache_dir = os.path.join(self._project_root, ".cache")
        self._thumb_dir = os.path.join(self._cache_dir, "thumbs")
        self._preview_dir = os.path.join(self._cache_dir, "preview")
        os.makedirs(self._thumb_dir, exist_ok=True)
        os.makedirs(self._preview_dir, exist_ok=True)

        # State
        self._video_infos: List[VideoInfo] = []
        self._scene_cache: Dict[str, List[SceneClip]] = {}
        self._audio_analysis: Optional[AudioAnalysis] = None
        self._edit_plan: Optional[EditPlan] = None
        self._plan_signature: Optional[tuple] = None
        self._selected_transition_indices: Optional[Set[int]] = None
        self._owned_previews=set()
        self._preview_dirty: bool = True
        self._last_export_path: Optional[str] = None
        self._nvenc_available: bool = False
        self._worker: Optional[TaskWorker] = None
        self._cancel_event: Optional[threading.Event] = None
        self._plan_seed_counter: int = 42
        self._syncing_preset: bool = False

        self._build_ui()
        from .studio import Studio
        self.studio=Studio(self)
        # Run the hardware probe independently of the render/import queue.
        from PySide6.QtCore import QThreadPool, QTimer
        from concurrent.futures import Future
        probe = Future()
        QThreadPool.globalInstance().start(lambda: probe.set_result(check_nvenc_available()))
        timer = QTimer(self)
        def check_probe():
            if probe.done():
                timer.stop()
                self._detect_gpu_status(probe.result())
        timer.timeout.connect(check_probe)
        timer.start(100)
        self._update_button_states()

    def _apply_screen_aware_geometry(self) -> None:
        """Fit initial window size cleanly inside any laptop screen / DPI scaling."""
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            self.resize(1080, 620)
            return
        avail = screen.availableGeometry()
        target_w = min(1300, max(780, int(avail.width() * 0.94)))
        target_h = min(820, max(460, int(avail.height() * 0.92)))
        target_w = min(target_w, avail.width())
        target_h = min(target_h, avail.height())
        self.resize(target_w, target_h)
        x = avail.x() + (avail.width() - target_w) // 2
        y = avail.y() + (avail.height() - target_h) // 2
        self.move(x, y)

    # ------------------------------------------------------------------ UI setup
    def _build_ui(self) -> None:
        central = QWidget(self)
        central.setObjectName("RootWidget")
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # 1. Compact branding & status header
        root_layout.addWidget(self._build_header_bar())

        # 2. Permanently visible top action toolbar
        root_layout.addWidget(self._build_top_toolbar())

        # 3. Responsive body splitter (scrollable sidebar + vertical workspace splitter)
        body_wrap = QWidget()
        body_wrap.setObjectName("RootWidget")
        body_layout = QHBoxLayout(body_wrap)
        body_layout.setContentsMargins(10, 8, 10, 6)
        body_layout.setSpacing(8)

        from PySide6.QtWidgets import QMainWindow, QDockWidget
        self.workspace = QMainWindow()
        self.browser = QDockWidget("Project browser", self.workspace)
        self.browser.setObjectName("Browser")
        self.browser.setAllowedAreas(Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea)
        self.workspace.addDockWidget(Qt.LeftDockWidgetArea, self.browser)
        from PySide6.QtWidgets import QTabWidget
        self.tabs=QTabWidget()
        self.tabs.addTab(self._build_left_sidebar(),"Media & style")
        self.browser.setWidget(self.tabs)
        self.workspace.setCentralWidget(self._build_center_workspace())
        self.workspace.resizeDocks([self.browser], [318], Qt.Horizontal)
        body_layout.addWidget(self.workspace, 1)

        root_layout.addWidget(body_wrap, 1)

        # 4. Thin bottom progress & status bar
        root_layout.addWidget(self._build_bottom_status_bar())

    def _build_header_bar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("HeaderBar")
        bar.setFixedHeight(48)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(14, 0, 14, 0)
        layout.setSpacing(8)

        logo = QLabel()
        logo.setPixmap(brand.icon().pixmap(38, 38))
        layout.addWidget(logo)
        title = QLabel(__app_name__)
        title.setObjectName("AppTitle")

        subtitle = QLabel(brand.TAGLINE)
        subtitle.setObjectName("MutedLabel")

        self._offline_badge = QLabel("● 100% Local • Offline")
        self._offline_badge.setObjectName("BadgeOffline")

        self._gpu_badge = QLabel("Checking GPU...")
        self._gpu_badge.setObjectName("BadgeCpu")

        identity = QVBoxLayout()
        identity.setSpacing(0)
        identity.addWidget(title)
        identity.addWidget(subtitle)
        layout.addLayout(identity)
        layout.addStretch(1)
        layout.addWidget(self._offline_badge)
        layout.addWidget(self._gpu_badge)
        info = QPushButton("About")
        info.setToolTip(brand.CREDIT)
        info.clicked.connect(lambda: brand.about(self))
        layout.addWidget(info)
        return bar

    def _build_top_toolbar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("TopToolbar")
        bar.setFixedHeight(44)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(6)

        self._add_videos_btn = QPushButton("Add Videos")
        self._add_videos_btn.setToolTip("Import one or more local video files")
        self._add_videos_btn.clicked.connect(self._on_add_videos)

        self._add_music_btn = QPushButton("Add Music")
        self._add_music_btn.setToolTip("Choose a timing master. Use the Bin for additional tracks.")
        self._add_music_btn.clicked.connect(self._on_add_music)

        self._auto_edit_btn = QPushButton("Auto Edit")
        self._auto_edit_btn.setObjectName("PrimaryButton")
        self._auto_edit_btn.setToolTip("Detect scenes and sync cuts to music beats")
        self._auto_edit_btn.clicked.connect(self._on_auto_edit)

        self._preview_btn = QPushButton("Preview")
        self._preview_btn.setToolTip("Render a fast preview and play it in the preview pane")
        self._preview_btn.clicked.connect(self._on_preview)

        self._export_btn = QPushButton("Export Video")
        self._export_btn.setObjectName("ExportButton")
        self._export_btn.setToolTip("Export the final beat-synced MP4 video")
        self._export_btn.clicked.connect(self._on_export_video)

        self._cancel_btn = QPushButton("Cancel")
        self._cancel_btn.setObjectName("DangerButton")
        self._cancel_btn.setToolTip("Cancel the currently running analysis or render task")
        self._cancel_btn.clicked.connect(self._on_cancel)

        self._open_folder_btn = QPushButton("Open Output Folder")
        self._open_folder_btn.setToolTip("Open the folder containing your exported video")
        self._open_folder_btn.clicked.connect(self._on_open_output_folder)

        for btn in (
            self._add_videos_btn,
            self._add_music_btn,
            self._auto_edit_btn,
            self._preview_btn,
            self._export_btn,
            self._cancel_btn,
            self._open_folder_btn,
        ):
            btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            btn.setMinimumHeight(30)

        layout.addWidget(self._add_videos_btn)
        layout.addWidget(self._add_music_btn)
        layout.addSpacing(4)
        layout.addWidget(self._auto_edit_btn)
        layout.addWidget(self._preview_btn)
        layout.addWidget(self._export_btn)
        layout.addWidget(self._cancel_btn)
        layout.addStretch(1)
        layout.addWidget(self._open_folder_btn)
        self.action_bar = bar
        return bar

    def _build_left_sidebar(self) -> QScrollArea:
        """Scrollable sidebar containing Source Videos, Music Track, and Style/Export settings."""
        scroll = QScrollArea()
        scroll.setObjectName("SidebarScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setMinimumWidth(290)
        scroll.setMaximumWidth(380)

        content = QWidget()
        content.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 8, 4)
        layout.setSpacing(8)

        # ---- Imported Videos card ----
        vid_card = QFrame()
        vid_card.setObjectName("PanelCard")
        vid_layout = QVBoxLayout(vid_card)
        vid_layout.setContentsMargins(10, 8, 10, 8)
        vid_layout.setSpacing(6)

        vid_header = QHBoxLayout()
        vid_title = QLabel("Source Videos")
        vid_title.setObjectName("SectionTitle")
        self._vid_count_badge = QLabel("0 clips")
        self._vid_count_badge.setObjectName("BadgeAccent")
        vid_header.addWidget(vid_title)
        vid_header.addStretch(1)
        vid_header.addWidget(self._vid_count_badge)
        vid_layout.addLayout(vid_header)

        self._video_list = QListWidget()
        self._video_list.setIconSize(QSize(64, 36))
        self._video_list.setMinimumHeight(96)
        self._video_list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        vid_layout.addWidget(self._video_list, 1)

        vid_btns = QHBoxLayout()
        vid_btns.setSpacing(6)
        self._remove_vid_btn = QPushButton("Remove")
        self._remove_vid_btn.setObjectName("SmallIconButton")
        self._remove_vid_btn.setToolTip("Remove selected videos from the project")
        self._remove_vid_btn.clicked.connect(self._remove_selected_videos)
        self._clear_vid_btn = QPushButton("Clear All")
        self._clear_vid_btn.setObjectName("SmallIconButton")
        self._clear_vid_btn.setToolTip("Remove all imported videos")
        self._clear_vid_btn.clicked.connect(self._clear_videos)
        vid_btns.addWidget(self._remove_vid_btn, 1)
        vid_btns.addWidget(self._clear_vid_btn, 1)
        vid_layout.addLayout(vid_btns)

        layout.addWidget(vid_card, 1)

        # ---- Music card ----
        music_card = QFrame()
        music_card.setObjectName("PanelCard")
        music_layout = QVBoxLayout(music_card)
        music_layout.setContentsMargins(10, 8, 10, 8)
        music_layout.setSpacing(3)

        m_header = QHBoxLayout()
        m_title = QLabel("Music Track")
        m_title.setObjectName("SectionTitle")
        self._bpm_badge = QLabel("No music")
        self._bpm_badge.setObjectName("BadgeAccent")
        m_header.addWidget(m_title)
        m_header.addStretch(1)
        m_header.addWidget(self._bpm_badge)
        music_layout.addLayout(m_header)

        self._music_name_label = QLabel("Import an MP3 or WAV soundtrack")
        self._music_name_label.setWordWrap(True)
        self._music_name_label.setObjectName("MutedLabel")
        music_layout.addWidget(self._music_name_label)

        self._music_meta_label = QLabel("Original video audio is automatically muted.")
        self._music_meta_label.setWordWrap(True)
        self._music_meta_label.setStyleSheet("color: #67e8f9; font-size: 11px;")
        music_layout.addWidget(self._music_meta_label)

        layout.addWidget(music_card)

        # ---- Style & Export Settings card ----
        settings_card = QFrame()
        settings_card.setObjectName("PanelCard")
        s_layout = QVBoxLayout(settings_card)
        s_layout.setContentsMargins(10, 8, 10, 8)
        s_layout.setSpacing(6)

        s_title = QLabel("Style & Export Settings")
        s_title.setObjectName("SectionTitle")
        s_layout.addWidget(s_title)

        form = QFormLayout()
        form.setSpacing(6)
        form.setContentsMargins(0, 0, 0, 0)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)

        self._preset_combo = QComboBox()
        self._preset_combo.addItems(PRESET_NAMES)
        self._preset_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._preset_combo.setMinimumContentsLength(10)
        self._preset_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self._preset_combo.currentTextChanged.connect(self._on_preset_changed)
        form.addRow("Preset:", self._preset_combo)

        self._aspect_combo = QComboBox()
        self._aspect_combo.addItems(list(ASPECT_RATIOS.keys()))
        self._aspect_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        form.addRow("Aspect:", self._aspect_combo)

        self._res_combo = QComboBox()
        self._res_combo.addItems(["720p", "1080p", "1440p", "4K"])
        self._res_combo.setCurrentText("1080p")
        self._res_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        form.addRow("Resolution:", self._res_combo)

        self._transition_combo = QComboBox()
        for tid in TRANSITION_TYPES:
            self._transition_combo.addItem(TRANSITION_LABELS[tid], tid)
        self._transition_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._transition_combo.currentIndexChanged.connect(self._on_settings_changed)
        form.addRow("Transition:", self._transition_combo)

        # Transition duration slider: 0.20s - 1.50s (integer steps 20..150)
        dur_row = QHBoxLayout()
        dur_row.setSpacing(6)
        self._trans_dur_slider = QSlider(Qt.Orientation.Horizontal)
        self._trans_dur_slider.setRange(20, 150)
        self._trans_dur_slider.setSingleStep(5)
        self._trans_dur_slider.setValue(int(round(get_preset(PRESET_NAMES[0]).transition_duration * 100)))
        self._trans_dur_label = QLabel(f"{self._trans_dur_slider.value() / 100.0:.2f}s")
        self._trans_dur_label.setMinimumWidth(38)
        self._trans_dur_label.setObjectName("MutedLabel")
        self._trans_dur_slider.valueChanged.connect(self._on_trans_dur_changed)
        dur_row.addWidget(self._trans_dur_slider, 1)
        dur_row.addWidget(self._trans_dur_label)
        form.addRow("Duration:", dur_row)

        # Transition intensity slider: 0% - 100%
        int_row = QHBoxLayout()
        int_row.setSpacing(6)
        self._trans_int_slider = QSlider(Qt.Orientation.Horizontal)
        self._trans_int_slider.setRange(0, 100)
        self._trans_int_slider.setSingleStep(5)
        self._trans_int_slider.setValue(int(round(get_preset(PRESET_NAMES[0]).transition_intensity * 100)))
        self._trans_int_label = QLabel(f"{self._trans_int_slider.value()}%")
        self._trans_int_label.setMinimumWidth(38)
        self._trans_int_label.setObjectName("MutedLabel")
        self._trans_int_slider.valueChanged.connect(self._on_trans_int_changed)
        int_row.addWidget(self._trans_int_slider, 1)
        int_row.addWidget(self._trans_int_label)
        form.addRow("Intensity:", int_row)

        # Apply transitions mode: Every Clip / Selected Clips Only
        self._apply_mode_combo = QComboBox()
        for mid, mlabel in APPLY_TRANSITION_MODES.items():
            self._apply_mode_combo.addItem(mlabel, mid)
        self._apply_mode_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._apply_mode_combo.currentIndexChanged.connect(self._on_settings_changed)
        form.addRow("Apply To:", self._apply_mode_combo)

        s_layout.addLayout(form)

        self._preset_desc_label = QLabel(get_preset(PRESET_NAMES[0]).description)
        self._preset_desc_label.setWordWrap(True)
        self._preset_desc_label.setObjectName("MutedLabel")
        s_layout.addWidget(self._preset_desc_label)

        self._beat_fx_check = QCheckBox("Enable Music Beat Effects")
        self._beat_fx_check.setToolTip("Beat-synced flash, bass-hit zoom, shake, speed ramp & pulse")
        self._beat_fx_check.setChecked(get_preset(PRESET_NAMES[0]).beat_effects_default)
        self._beat_fx_check.stateChanged.connect(self._on_settings_changed)

        self._gpu_check = QCheckBox("Use NVIDIA GPU (NVENC)")
        self._gpu_check.setChecked(True)
        self._gpu_check.toggled.connect(self._on_settings_changed)
        self._slowmo_check = QCheckBox("Enable Optional Slow Motion")
        self._slowmo_check.setChecked(True)
        self._slowmo_check.stateChanged.connect(self._on_settings_changed)
        self._grade_check = QCheckBox("Apply Preset Color Grade")
        self._grade_check.setChecked(True)
        self._grade_check.stateChanged.connect(self._on_settings_changed)

        self._aspect_combo.currentTextChanged.connect(self._on_settings_changed)
        self._res_combo.currentTextChanged.connect(self._on_settings_changed)

        s_layout.addWidget(self._beat_fx_check)
        s_layout.addWidget(self._slowmo_check)
        s_layout.addWidget(self._grade_check)
        s_layout.addWidget(self._gpu_check)

        layout.addWidget(settings_card)
        self._camera = CameraPanel(self._preset_combo.currentText())
        self._camera.changed.connect(self._on_settings_changed)
        self._camera.audition.connect(self._preview_camera)
        layout.addWidget(self._camera)
        self._visual = VisualPanel(self._preset_combo.currentText())
        self._visual.changed.connect(self._on_settings_changed)
        self._visual.audition.connect(lambda: self._preview_camera(visual=True))
        layout.addWidget(self._visual)
        self._music = MusicPanel(self._camera,self._visual)
        self._music.changed.connect(self._on_settings_changed)
        self._music.scenes.connect(self._tag_scenes)
        self._music.report.connect(lambda:self._music.show_analysis(tune(self._audio_analysis,self._music.snapshot()) if self._audio_analysis else None))
        layout.insertWidget(layout.indexOf(self._camera),self._music)
        layout.addStretch(0)

        scroll.setWidget(content)
        return scroll

    def _build_center_workspace(self) -> QSplitter:
        """Vertically resizable workspace with Preview on top and Waveform/Log below."""
        v_splitter = QSplitter(Qt.Orientation.Vertical)
        v_splitter.setChildrenCollapsible(False)

        # ---- Preview Player card ----
        preview_card = QFrame()
        preview_card.setObjectName("PanelCard")
        p_layout = QVBoxLayout(preview_card)
        p_layout.setContentsMargins(10, 8, 10, 8)
        p_layout.setSpacing(4)

        p_hdr = QHBoxLayout()
        p_title = QLabel("Video Preview")
        p_title.setObjectName("SectionTitle")
        self._plan_summary_label = QLabel("No edit plan generated yet")
        self._plan_summary_label.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self._plan_summary_label.setObjectName("MutedLabel")
        p_hdr.addWidget(p_title)
        self._plan_summary_label.setAlignment(Qt.AlignRight|Qt.AlignVCenter)
        p_hdr.addWidget(self._plan_summary_label,1)
        p_layout.addLayout(p_hdr)

        self._preview_widget = PreviewWidget()
        p_layout.addWidget(self._preview_widget, 1)
        v_splitter.addWidget(preview_card)

        # ---- Bottom pane: Waveform + Timeline + Log ----
        bottom_pane = QWidget()
        bottom_layout = QVBoxLayout(bottom_pane)
        bottom_layout.setContentsMargins(0, 0, 0, 0)
        bottom_layout.setSpacing(6)

        wave_card = QFrame()
        wave_card.setObjectName("PanelCard")
        wave_card.setMinimumHeight(146)
        w_layout = QVBoxLayout(wave_card)
        w_layout.setContentsMargins(10, 6, 10, 6)
        w_layout.setSpacing(4)

        w_hdr = QHBoxLayout()
        w_title = QLabel("Music Waveform & Beat Timeline")
        w_title.setObjectName("SectionTitle")
        self.timeline_title = w_title
        self.timeline_tools = w_hdr
        self.wave_card = wave_card
        self.wave_layout = w_layout
        w_hint = QLabel("00:00:00:00")
        self.clock = w_hint
        w_hint.setObjectName("MutedLabel")
        w_hdr.addWidget(w_title)
        w_hdr.addStretch(1)
        w_hdr.addWidget(w_hint)
        w_layout.addLayout(w_hdr)

        self._waveform_widget = WaveformWidget()
        self._waveform_widget.seekRequested.connect(lambda t:self.studio.seek(t))
        self._preview_widget.positionChangedSec.connect(lambda t:self.studio.position(t))
        w_layout.addWidget(self._waveform_widget, 1)

        self._timeline_widget = TimelineWidget()
        self._timeline_widget.transitionToggleRequested.connect(self._on_timeline_transition_toggle)
        self.track_scroll=QScrollArea()
        self.track_scroll.setWidgetResizable(True)
        self.track_scroll.setWidget(self._timeline_widget)
        self.track_scroll.setMinimumHeight(52)
        self.track_scroll.setMaximumHeight(182)
        w_layout.addWidget(self.track_scroll,3)
        bottom_layout.addWidget(wave_card, 1)

        log_card = QFrame()
        log_card.setObjectName("PanelCard")
        l_layout = QVBoxLayout(log_card)
        l_layout.setContentsMargins(10, 5, 10, 5)
        l_layout.setSpacing(3)

        l_title = QLabel("Activity Log")
        l_title.setObjectName("SectionTitle")
        l_layout.addWidget(l_title)

        self._log_box = QPlainTextEdit()
        self._log_box.setObjectName("LogBox")
        self._log_box.setReadOnly(True)
        self._log_box.setMaximumBlockCount(1500)
        self._log_box.setMinimumHeight(34)
        self._log_box.setMaximumHeight(82)
        l_layout.addWidget(self._log_box)
        bottom_layout.addWidget(log_card)
        self.log_card=log_card
        log_card.hide()

        v_splitter.addWidget(bottom_pane)
        v_splitter.setStretchFactor(0, 2)
        v_splitter.setStretchFactor(1, 2)
        v_splitter.setSizes([240, 200])
        return v_splitter

    def _build_bottom_status_bar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("StatusBar")
        bar.setFixedHeight(32)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(14, 4, 14, 4)
        layout.setSpacing(10)

        self._status_label = QLabel("Ready. Import source videos and a music track to begin.")
        self._status_label.setMinimumWidth(0)
        self._status_label.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self._status_label.setObjectName("MutedLabel")
        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        self._progress_bar.setFixedWidth(220)
        layout.addWidget(self._status_label, 1)
        layout.addWidget(self._progress_bar)
        return bar

    # ------------------------------------------------------------------ Helpers
    def _log(self, message: str) -> None:
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        self._log_box.appendPlainText(f"[{ts}] {message}")
        sb = self._log_box.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _set_status(self, text: str, frac: Optional[float] = None) -> None:
        self._status_label.setText(text)
        self._status_label.setToolTip(text)
        if frac is not None:
            self._progress_bar.setValue(int(max(0.0, min(1.0, frac)) * 100))

    def _detect_gpu_status(self, available: bool) -> None:
        self._nvenc_available = available
        if self._nvenc_available:
            self._gpu_badge.setText("● NVENC GPU Ready")
            self._gpu_badge.setObjectName("BadgeGpu")
            self._log("NVIDIA NVENC hardware encoder (h264_nvenc) verified and ready.")
        else:
            self._gpu_badge.setText("● CPU Encoder (libx264)")
            self._gpu_badge.setObjectName("BadgeCpu")
            self._gpu_check.setChecked(False)
            self._log("NVENC not available; using CPU libx264 encoder.")
        self._gpu_badge.style().unpolish(self._gpu_badge)
        self._gpu_badge.style().polish(self._gpu_badge)

    def _is_busy(self) -> bool:
        return self._worker is not None and self._worker.isRunning()

    def _update_button_states(self) -> None:
        busy = self._is_busy()
        self.menuBar().setEnabled(not busy)
        self._timeline_widget.setEnabled(not busy)
        self.wave_card.setEnabled(not busy)
        if hasattr(self,"studio"):
            self.studio.layers.sync()
            self.studio.effects_dock.setEnabled(not busy)
        self.tabs.setEnabled(not busy)
        self._camera.timeline(self._edit_plan)
        has_videos = len(self._video_infos) > 0
        has_music = self._audio_analysis is not None
        has_plan = self._edit_plan is not None and len(self._edit_plan.segments) > 0

        self._add_videos_btn.setEnabled(not busy)
        self._add_music_btn.setEnabled(not busy)
        self._remove_vid_btn.setEnabled(not busy and has_videos)
        self._clear_vid_btn.setEnabled(not busy and has_videos)
        self._auto_edit_btn.setEnabled(not busy and has_videos and has_music)
        self._preview_btn.setEnabled(not busy and has_videos and has_music)
        self._export_btn.setEnabled(not busy and has_videos and has_music and has_plan)
        self._cancel_btn.setEnabled(busy)

        self._music.setEnabled(not busy)
        self._camera.setEnabled(not busy)
        self._visual.setEnabled(not busy)
        # Lock settings during active task
        for w in (
            self._preset_combo,
            self._aspect_combo,
            self._res_combo,
            self._transition_combo,
            self._trans_dur_slider,
            self._trans_int_slider,
            self._apply_mode_combo,
            self._beat_fx_check,
            self._gpu_check,
            self._slowmo_check,
            self._grade_check,
        ):
            w.setEnabled(not busy)

    def _refresh_video_list(self) -> None:
        if hasattr(self,"studio"):
            self.studio.bin.refresh()
            self.studio.enhance.refresh()
        self._video_list.clear()
        total_scenes = 0
        for vi in self._video_infos:
            scenes = self._scene_cache.get(vi.path)
            if scenes is not None:
                total_scenes += len(scenes)
                scene_str = f"{len(scenes)} scene(s)"
                thumb = next((c.thumbnail_path for c in scenes if c.thumbnail_path and os.path.isfile(c.thumbnail_path)), None)
            else:
                scene_str = "pending analysis"
                thumb = None
            audio_tag = " • muted" if vi.has_audio else ""
            text = (
                f"{os.path.basename(vi.path)}\n"
                f"{vi.width}×{vi.height} • {vi.fps:.0f}fps • {_fmt_dur(vi.duration)} • {scene_str}{audio_tag}"
            )
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, vi.path)
            if thumb:
                pix = QPixmap(thumb)
                if not pix.isNull():
                    item.setIcon(QIcon(pix))
            self._video_list.addItem(item)

        if total_scenes > 0:
            self._vid_count_badge.setText(f"{len(self._video_infos)} videos • {total_scenes} scenes")
        else:
            self._vid_count_badge.setText(f"{len(self._video_infos)} videos")

    def _start_worker(self, fn, on_success, on_error=None) -> None:
        if self._is_busy():
            return
        self._job_options = self._planner_options()
        self._cancel_event = threading.Event()
        self._worker = TaskWorker(fn, self._cancel_event, self)
        started=time.monotonic()
        def report(msg,frac):
            elapsed=time.monotonic()-started
            eta=f" / ~{elapsed*(1-frac)/frac:.0f}s left" if .01<frac<1 else ""
            self._set_status(f"{elapsed:.0f}s{eta}   {msg}",frac)
        self._worker.progress.connect(report)
        self._worker.log.connect(self._log)

        def _done(result) -> None:
            self._worker = None
            self._cancel_event = None
            self._update_button_states()
            on_success(result)

        def _fail(err_msg: str) -> None:
            self._worker = None
            self._cancel_event = None
            self._set_status(err_msg, 0.0)
            self._log(f"Task stopped: {err_msg}")
            self._update_button_states()
            if on_error:
                on_error(err_msg)
            elif "cancel" not in err_msg.lower():
                QMessageBox.warning(self, __app_name__, err_msg)

        self._worker.finishedResult.connect(_done)
        self._worker.failed.connect(_fail)
        self._worker.finished.connect(self._worker.deleteLater)
        self._worker.start()
        self._update_button_states()

    # ------------------------------------------------------------------ Slots
    def _current_transition_id(self) -> str:
        val = self._transition_combo.currentData()
        return str(val) if val else "auto"

    def _current_apply_mode(self) -> str:
        val = self._apply_mode_combo.currentData()
        return str(val) if val else "every"

    def _current_trans_duration(self) -> float:
        return round(self._trans_dur_slider.value() / 100.0, 2)

    def _current_trans_intensity(self) -> float:
        return round(self._trans_int_slider.value() / 100.0, 2)

    def _current_plan_signature(self) -> tuple:
        return (
            self._music.snapshot(),
            tuple(v.path for v in self._video_infos),
            self._audio_analysis.path if self._audio_analysis else None,
            self._preset_combo.currentText(),
            self._current_transition_id(),
            self._current_trans_duration(),
            self._current_trans_intensity(),
            self._current_apply_mode(),
            tuple(sorted(self._selected_transition_indices)) if self._selected_transition_indices is not None else None,
            self._beat_fx_check.isChecked(),
            self._slowmo_check.isChecked(),
            self._grade_check.isChecked(),
            self._aspect_combo.currentText(),
            self._res_combo.currentText(),
        )

    def _invalidate_preview_cache(self, reason: str = "") -> None:
        """Delete stale cached preview MP4s whenever editing settings or timeline change."""
        if hasattr(self,'studio'):
            self.studio.dirty=True
            self.studio.offset=0
            self.studio.revision+=1
        if not self._preview_dirty:
            self._preview_widget.stop_and_clear_source()
        self._preview_dirty = True
        self._cleanup_old_previews(keep_path="")
        if reason and self._audio_analysis is not None:
            self._set_status(f"{reason} — click Preview to re-render with updated effects.")

    def _on_trans_dur_changed(self, value: int) -> None:
        self._trans_dur_label.setText(f"{value / 100.0:.2f}s")
        if not self._syncing_preset:
            self._on_settings_changed()

    def _on_trans_int_changed(self, value: int) -> None:
        self._trans_int_label.setText(f"{value}%")
        if not self._syncing_preset:
            self._on_settings_changed()

    def _on_settings_changed(self) -> None:
        if self._syncing_preset:
            return
        self._invalidate_preview_cache("Settings changed")
        if self._audio_analysis:
            self._waveform_widget._audio=tune(self._audio_analysis,self._music.snapshot())
            if self._edit_plan:
                self._mark_effects(self._edit_plan)
            self._waveform_widget.update()

    def _on_timeline_transition_toggle(self, seg_index: int) -> None:
        """Toggle transition on/off for the clicked clip boundary on the timeline."""
        if self._is_busy() or self._edit_plan is None or seg_index >= len(self._edit_plan.segments) - 1:
            return
        shot=self._edit_plan.segments[seg_index]
        key=self._current_transition_id()
        if key in ("auto","random","cut"):key="cross_dissolve"
        if shot.transition_to_next!="cut":key="cut"
        self.studio.edit("effect","transition-"+key,[seg_index])

    def _on_preset_changed(self, preset_name: str) -> None:
        preset = get_preset(preset_name)
        self._music.reset(preset_name)
        self._camera.reset(preset_name)
        self._visual.reset(preset_name)
        self._preset_desc_label.setText(preset.description)
        self._syncing_preset = True
        try:
            self._trans_dur_slider.setValue(int(round(max(0.20, min(1.50, preset.transition_duration)) * 100)))
            self._trans_dur_label.setText(f"{self._trans_dur_slider.value() / 100.0:.2f}s")
            self._trans_int_slider.setValue(int(round(max(0.0, min(1.0, preset.transition_intensity)) * 100)))
            self._trans_int_label.setText(f"{self._trans_int_slider.value()}%")
            self._beat_fx_check.setChecked(preset.beat_effects_default)
        finally:
            self._syncing_preset = False
        self._invalidate_preview_cache(f"Preset changed to {preset_name}")

    def _on_add_videos(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Select Source Videos",
            "",
            "Video Files (*.mp4 *.mov *.mkv *.avi *.webm *.m4v);;All Files (*.*)",
        )
        if not files:
            return

        self.studio.guard(lambda:self.studio.bin.ingest(files))

    def _allow_reset(self):
        plan = self._edit_plan
        if plan and any(f.get("lock") for f in plan.track_flags.values()):
            self._set_status("Unlock all tracks before resetting the timeline.")
            return False
        if plan and plan.layers:
            return QMessageBox.question(self,"Reset timeline","This clears the sequence and layers. Continue?") == QMessageBox.Yes
        return True

    def _remove_selected_videos(self) -> None:
        selected = self._video_list.selectedItems()
        if not selected:
            return
        if not self._allow_reset():return
        to_remove = {item.data(Qt.ItemDataRole.UserRole) for item in selected}
        self._video_infos = [v for v in self._video_infos if v.path not in to_remove]
        for p in to_remove:
            for scene in self._scene_cache.pop(p, []):
                self._music.notes.pop(scene.clip_id,None)
        self._music.update_summary()
        self._edit_plan = None
        self._plan_signature = None
        self._selected_transition_indices = None
        self._invalidate_preview_cache("Videos updated")
        self._waveform_widget.set_edit_plan(None)
        self._timeline_widget.set_edit_plan(None);self.studio.clear_history()
        self._plan_summary_label.setText("Videos changed — click Auto Edit")
        self._refresh_video_list()
        self._update_button_states()

    def _clear_videos(self) -> None:
        if not self._allow_reset():return
        self._video_infos.clear()
        self._scene_cache.clear()
        self._music.notes.clear()
        self._music.update_summary()
        self._edit_plan = None
        self._plan_signature = None
        self._selected_transition_indices = None
        self._invalidate_preview_cache("Videos cleared")
        self._waveform_widget.set_edit_plan(None)
        self._timeline_widget.set_edit_plan(None);self.studio.clear_history()
        self._plan_summary_label.setText("No edit plan generated yet")
        self._refresh_video_list()
        self._update_button_states()

    def _on_add_music(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Music Track (MP3 or WAV)",
            "",
            "Audio Files (*.mp3 *.wav *.m4a *.flac);;All Files (*.*)",
        )
        if not path:
            return

        if not self._allow_reset():return
        self._load_music(path)

    def _load_music(self,path):
        def _task(progress_cb, log_cb, cancel_event):
            from ..output import local
            local(path)
            log_cb(f"Analyzing music track: {os.path.basename(path)}")
            return analyze_audio(path, progress_cb=progress_cb, cancel_event=cancel_event)

        self._start_worker(_task, self._accept_music)

    def _accept_music(self, analysis: AudioAnalysis) -> None:
        if self._audio_analysis and self._audio_analysis.path!=analysis.path:
            self._music.cues=()
            self._music.notes={k:(v[0],v[1],()) for k,v in self._music.notes.items()}
            self._music.update_summary()
        self._audio_analysis = analysis
        self.studio.auto.refresh()
        self._edit_plan = None
        self._plan_signature = None
        self._selected_transition_indices = None
        self._invalidate_preview_cache()
        self._bpm_badge.setText(f"{analysis.bpm:.1f} BPM")
        self._music_name_label.setText(
            f"{os.path.basename(analysis.path)}  ({_fmt_dur(analysis.duration)})"
        )
        self._waveform_widget.set_audio(tune(analysis,self._music.snapshot()))
        self._waveform_widget.set_edit_plan(None)
        self._timeline_widget.set_edit_plan(None);self.studio.clear_history()
        self._plan_summary_label.setText("Music ready — click Auto Edit")
        self._preview_widget.load_audio_only(analysis.path)
        self._log(
            f"Music ready: {analysis.bpm:.1f} BPM, {len(analysis.beat_times)} beats, "
            f"duration {analysis.duration:.2f}s"
        )
        self._update_button_states()

        self.studio.bin.refresh()

    def _planner_options(self):
        return dict(preset_name=self._preset_combo.currentText(),allow_slow_motion=self._slowmo_check.isChecked(),
            transition_override=self._current_transition_id(),transition_duration=self._current_trans_duration(),
            transition_intensity=self._current_trans_intensity(),beat_effects_enabled=self._beat_fx_check.isChecked(),
            apply_transitions_mode=self._current_apply_mode(),selected_transition_indices=self._selected_transition_indices,
            director=self._music.snapshot())

    def _tag_scenes(self):
        if not self._video_infos:
            QMessageBox.information(self,__app_name__,"Import videos first.")
            return
        def edit(clips):
            dialog=SceneEditor(self,clips,self._music.notes,self._music.cues if self._music.sync.isChecked() else (),
                               self._waveform_widget._playhead_sec)
            if self._audio_analysis:
                for sec in self._audio_analysis.sections:
                    if sec.get("climax") or sec["kind"] in ("Chorus?","Drop"):
                        label="Climax" if sec.get("climax") else sec["kind"]
                        dialog.lyric.addItem(f"{sec['start']:.3f}s   Estimated {label}",sec["start"])
            if dialog.exec():
                self._music.notes=dialog.data
                self._music.update_summary()
                self._music.enable.setChecked(True)
                self._on_settings_changed()
                self._set_status("Scene edits saved. Auto Edit regenerates the plan with these locks.")
        self._start_worker(self._scan_scenes,edit)

    def _scan_scenes(self,progress_cb,log_cb,cancel_event):
        # Detect scenes only for videos not yet in cache
        pending = [v for v in self._video_infos if v.path not in self._scene_cache]
        for i, vi in enumerate(pending):
            if cancel_event.is_set():
                raise RuntimeError("Cancelled by user.")
            progress_cb(
                f"Detecting scenes in {os.path.basename(vi.path)} ({i + 1}/{len(pending)})...",
                0.05 + 0.75 * (i / max(1, len(pending))),
            )
            clips = detect_scenes_for_video(
                vi,
                thumbnail_dir=self._thumb_dir,
                threshold=27.0,
                cancel_event=cancel_event,
            )
            self._scene_cache[vi.path] = clips
            log_cb(f"Found {len(clips)} scene(s) in {os.path.basename(vi.path)}")

        all_clips: List[SceneClip] = []
        for vi in self._video_infos:
            all_clips.extend(self._scene_cache.get(vi.path, []))

        log_cb(f"Tracking: {detector().status}. {sum(any(p[-1] for p in c.track) for c in all_clips)} scenes with tracked faces.")
        return all_clips

    def _build_plan_task(self, progress_cb, log_cb, cancel_event) -> EditPlan:
        if not self._video_infos or self._audio_analysis is None:
            raise ValueError("Import videos and music first.")
        options=self._job_options if self._worker else self._planner_options()
        all_clips=self._scan_scenes(progress_cb,log_cb,cancel_event)
        progress_cb("Building beat-synchronized edit plan...",.88)
        self._plan_seed_counter+=1
        plan=create_edit_plan(self._audio_analysis,all_clips,seed=self._plan_seed_counter,**options)
        progress_cb(f"Auto Edit complete ({len(plan.segments)} cuts synced to beats).", 1.0)
        return plan

    def _mark_effects(self,plan):
        from ..overrides import resolve
        plan.camera_marks,plan.visual_marks=resolve(plan,self._camera.snapshot(self._plan_seed_counter),self._visual.snapshot(self._plan_seed_counter))
        cfg=self._music.snapshot()
        plan.lyrics=cfg.lyrics
        plan.subtitle_style=cfg.style
        self._timeline_widget.update()

    def _apply_new_plan(self, plan: EditPlan) -> None:
        self._mark_effects(plan)
        self._edit_plan = plan
        self._camera.timeline(plan)
        self._plan_signature = self._current_plan_signature()
        self._refresh_video_list()
        self._waveform_widget.set_edit_plan(plan)
        self._timeline_widget.set_edit_plan(plan)
        active_trans = sum(1 for s in plan.segments[:-1] if s.transition_to_next != "cut" and s.transition_duration > 0)
        self._plan_summary_label.setText(
            f"{plan.profile or plan.preset_name} • {len(plan.segments)} cuts • {active_trans} transitions • "
            f"{len(plan.visual_marks)} VFX • {_fmt_dur(plan.total_duration)}"
        )
        self._log(
            f"Edit plan ready [{plan.preset_name}]: {len(plan.segments)} clips, "
            f"{active_trans} transitions ({TRANSITION_LABELS.get(plan.transition_mode, plan.transition_mode)}, "
            f"{plan.transition_duration:.2f}s @ {int(round(plan.transition_intensity * 100))}%), "
            f"{plan.beat_effects_segments_count} beat-FX clips, {plan.slow_mo_segments_count} slow-mo, "
            f"total {plan.total_duration:.2f}s"
        )
        self._update_button_states()

    def _on_auto_edit(self) -> None:
        if self.tabs.currentWidget() is self.studio.auto:
            self.studio.guard(self.studio.auto.generate)
        else:
            self.studio.build()

    def _preview_camera(self, visual=False):
        if not self._video_infos:
            QMessageBox.information(self, __app_name__, "Import a video to preview an effect.")
            return
        config = (self._visual if visual else self._camera).snapshot(self._plan_seed_counter)
        if self._edit_plan:
            src = self._edit_plan.segments[0 if visual else (config.selected or (0,))[0]]
        else:
            v = self._video_infos[0]
            src = EditSegment(0, "preview", v.path, 0, 0, v.duration, 0, v.duration)
        self._invalidate_preview_cache()
        path = os.path.join(self._preview_dir, f"preview_camera_{time.time_ns()}.mp4")
        self._owned_previews.add(path)
        task = audition_task(src, config, self._preset_combo.currentText(),
                             self._aspect_combo.currentText(), self._gpu_check.isChecked(),
                             path, self._audio_analysis.bpm if self._audio_analysis else 120, visual=visual)
        def ready(result):
            self._preview_dirty = False
            self._preview_widget.load_video(result[0], auto_play=True)
        self._start_worker(task, ready)

    def _on_preview(self) -> None:
        self.studio.preview()

    def _cleanup_old_previews(self, keep_path: str) -> None:
        protected = {os.path.normcase(os.path.realpath(v.path)) for v in self._video_infos}
        protected.add(os.path.normcase(os.path.realpath(keep_path)))
        if self._audio_analysis:protected.add(os.path.normcase(os.path.realpath(self._audio_analysis.path)))
        for fpath in tuple(self._owned_previews):
            if os.path.normcase(os.path.realpath(fpath)) in protected:continue
            try:
                if os.path.isfile(fpath) and not os.path.islink(fpath):os.remove(fpath)
                self._owned_previews.discard(fpath)
            except OSError:
                pass  # A Qt decoder may still hold the file. Retry after release.

    def _on_export_video(self) -> None:
        self.studio.export()

    def _get_output_folder_target(self) -> tuple[str, Optional[str]]:
        """Return (folder_path, file_to_select_or_None) for Open Output Folder."""
        if self._last_export_path and os.path.exists(self._last_export_path):
            return os.path.dirname(os.path.abspath(self._last_export_path)), os.path.abspath(self._last_export_path)
        videos_dir = os.path.join(os.path.expanduser("~"), "Videos")
        if os.path.isdir(videos_dir):
            return videos_dir, None
        return os.path.abspath(self._preview_dir), None

    def _on_open_output_folder(self) -> None:
        folder, file_to_select = self._get_output_folder_target()
        os.makedirs(folder, exist_ok=True)
        try:
            if os.name == "nt":
                if file_to_select and os.path.isfile(file_to_select):
                    subprocess.Popen(["explorer", f"/select,{file_to_select}"])
                else:
                    os.startfile(folder)  # type: ignore[attr-defined]
            else:
                subprocess.Popen(["xdg-open", folder])
            self._log(f"Opened output folder: {folder}")
        except Exception as exc:
            QMessageBox.warning(self, __app_name__, f"Could not open folder:\n{folder}\n\n{exc}")

    def _on_cancel(self) -> None:
        if self._cancel_event and not self._cancel_event.is_set():
            self._cancel_event.set()
            self._set_status("Cancelling operation...")
            self._log("Cancel requested — stopping current task...")

    def closeEvent(self, event) -> None:
        if self._cancel_event:
            self._cancel_event.set()
        if self._worker and self._worker.isRunning():
            event.ignore()
            self._worker.finished.connect(self.close, Qt.ConnectionType.QueuedConnection)
            if not self._worker.isRunning():
                self.close()
            return
        self.studio.auto_proxy.stop()
        self.studio.bin.pool.clear()
        if self.studio.bin.pool.activeThreadCount():
            from PySide6.QtCore import QTimer
            event.ignore()
            QTimer.singleShot(100,self.close)
            return
        self._preview_widget.stop_and_clear_source()
        self._cleanup_old_previews('')
        self.studio.autosave()
        super().closeEvent(event)
