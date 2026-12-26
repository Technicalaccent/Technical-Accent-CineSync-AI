"""Built-in video/audio preview player using PySide6 QtMultimedia."""

from __future__ import annotations

import os
from typing import Optional

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QPainter
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoFrame
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)


def _fmt_ms(ms: int) -> str:
    sec = max(0, ms // 1000)
    m, s = divmod(sec, 60)
    return f"{m:02d}:{s:02d}"


class PausedFrame(QWidget):
    """Keep the last decoded frame visible when paused, also on software Qt backends."""
    image = None

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.black)
        if self.image is not None and not self.image.isNull():
            size = self.image.size().scaled(self.size(), Qt.KeepAspectRatio)
            rect = self.rect()
            rect.setSize(size)
            rect.moveCenter(self.rect().center())
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            painter.drawImage(rect, self.image)


class PreviewWidget(QWidget):
    """Plays rendered preview MP4 (or imported music track) inside the main window."""

    positionChangedSec = Signal(float)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._media_path: Optional[str] = None
        self._is_seeking = False
        self._duration_ms = 0

        self._audio_output = QAudioOutput(self)
        self._audio_output.setVolume(0.85)
        self._player = QMediaPlayer(self)
        self._player.setAudioOutput(self._audio_output)

        self._stack = QStackedWidget()

        # Placeholder page
        self._placeholder = QLabel(
            "Preview Area\n\nImport videos & music, click Auto Edit, then Preview to watch\nyour beat-synced edit here before exporting."
        )
        self._placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._placeholder.setWordWrap(True)
        self._placeholder.setStyleSheet(
            "background-color: #0b0d12; color: #6e7990; border: 1px solid #232838; "
            "border-radius: 8px; font-size: 12px; padding: 12px;"
        )
        self._stack.setMinimumHeight(110)

        # Video page
        self._video_widget = QVideoWidget()
        self._video_widget.setStyleSheet("background-color: #000000; border-radius: 8px;")
        self._player.setVideoOutput(self._video_widget)

        self._stack.addWidget(self._placeholder)
        self._stack.addWidget(self._video_widget)
        self._still = PausedFrame()
        self._stack.addWidget(self._still)
        self._video_widget.videoSink().videoFrameChanged.connect(self._paused_frame)
        self._stack.setCurrentWidget(self._placeholder)

        # Transport controls
        controls = QHBoxLayout()
        controls.setContentsMargins(0, 6, 0, 0)
        controls.setSpacing(8)

        self._play_btn = QPushButton("Play")
        self._play_btn.setObjectName("SmallIconButton")
        self._play_btn.setFixedWidth(72)
        self._play_btn.setEnabled(False)
        self._play_btn.clicked.connect(self.toggle_play)

        self._seek_slider = QSlider(Qt.Orientation.Horizontal)
        self._seek_slider.setRange(0, 0)
        self._seek_slider.setEnabled(False)
        self._seek_slider.sliderPressed.connect(self._on_slider_pressed)
        self._seek_slider.sliderReleased.connect(self._on_slider_released)

        self._time_label = QLabel("00:00 / 00:00")
        self._time_label.setObjectName("MutedLabel")
        self._time_label.setMinimumWidth(86)
        self._time_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self._mute_btn = QPushButton("Mute")
        self._mute_btn.setObjectName("SmallIconButton")
        self._mute_btn.setFixedWidth(64)
        self._mute_btn.clicked.connect(self._toggle_mute)

        controls.addWidget(self._play_btn)
        controls.addWidget(self._seek_slider, 1)
        controls.addWidget(self._time_label)
        controls.addWidget(self._mute_btn)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._stack, 1)
        layout.addLayout(controls)

        self._player.positionChanged.connect(self._on_position_changed)
        self._player.durationChanged.connect(self._on_duration_changed)
        self._player.playbackStateChanged.connect(self._on_state_changed)

    def load_video(self, path: str, auto_play: bool = True) -> None:
        if not path or not os.path.isfile(path):
            return
        self._media_path = path
        self._player.stop()
        self._player.setSource(QUrl.fromLocalFile(os.path.abspath(path)))
        self._stack.setCurrentWidget(self._video_widget)
        self._play_btn.setEnabled(True)
        self._seek_slider.setEnabled(True)
        if auto_play:
            self._player.play()

    def load_audio_only(self, path: str) -> None:
        """Allow auditioning the imported music track before rendering a video preview."""
        if not path or not os.path.isfile(path):
            return
        self._media_path = path
        self._player.stop()
        self._player.setSource(QUrl.fromLocalFile(os.path.abspath(path)))
        self._placeholder.setText(
            f"Music Loaded: {os.path.basename(path)}\n\nPress Play to audition the music,\nor click Auto Edit → Preview to watch the video."
        )
        self._stack.setCurrentWidget(self._placeholder)
        self._play_btn.setEnabled(True)
        self._seek_slider.setEnabled(True)

    def stop_and_clear_source(self) -> None:
        """Release the active file handle so preview files can be overwritten on Windows."""
        self._player.stop()
        self._player.setSource(QUrl())
        self._video_widget.videoSink().setVideoFrame(QVideoFrame())
        self._media_path=""
        self._still.image = None
        self._play_btn.setEnabled(False)
        self._seek_slider.setEnabled(False)
        self._placeholder.setText("Render Preview to view this edit.")
        self._stack.setCurrentWidget(self._placeholder)

    def toggle_play(self) -> None:
        if self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self._player.pause()
        else:
            self._player.play()

    def seek_seconds(self, seconds: float) -> None:
        if self._duration_ms > 0:
            ms = max(0, min(self._duration_ms, round(seconds * 1000)))
            self._player.setPosition(ms)

    def _toggle_mute(self) -> None:
        muted = not self._audio_output.isMuted()
        self._audio_output.setMuted(muted)
        self._mute_btn.setText("Unmute" if muted else "Mute")

    def _on_slider_pressed(self) -> None:
        self._is_seeking = True

    def _on_slider_released(self) -> None:
        self._is_seeking = False
        self._player.setPosition(self._seek_slider.value())

    def _on_position_changed(self, pos_ms: int) -> None:
        if not self._is_seeking:
            self._seek_slider.setValue(pos_ms)
        self._time_label.setText(f"{_fmt_ms(pos_ms)} / {_fmt_ms(self._duration_ms)}")
        self.positionChangedSec.emit(pos_ms / 1000.0)

    def _on_duration_changed(self, dur_ms: int) -> None:
        self._duration_ms = max(0, dur_ms)
        self._seek_slider.setRange(0, self._duration_ms)
        self._time_label.setText(f"{_fmt_ms(self._player.position())} / {_fmt_ms(self._duration_ms)}")

    def _on_state_changed(self, state: QMediaPlayer.PlaybackState) -> None:
        if state == QMediaPlayer.PlaybackState.PausedState:
            self._paused_frame(self._video_widget.videoSink().videoFrame())
        elif self._stack.currentWidget() is self._still:
            self._stack.setCurrentWidget(self._video_widget)
        self._play_btn.setText("Pause" if state == QMediaPlayer.PlaybackState.PlayingState else "Play")

    def _paused_frame(self, frame):
        if (self._player.playbackState() == QMediaPlayer.PlaybackState.PausedState
                and frame.isValid() and not self._video_widget.isFullScreen()
                and self._stack.currentWidget() is not self._placeholder):
            image = frame.toImage()
            if not image.isNull():
                self._still.image = image
                self._stack.setCurrentWidget(self._still)
                self._still.update()

    def fullscreen(self):
        if self._stack.currentWidget() is self._still:
            self._stack.setCurrentWidget(self._video_widget)
        self._video_widget.setFullScreen(True)
