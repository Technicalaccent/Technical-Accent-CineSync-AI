"""Interactive QPainter waveform widget showing beats, energy curve, edit cuts, and playhead."""

from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from ..models import AudioAnalysis, EditPlan


def _fmt_time(seconds: float) -> str:
    s = max(0, int(seconds))
    m, sec = divmod(s, 60)
    return f"{m:02d}:{sec:02d}"


class WaveformWidget(QWidget):
    """Displays music waveform, beat markers, energy curve, cut points, and interactive playhead."""

    seekRequested = Signal(float)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(76)
        self.setMouseTracking(True)
        self.setMaximumHeight(128)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._audio: Optional[AudioAnalysis] = None
        self._plan: Optional[EditPlan] = None
        self._playhead_sec: float = 0.0

    def set_audio(self, audio: Optional[AudioAnalysis]) -> None:
        self._audio = audio
        self._playhead_sec = 0.0
        self.update()

    def set_edit_plan(self, plan: Optional[EditPlan]) -> None:
        self._plan = plan
        self.update()

    def set_playhead(self, seconds: float) -> None:
        self._playhead_sec = max(0.0, seconds)
        self.update()

    def mousePressEvent(self, event) -> None:
        if self._audio and self._audio.duration > 0 and event.button() == Qt.MouseButton.LeftButton:
            ratio = max(0.0, min(1.0, (event.position().x()-12) / max(self.width()-24, 1)))
            target = ratio * self._audio.duration
            self._playhead_sec = target
            self.seekRequested.emit(target)
            self.update()
        super().mousePressEvent(event)

    def mouseMoveEvent(self,event):
        if self._audio:
            from ..structure import section_at
            from ..camera import MOVES
            from ..visual import LABELS
            t=max(0,min(1,(event.position().x()-12)/max(1,self.width()-24)))*self._audio.duration
            info=section_at(self._audio,t)
            lines=[f"{t:.3f}s"]
            if info:
                lines.append(f"Estimated {info['kind']} | {info['voice']} | {info['bpm']} BPM")
            if self._plan:
                for s in self._plan.segments:
                    if s.timeline_start<=t<s.timeline_end:
                        lines.append(f"Clip {s.index+1} {'[LOCKED]' if s.locked else ''} | {s.transition_to_next}")
                        if s.index in self._plan.camera_marks:
                            lines.append(MOVES[self._plan.camera_marks[s.index][0]])
                        lines.extend(LABELS[k] for k in self._plan.visual_marks.get(s.index,()))
                        break
                lines.extend(text for a,b,text in self._plan.lyrics if a<=t<b)
            self.setToolTip("\n".join(lines))
        super().mouseMoveEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        w = self.width()
        h = self.height()

        # Background card
        painter.fillRect(self.rect(), QColor("#0e1118"))
        painter.setPen(QPen(QColor("#232838"), 1))
        painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 8, 8)

        if not self._audio or not self._audio.waveform_peaks or self._audio.duration <= 0:
            painter.setPen(QColor("#626d82"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Import MP3 or WAV music to view waveform, beats & energy")
            return

        pad_x = 12.0
        pad_top = 21.0
        pad_bottom = 27.0
        draw_w = max(1.0, w - 2 * pad_x)
        draw_h = max(1.0, h - pad_top - pad_bottom)
        mid_y = pad_top + draw_h * 0.5
        dur = self._audio.duration

        font=painter.font()
        font.setPixelSize(10)
        painter.setFont(font)
        last=-100
        for section in self._audio.sections:
            left=int(pad_x+section["start"]/dur*draw_w)
            right=int(pad_x+section["end"]/dur*draw_w)
            kind=section["kind"]
            if section.get("climax"):
                kind="Climax"
            painter.fillRect(left,2,max(1,right-left-1),14,QColor("#533658" if kind in ("Drop","Climax") else "#203544"))
            if left-last>55:
                painter.setPen(QColor("#cde3f5"))
                painter.drawText(left+2,13,kind)
                last=left
        # Draw center axis line
        painter.setPen(QPen(QColor("#22283a"), 1))
        painter.drawLine(QPointF(pad_x, mid_y), QPointF(pad_x + draw_w, mid_y))

        # Draw beat markers (subtle vertical cyan ticks)
        painter.setPen(QPen(QColor(34, 211, 238, 65), 1))
        for index,bt in enumerate(self._audio.beat_times):
            if index < len(self._audio.beat_confidence):
                score = self._audio.beat_confidence[index]
                painter.setPen(QPen(QColor(34,211,238,145 if score>=.65 else 30),1))
            x = pad_x + (bt / dur) * draw_w
            painter.drawLine(QPointF(x, pad_top), QPointF(x, pad_top + draw_h))

        # Draw waveform bars with violet-to-cyan gradient
        grad = QLinearGradient(pad_x, pad_top, pad_x, pad_top + draw_h)
        grad.setColorAt(0.0, QColor("#22d3ee"))
        grad.setColorAt(0.5, QColor("#7c5cff"))
        grad.setColorAt(1.0, QColor("#22d3ee"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(grad)

        peaks = self._audio.waveform_peaks
        bar_count = min(len(peaks), max(40, int(draw_w / 3)))
        step = len(peaks) / bar_count
        bar_w = max(1.4, (draw_w / bar_count) * 0.68)
        for i in range(bar_count):
            s = int(i * step)
            e = max(s + 1, int((i + 1) * step))
            amp = max(peaks[s:e])
            bh = max(2.0, amp * draw_h * 0.88)
            x = pad_x + (i / bar_count) * draw_w
            painter.drawRect(int(x), int(mid_y - bh / 2.0), int(max(1, bar_w)), int(bh))

        # Draw smooth energy curve overlay across top half
        if self._audio.energy_times and self._audio.energy_values:
            path = QPainterPath()
            for i, (et, ev) in enumerate(zip(self._audio.energy_times, self._audio.energy_values)):
                x = pad_x + (et / dur) * draw_w
                y = pad_top + draw_h * (1.0 - ev * 0.85)
                if i == 0:
                    path.moveTo(x, y)
                else:
                    path.lineTo(x, y)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(250, 204, 21, 185), 1.6))
            painter.drawPath(path)

        # Draw edit cut markers (bold magenta/white dashed lines)
        if self._plan and self._plan.segments:
            cut_pen = QPen(QColor(244, 114, 182, 220), 1.6)
            cut_pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(cut_pen)
            for seg in self._plan.segments[1:]:
                x = pad_x + (seg.timeline_start / dur) * draw_w
                painter.drawLine(QPointF(x, pad_top - 4), QPointF(x, pad_top + draw_h + 2))

        for events,color,offset in ((self._audio.strong_beats,"#ffffff",17),(self._audio.bass_hits,"#ff9855",h-27)):
            for t in events:
                painter.fillRect(int(pad_x+t/dur*draw_w),offset,2,5,QColor(color))
        if self._plan:
            for s in self._plan.segments:
                x=int(pad_x+s.timeline_start/dur*draw_w)
                size=max(1,int(s.timeline_duration/dur*draw_w)-1)
                if s.index in self._plan.camera_marks:
                    painter.fillRect(x,h-22,size,3,QColor("#4ad9fe"))
                if s.index in self._plan.visual_marks:
                    painter.fillRect(x,h-18,size,3,QColor("#b993ff"))
                if s.transition_to_next!="cut":
                    painter.fillRect(x+size-1,h-23,3,9,QColor("#6cebad"))
                if s.locked:
                    painter.fillRect(x,15,5,10,QColor("#ffdb65"))
        # Draw playhead
        ph_x = pad_x + min(1.0, max(0.0, self._playhead_sec / dur)) * draw_w
        painter.setPen(QPen(QColor("#ffffff"), 2))
        painter.drawLine(QPointF(ph_x, 4), QPointF(ph_x, h - 4))

        # Legend & time labels
        painter.setPen(QColor("#8b95a7"))
        font = painter.font()
        font.setPointSize(8)
        painter.setFont(font)
        legend="Estimated | White strong beats  Orange bass  Pink cuts  Green blends  Blue camera  Violet VFX  Gold locks"
        if w<670:
            legend="Est. sections | Hover for shot details"
        painter.drawText(56,h-4,legend)
        painter.drawText(int(pad_x), h - 4, _fmt_time(self._playhead_sec))
        painter.drawText(int(w - pad_x - 36), h - 4, _fmt_time(dur))
