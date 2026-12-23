"""Desenho e interação da timeline.

Não decide regra nenhuma: cada gesto vira um comando. Durante o arraste, a prévia é o
próprio comando calculado sobre o projeto (sem alterá-lo), então o que aparece é o que
o domínio faria. Seleção e cursor são estado só da interface.
"""

import math
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QLine, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPen,
    QPolygon,
    QWheelEvent,
)
from PySide6.QtWidgets import QApplication, QMenu, QToolTip, QWidget

from app.application.commands.timeline import (
    DeleteClip,
    MoveClip,
    SetTrackFlags,
    SplitClip,
    TimelineCommand,
    TrimClipEnd,
    TrimClipStart,
)
from app.application.ports import PEAKS_PER_SECOND
from app.domain.project import AceClipProject, Marker
from app.domain.timeline import Clip, Timeline, TimelineError, Track, TrackKind
from app.ui.formatting import format_speed
from app.ui.style import (
    ACCENT,
    ACCENT_HOVER,
    AUDIO_CLIP,
    BACKGROUND,
    BORDER,
    MUTED,
    PANEL,
    RAISED,
    TEXT,
    VIDEO_CLIP,
)
from app.ui.timeline.beats_layer import BeatLayer
from app.ui.timeline.curves import DrawnCurves
from app.ui.timeline.geometry import (
    EDGE_GRIP,
    HEADER_WIDTH,
    RULER_HEIGHT,
    TRACK_HEIGHT,
    TimelineGeometry,
)
from app.ui.timeline.snapping import SNAP_PIXELS, snap, snap_candidates, snap_move
from app.ui.timeline.source_map import SourceMap
from app.ui.timeline.visuals import ClipVisuals

_COLORS = {TrackKind.VIDEO: QColor(VIDEO_CLIP), TrackKind.AUDIO: QColor(AUDIO_CLIP)}
_SELECTED = QColor(ACCENT)
_PLAYHEAD = QColor(ACCENT)
_INVALID = QColor(224, 96, 63, 120)
_CUT_PREVIEW = QColor(224, 64, 48, 110)
_WAVE = "#8fd3b6"


def _db_shift(volume_percent: float) -> float:
    """Picos estão em dB (0–255 = -48 a 0 dB): o volume desloca em vez de multiplicar."""
    if volume_percent <= 0:
        return -255.0
    return 255 * 20 * math.log10(volume_percent / 100) / 48


MAX_STRIP_FRAMES = 12
MARKER_COLORS = (
    ("Dourado", "#f2a81d"),
    ("Vermelho", "#e0603f"),
    ("Azul", "#4aa3d9"),
    ("Verde", "#5fa58a"),
)


@dataclass
class _Drag:
    clip: Clip
    mode: str  # "move", "start" ou "end"
    origin: QPoint
    active: bool = False
    command: TimelineCommand | None = None
    error: str = ""


class TimelineWidget(QWidget):
    command_requested = Signal(object)  # TimelineCommand
    selection_changed = Signal(object)  # clip_id | None
    playhead_changed = Signal(int)
    zoom_requested = Signal(int)
    edit_rejected = Signal(str)  # soltar onde o domínio não permite
    marker_requested = Signal(int)  # quadro
    marker_rename_requested = Signal(str)  # marker_id
    marker_remove_requested = Signal(str)
    marker_color_requested = Signal(str, str)  # marker_id, cor

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self._project: AceClipProject | None = None
        self.geometry_model = TimelineGeometry()
        self.selected_id: str | None = None
        self.playhead = 0
        self._drag: _Drag | None = None
        self._preview: Timeline | None = None
        self._invalid_rect: QRect | None = None
        self._scrubbing = False
        self.visuals: ClipVisuals | None = None
        self.snapping_enabled = True
        self._snap_point: int | None = None  # linha-guia durante o arraste
        self.beats = BeatLayer()
        self.cut_preview: tuple[tuple[int, int], ...] = ()  # trechos de uma prévia
        self._cut_preview_color = _CUT_PREVIEW
        self._curves = DrawnCurves()

    # --- estado ---
    def set_visuals(self, visuals: ClipVisuals) -> None:
        self.visuals = visuals
        visuals.changed.connect(self.update)

    def set_beats(self, by_clip: dict[str, tuple[int, ...]]) -> None:
        """Quadros das batidas por clipe de música (vêm da aplicação)."""
        self.beats.replace_all(by_clip)
        self.update()

    def set_cut_preview(
        self, ranges: tuple[tuple[int, int], ...], color: QColor = _CUT_PREVIEW
    ) -> None:
        """Trechos pintados sobre a timeline: em vermelho, os que uma prévia vai tirar."""
        self.cut_preview = ranges
        self._cut_preview_color = color
        self.update()

    def set_project(self, project: AceClipProject | None) -> None:
        self._project = project
        self._curves.keep({c.clip_id for c in project.timeline.clips()} if project else set())
        self._cancel_drag()
        if self.selected_id is not None and self.clip(self.selected_id) is None:
            self.select(None)
        self.set_playhead(self.playhead)
        self._resize_to_content()

    def reset(self) -> None:
        self.selected_id = None
        self.playhead = 0
        self.geometry_model = TimelineGeometry()

    @property
    def duration(self) -> int:
        return self._project.timeline.duration if self._project else 0

    def clip(self, clip_id: str) -> Clip | None:
        if self._project is None:
            return None
        return next((c for c in self._project.timeline.clips() if c.clip_id == clip_id), None)

    def select(self, clip_id: str | None) -> None:
        if clip_id != self.selected_id:
            self.selected_id = clip_id
            self.selection_changed.emit(clip_id)
            self.update()

    def set_playhead(self, frame: int) -> None:
        frame = max(0, min(frame, self.duration))
        if frame != self.playhead:
            self.playhead = frame
            self.playhead_changed.emit(frame)
            self.update()

    def fit_to(self, width: int) -> None:
        self.geometry_model = self.geometry_model.fitted(self.duration, width)
        self._resize_to_content()

    def set_zoom(self, steps: int) -> None:
        self.geometry_model = self.geometry_model.zoomed(steps, self.duration)
        self._resize_to_content()

    # --- ações ---
    def split_target(self) -> Clip | None:
        """O clipe selecionado, se o cursor está dentro dele; senão o primeiro sob o cursor."""
        if self._project is None:
            return None

        def inside(clip: Clip) -> bool:
            return clip.start < self.playhead < clip.end

        selected = self.clip(self.selected_id) if self.selected_id else None
        if selected is not None and inside(selected):
            return selected
        for track in self.tracks_in_display_order():
            for clip in track.clips:
                if inside(clip):
                    return clip
        return None

    def split_at_playhead(self) -> bool:
        target = self.split_target()
        if target is None:
            return False
        self.command_requested.emit(SplitClip(target.clip_id, self.playhead))
        return True

    def delete_selected(self) -> bool:
        if self.selected_id is None:
            return False
        self.command_requested.emit(DeleteClip(self.selected_id))
        return True

    # --- geometria ---
    def tracks_in_display_order(self) -> list[Track]:
        """Vídeo em cima (a última trilha de vídeo, que cobre as outras, primeiro)."""
        if self._project is None:
            return []
        tracks = (self._preview or self._project.timeline).tracks
        video = [t for t in tracks if t.kind is TrackKind.VIDEO]
        audio = [t for t in tracks if t.kind is TrackKind.AUDIO]
        return video[::-1] + audio

    def clip_rect(self, clip_id: str) -> QRect | None:
        for row, track in enumerate(self.tracks_in_display_order()):
            for clip in track.clips:
                if clip.clip_id == clip_id:
                    return self._rect(row, clip)
        return None

    def _rect(self, row: int, clip: Clip) -> QRect:
        left = self.geometry_model.x_of(clip.start)
        width = max(2, self.geometry_model.x_of(clip.end) - left)
        return QRect(left, RULER_HEIGHT + row * TRACK_HEIGHT + 2, width, TRACK_HEIGHT - 4)

    def _clip_at(self, position: QPoint) -> tuple[Clip, str] | None:
        for row, track in enumerate(self.tracks_in_display_order()):
            for clip in track.clips:
                rect = self._rect(row, clip)
                if not rect.contains(position):
                    continue
                grip = min(EDGE_GRIP, rect.width() // 3)
                if position.x() < rect.left() + grip:
                    return clip, "start"
                if position.x() > rect.right() - grip:
                    return clip, "end"
                return clip, "move"
        return None

    def _track_at(self, y: int) -> Track | None:
        tracks = self.tracks_in_display_order()
        row = (y - RULER_HEIGHT) // TRACK_HEIGHT
        return tracks[row] if y >= RULER_HEIGHT and row < len(tracks) else None

    def sizeHint(self) -> QSize:
        rows = max(2, len(self.tracks_in_display_order()))
        width = self.geometry_model.x_of(self.duration) + 200
        return QSize(width, RULER_HEIGHT + rows * TRACK_HEIGHT)

    def _resize_to_content(self) -> None:
        self.setMinimumSize(self.sizeHint())
        self.updateGeometry()
        self.update()

    # --- mouse e teclado ---
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self._project is None:
            return
        self.setFocus()
        position = event.position().toPoint()
        if position.y() >= RULER_HEIGHT and position.x() < self.header_left + HEADER_WIDTH:
            self._click_header(position)  # desenhado por cima dos clipes
            return
        marker = self.marker_at(position)
        if marker is not None:
            self.set_playhead(marker.frame)
            return
        hit = self._clip_at(position)
        if hit is None:
            self.select(None)
            self._scrubbing = True
            self.set_playhead(self.geometry_model.frame_at(position.x()))
            return
        clip, mode = hit
        self.select(clip.clip_id)
        self._drag = _Drag(clip, mode, position)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        position = event.position().toPoint()
        if self._scrubbing:
            self.set_playhead(self.geometry_model.frame_at(position.x()))
        elif self._drag is not None:
            self._update_drag(position, event.modifiers())
        else:
            hit = self._clip_at(position)
            resizing = hit is not None and hit[1] != "move"
            self.setCursor(Qt.CursorShape.SizeHorCursor if resizing else Qt.CursorShape.ArrowCursor)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self._scrubbing = False
        drag = self._drag
        if drag is None:
            return
        if drag.active:
            self._update_drag(event.position().toPoint(), event.modifiers())
        command = drag.command if drag.active else None
        self._cancel_drag()
        if drag.active and drag.error:
            self.edit_rejected.emit(drag.error)  # o clipe volta, sem janela de erro
        elif command is not None:
            self.command_requested.emit(command)

    def _snap_context(self, clip: Clip, modifiers) -> tuple[set[int], int] | None:
        """Candidatos e alcance em quadros; None com o encaixe desligado ou Alt."""
        if not self.snapping_enabled or modifiers & Qt.KeyboardModifier.AltModifier:
            return None
        timeline = self._project.timeline
        dragged = {member.clip_id for member in timeline.group(clip.clip_id)}
        threshold = int(SNAP_PIXELS / self.geometry_model.pixels_per_frame)
        points = [marker.frame for marker in self._project.markers]
        points += self.beats.snap_points(dragged, self.geometry_model.pixels_per_frame)
        return snap_candidates(timeline, dragged, self.playhead, points), threshold

    def _update_drag(self, position: QPoint, modifiers=Qt.KeyboardModifier.NoModifier) -> None:
        drag = self._drag
        offset = position - drag.origin
        if not drag.active and offset.manhattanLength() < QApplication.startDragDistance():
            return
        drag.active = True
        delta = self.geometry_model.frames_for(offset.x())
        clip = drag.clip
        context = self._snap_context(clip, modifiers)
        point = None
        if drag.mode in ("start", "end"):
            edge = clip.start if drag.mode == "start" else clip.end
            frame = max(0, edge + delta)
            if context is not None:
                point = snap(frame, *context)
                frame = frame if point is None else point
            command_type = TrimClipStart if drag.mode == "start" else TrimClipEnd
            command = command_type(clip.clip_id, frame)
        else:
            start = max(0, clip.start + delta)
            if context is not None:
                start, point = snap_move(start, clip.duration, *context)
            target = self._track_at(position.y())
            track_id = target.track_id if target and target.kind is clip.kind else None
            command = MoveClip(clip.clip_id, start, track_id)
        drag.command, drag.error = command, ""
        self._preview, self._invalid_rect = None, None
        try:
            self._preview = command.apply(self._project)
        except TimelineError as error:
            drag.error = str(error)
            # Mostra onde o usuário tentou soltar; ao soltar, o erro é explicado.
            original = self.clip_rect(clip.clip_id)
            if original is not None and drag.mode == "move":
                left = self.geometry_model.x_of(command.start)
                self._invalid_rect = QRect(
                    left, original.top(), original.width(), original.height()
                )
        self._snap_point = point if self._lands_on(point) else None
        self.update()

    def _lands_on(self, point: int | None) -> bool:
        """A linha-guia só aparece se o clipe realmente ficar no ponto (o domínio pode
        limitar o valor, por exemplo pelo tamanho da mídia)."""
        if point is None or self._preview is None:
            return False
        try:
            _, clip = self._preview.find(self._drag.clip.clip_id)
        except TimelineError:
            return False
        return point in (clip.start, clip.end)

    def _cancel_drag(self) -> None:
        self._drag, self._preview, self._invalid_rect = None, None, None
        self._snap_point = None
        self.update()

    # --- soltar de fora (``timeline/drops.py``) ---
    @property
    def project(self) -> AceClipProject | None:
        return self._project

    def drop_frame(self, x: int, modifiers) -> int:
        """O quadro sob o mouse, encaixado em bordas, cursor e marcadores (Alt: não)."""
        frame = self.geometry_model.frame_at(x)
        if (
            self._project is None
            or not self.snapping_enabled
            or modifiers & Qt.KeyboardModifier.AltModifier
        ):
            return frame
        points = [marker.frame for marker in self._project.markers]
        candidates = snap_candidates(self._project.timeline, set(), self.playhead, points)
        near = snap(frame, candidates, int(SNAP_PIXELS / self.geometry_model.pixels_per_frame))
        return frame if near is None else near

    def track_id_at(self, y: int) -> str | None:
        track = self._track_at(y)
        return None if track is None else track.track_id

    def show_drop(self, preview: Timeline | None, frame: int) -> None:
        self._preview, self._snap_point = preview, frame
        self.update()

    def clear_drop(self) -> None:
        self._cancel_drag()

    def wheelEvent(self, event: QWheelEvent) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom_requested.emit(1 if event.angleDelta().y() > 0 else -1)
            event.accept()
        else:
            event.ignore()  # rolagem normal fica com a área de rolagem

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Teclas fixas; as que o usuário pode trocar estão em ``ui/editing_actions.py``."""
        key = event.key()
        step = 10 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
        if key == Qt.Key.Key_Escape:
            self._cancel_drag()
        elif key == Qt.Key.Key_Left:
            self.set_playhead(self.playhead - step)
        elif key == Qt.Key.Key_Right:
            self.set_playhead(self.playhead + step)
        elif key == Qt.Key.Key_Home:
            self.set_playhead(0)
        elif key == Qt.Key.Key_End:
            self.set_playhead(self.duration)
        else:
            super().keyPressEvent(event)

    # --- desenho ---
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        area = event.rect()
        painter.fillRect(area, QColor(PANEL))
        if self._project is None:
            return
        self._paint_ruler(painter, area)
        self._paint_tracks(painter, area)
        self.beats.paint(painter, self.geometry_model, area, self.height())
        for start, end in self.cut_preview:
            left, right = self.geometry_model.x_of(start), self.geometry_model.x_of(end)
            if right >= area.left() and left <= area.right():
                painter.fillRect(
                    left,
                    RULER_HEIGHT,
                    max(1, right - left),
                    self.height(),
                    self._cut_preview_color,
                )
        if self._invalid_rect is not None:
            painter.fillRect(self._invalid_rect, _INVALID)
        if self._snap_point is not None:
            guide = self.geometry_model.x_of(self._snap_point)
            painter.setPen(QPen(QColor(ACCENT_HOVER), 1, Qt.PenStyle.DashLine))
            painter.drawLine(guide, RULER_HEIGHT, guide, self.height())
        x = self.geometry_model.x_of(self.playhead)
        painter.setPen(QPen(_PLAYHEAD, 2))
        painter.drawLine(x, 0, x, self.height())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_PLAYHEAD)
        painter.drawPolygon(QPolygon([QPoint(x - 7, 0), QPoint(x + 7, 0), QPoint(x, 11)]))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        self._paint_markers(painter)
        self._paint_headers(painter)

    def _source_map(self, clip: Clip) -> SourceMap:
        return SourceMap(clip, self._project.frame_rate, self.geometry_model.pixels_per_frame)

    def _paint_contents(self, painter: QPainter, clip: Clip, rect: QRect, area: QRect) -> None:
        if self.visuals is None:
            return
        source = self._project.media_by_id[clip.media_id]
        visible = rect.intersected(area)
        if visible.isEmpty():
            return
        painter.save()
        painter.setClipRect(rect.adjusted(1, 1, -1, -1))
        if clip.kind is TrackKind.AUDIO:
            self._paint_waveform(painter, clip, source, rect, visible)
        else:
            self._paint_strip(painter, clip, source, rect, visible)
        painter.restore()

    def _paint_waveform(self, painter, clip: Clip, source, rect: QRect, visible: QRect) -> None:
        peaks = self.visuals.peaks(source, clip.stream_index)
        if not peaks:
            return
        painter.setPen(QPen(QColor(_WAVE), 1))
        middle, half = rect.center().y(), rect.height() / 2 - 3
        times = self._source_map(clip)
        left = rect.left()
        step = 2
        shift = _db_shift(float(clip.volume.base))
        curve = (
            self._curves.get(clip.clip_id, "volume", clip.volume) if clip.volume.animated else None
        )
        lines = []
        for x in range(visible.left(), visible.right() + 1, step):
            start = times.seconds(x - left)
            first = max(0, int(start * PEAKS_PER_SECOND))
            last = max(first + 1, int(times.seconds(x - left + step) * PEAKS_PER_SECOND))
            if first >= len(peaks):
                break
            # a onda acompanha o volume (e os keyframes) que vai para a exportação
            if curve is not None:
                shift = _db_shift(curve.value_at(start))
            level = min(255.0, max(0.0, max(peaks[first:last]) + shift))
            height = level / 255 * half
            lines.append(QLine(x, int(middle - height), x, int(middle + height)))
        painter.drawLines(lines)

    def _paint_strip(self, painter, clip: Clip, source, rect: QRect, visible: QRect) -> None:
        """Quadros lado a lado; no máximo ``MAX_STRIP_FRAMES`` por clipe em qualquer zoom."""
        height = rect.height() - 2
        photo = source.info.is_photo
        wide, tall = source.info.video.display_size if photo else (16, 9)
        width = max(8, round(height * min(3, max(1 / 3, wide / tall))))
        count = max(1, min(MAX_STRIP_FRAMES, rect.width() // width))
        spacing = rect.width() / count
        last_second = max(0, int(source.info.duration) - 1)
        times = self._source_map(clip)
        for index in range(count):
            left = rect.left() + round(index * spacing)
            tile = QRect(left, rect.top() + 1, width, height)
            if not tile.intersects(visible):
                continue
            # segundos inteiros: o mesmo quadro serve em vários zooms (cache)
            second = min(last_second, round(times.seconds(left + width / 2 - rect.left())))
            pixmap = self.visuals.frame(source, 0 if photo else max(0, second))
            if pixmap is not None:
                painter.drawPixmap(tile, pixmap)

    def _paint_keyframes(self, painter: QPainter, clip: Clip, rect: QRect, area: QRect) -> None:
        """Losangos pequenos onde o clipe tem keyframes (só os dentro do trecho visível)."""
        names = (
            ("volume",)
            if clip.kind is TrackKind.AUDIO
            else ("brightness", "contrast", "saturation", "zoom", "focus_x", "focus_y")
        )
        source_map = self._source_map(clip)
        # o trecho do clipe que está na tela, com a folga de meio losango
        first = max(rect.left(), area.left() - 5) - rect.left()
        last = min(rect.right() + 1, area.right() + 5) - rect.left()
        start, end = source_map.seconds(first), source_map.seconds(last)
        times: set[float] = set()
        for name in names:
            value = getattr(clip, name)
            if value.animated:
                times.update(self._curves.get(clip.clip_id, name, value).between(start, end))
        if not times:
            return
        painter.setPen(QPen(QColor(BACKGROUND), 1))
        painter.setBrush(QColor(TEXT))
        y = rect.bottom() - 8
        previous = None
        for time in sorted(times):
            x = rect.left() + int(source_map.pixel(time))
            if previous is not None and x - previous < 4:
                continue  # amontoado com o anterior
            previous = x
            painter.drawPolygon(
                QPolygon([QPoint(x, y - 5), QPoint(x + 5, y), QPoint(x, y + 5), QPoint(x - 5, y)])
            )
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def _paint_transition(self, painter: QPainter, clip: Clip, rect: QRect) -> None:
        """Losango no corte e uma barra do tamanho da janela da transição."""
        transition = clip.transition_out
        cut = self.geometry_model.x_of(clip.end)
        left = self.geometry_model.x_of(clip.end - transition.before_right)
        right = self.geometry_model.x_of(clip.end + transition.after_left)
        painter.fillRect(QRect(left, rect.bottom() - 3, max(2, right - left), 4), QColor(ACCENT))
        middle = rect.center().y()
        painter.setPen(QPen(QColor(BACKGROUND), 1))
        painter.setBrush(QColor(ACCENT))
        painter.drawPolygon(
            QPolygon(
                [
                    QPoint(cut, middle - 9),
                    QPoint(cut + 8, middle),
                    QPoint(cut, middle + 9),
                    QPoint(cut - 8, middle),
                ]
            )
        )
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def _paint_fades(self, painter: QPainter, clip: Clip, rect: QRect) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 110))
        for frames, anchor, direction in (
            (clip.fade_in, rect.left(), 1),
            (clip.fade_out, rect.right(), -1),
        ):
            if frames:
                width = max(2, int(frames * self.geometry_model.pixels_per_frame))
                painter.drawPolygon(
                    QPolygon(
                        [
                            QPoint(anchor, rect.top()),
                            QPoint(anchor + direction * width, rect.top()),
                            QPoint(anchor, rect.bottom()),
                        ]
                    )
                )
        painter.setBrush(Qt.BrushStyle.NoBrush)

    # --- marcadores ---
    def _marker_rect(self, marker: Marker) -> QRect:
        x = self.geometry_model.x_of(marker.frame)
        width = 12 + min(60, self.fontMetrics().horizontalAdvance(marker.label))
        return QRect(x, 1, width if marker.label else 10, 13)

    def marker_at(self, position: QPoint) -> Marker | None:
        if self._project is None:
            return None
        return next(
            (
                marker
                for marker in reversed(self._project.markers)
                if self._marker_rect(marker).contains(position)
            ),
            None,
        )

    def _paint_markers(self, painter: QPainter) -> None:
        for marker in self._project.markers:
            rect = self._marker_rect(marker)
            color = QColor(marker.color)
            painter.setPen(QPen(color, 1))
            painter.drawLine(rect.left(), rect.bottom(), rect.left(), self.height())
            painter.fillRect(rect, color)
            if marker.label:
                painter.setPen(QColor(BACKGROUND))
                text = self.fontMetrics().elidedText(
                    marker.label, Qt.TextElideMode.ElideRight, rect.width() - 6
                )
                painter.drawText(rect.adjusted(4, -1, 0, 0), Qt.AlignmentFlag.AlignVCenter, text)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        marker = self.marker_at(event.pos())
        if marker is None:
            return
        self.marker_menu(marker).exec(event.globalPos())

    def marker_menu(self, marker: Marker) -> QMenu:
        menu = QMenu(self)
        rename = menu.addAction("Renomear marcador…")
        rename.triggered.connect(lambda: self.marker_rename_requested.emit(marker.marker_id))
        colors = menu.addMenu("Cor")
        for name, value in MARKER_COLORS:
            item = colors.addAction(name)
            item.triggered.connect(
                lambda _checked=False, v=value: self.marker_color_requested.emit(
                    marker.marker_id, v
                )
            )
        remove = menu.addAction("Remover marcador")
        remove.triggered.connect(lambda: self.marker_remove_requested.emit(marker.marker_id))
        return menu

    # --- botões das trilhas ---
    def header_buttons(self, row: int, track: Track) -> dict[str, QRect]:
        top = RULER_HEIGHT + row * TRACK_HEIGHT + (TRACK_HEIGHT - 22) // 2
        first = QRect(self.header_left + 34, top, 24, 22)
        name = "muted" if track.kind is TrackKind.AUDIO else "hidden"
        return {name: first, "locked": first.translated(28, 0)}

    def _click_header(self, position: QPoint) -> None:
        for row, track in enumerate(self.tracks_in_display_order()):
            for name, rect in self.header_buttons(row, track).items():
                if rect.contains(position):
                    change = {name: not getattr(track, name)}
                    self.command_requested.emit(SetTrackFlags(track.track_id, **change))
                    return

    def _paint_button(self, painter: QPainter, rect: QRect, name: str, active: bool) -> None:
        painter.setPen(QPen(QColor(ACCENT if active else BORDER), 1))
        painter.setBrush(QColor(PANEL))
        painter.drawRoundedRect(rect, 4, 4)
        painter.setPen(QPen(QColor(ACCENT if active else MUTED), 1.5))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        c = rect.center()
        if name == "muted":
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "M")
        elif name == "hidden":  # olho (riscado quando oculto)
            painter.drawEllipse(c, 7, 4)
            painter.drawEllipse(c, 1, 1)
            if active:
                painter.drawLine(c.x() - 7, c.y() + 6, c.x() + 7, c.y() - 6)
        else:  # cadeado (aro aberto quando destravado)
            painter.drawRect(c.x() - 5, c.y() - 1, 10, 7)
            painter.drawArc(QRect(c.x() - 4, c.y() - 7, 8, 11), 0, 180 * 16)
            if not active:
                painter.fillRect(QRect(c.x() + 3, c.y() - 4, 3, 3), QColor(PANEL))
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.ToolTip and self._project is not None:
            text = self.tooltip_at(event.pos())
            QToolTip.showText(event.globalPos(), text, self)
            return True
        return super().event(event)

    def tooltip_at(self, position: QPoint) -> str:
        for row, track in enumerate(self.tracks_in_display_order()):
            for name, rect in self.header_buttons(row, track).items():
                if rect.contains(position):
                    return {
                        "muted": "Silenciar a trilha",
                        "hidden": "Ocultar a trilha",
                        "locked": "Travar a trilha",
                    }[name]
        marker = self.marker_at(position)
        return marker.label if marker else ""

    def _paint_ruler(self, painter: QPainter, area: QRect) -> None:
        fps = max(1, round(self._project.frame_rate.as_float()))
        step = self.geometry_model.tick_step(fps)
        first = self.geometry_model.frame_at(area.left()) // step * step
        last = self.geometry_model.frame_at(area.right()) + step
        painter.setPen(QColor(MUTED))
        for frame in range(first, last, step):
            x = self.geometry_model.x_of(frame)
            painter.drawLine(x, RULER_HEIGHT - 6, x, RULER_HEIGHT)
            seconds = int(frame * self._project.frame_rate.frame_duration)
            label = f"{seconds // 60}:{seconds % 60:02d}"
            if step < fps:
                label += f"+{frame % fps}"
            painter.drawText(x + 3, RULER_HEIGHT - 8, label)

    def _paint_tracks(self, painter: QPainter, area: QRect) -> None:
        tracks = self.tracks_in_display_order()
        media = self._project.media_by_id
        linked = self._linked_to_selection()
        for row, track in enumerate(tracks):
            top = RULER_HEIGHT + row * TRACK_HEIGHT
            painter.setPen(QColor(BORDER))
            painter.drawLine(0, top + TRACK_HEIGHT - 1, self.width(), top + TRACK_HEIGHT - 1)
            for clip in track.clips:
                rect = self._rect(row, clip)
                if not rect.intersects(area):
                    continue
                painter.fillRect(rect, _COLORS[clip.kind])
                self._paint_contents(painter, clip, rect, area)
                self._paint_fades(painter, clip, rect)
                painter.setPen(QPen(_SELECTED if clip.clip_id in linked else QColor(BACKGROUND), 2))
                painter.drawRect(rect.adjusted(0, 0, -1, -1))
                source = media[clip.media_id]
                text = source.display_name
                title = next(
                    (a.title for a in source.info.audio if a.index == clip.stream_index), ""
                )
                if clip.kind is TrackKind.AUDIO and title:
                    text = f"{title} — {text}"
                if clip.ramp:
                    text = f"Rampa · {text}"
                elif clip.speed != 1:
                    text = f"{format_speed(clip.speed)} · {text}"
                label = rect.adjusted(4, 3, -4, 0)
                label.setHeight(self.fontMetrics().height() + 2)
                label.setWidth(min(label.width(), self.fontMetrics().horizontalAdvance(text) + 6))
                painter.fillRect(label, QColor(0, 0, 0, 120))  # legível sobre quadros e ondas
                painter.setPen(QColor(TEXT))
                painter.drawText(label.adjusted(3, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, text)
            for clip in track.clips:
                self._paint_keyframes(painter, clip, self._rect(row, clip), area)
                if clip.transition_out is not None:
                    self._paint_transition(painter, clip, self._rect(row, clip))
            if track.muted or track.hidden or track.locked:
                # Escurece junto com os clipes, para cursor e marcadores ficarem por cima.
                alpha = 90 if track.muted or track.hidden else 45
                painter.fillRect(
                    QRect(0, top, self.width(), TRACK_HEIGHT - 1), QColor(0, 0, 0, alpha)
                )

    @property
    def header_left(self) -> int:
        """Borda esquerda visível: os nomes das trilhas acompanham a rolagem."""
        return max(0, -self.x())

    def track_names(self) -> list[str]:
        """``V2, V1, A1, A2...`` na ordem de exibição."""
        tracks = self.tracks_in_display_order()
        videos = sum(track.kind is TrackKind.VIDEO for track in tracks)
        names = [f"V{videos - index}" for index in range(videos)]
        return names + [f"A{index + 1}" for index in range(len(tracks) - videos)]

    def _paint_headers(self, painter: QPainter) -> None:
        tracks = self.tracks_in_display_order()
        for row, (name, track) in enumerate(zip(self.track_names(), tracks, strict=True)):
            header = QRect(
                self.header_left, RULER_HEIGHT + row * TRACK_HEIGHT, HEADER_WIDTH, TRACK_HEIGHT
            )
            painter.fillRect(header.adjusted(0, 0, -2, -1), QColor(RAISED))
            painter.setPen(QColor(TEXT))
            painter.drawText(header.adjusted(0, 0, -62, 0), Qt.AlignmentFlag.AlignCenter, name)
            for button, rect in self.header_buttons(row, track).items():
                self._paint_button(painter, rect, button, getattr(track, button))

    def _linked_to_selection(self) -> set[str]:
        if self.selected_id is None or self._project is None:
            return set()
        timeline = self._preview or self._project.timeline
        try:
            return {clip.clip_id for clip in timeline.group(self.selected_id)}
        except TimelineError:
            return set()
