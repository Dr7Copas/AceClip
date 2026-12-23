"""Área do preview: vídeo (ou aviso, ou quadro exato) e os controles de reprodução."""

from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.domain.frame_rate import FrameRate
from app.domain.timing import frames_to_seconds
from app.ui.formatting import format_clock
from app.ui.framing.stage import FramingStage
from app.ui.preview.controller import AUDIO_ONLY, FAILED, NOTHING, PHOTO
from app.ui.preview.icons import play_icon
from app.ui.style import ACCENT, HEADING_STYLE, MUTED, MUTED_STYLE

PREVIEW_NOTE = (
    "Com “Efeitos ao tocar”, os trechos com efeitos são preparados em segundo plano; até ficarem "
    "prontos, aparece o vídeo original. Aproximado: pode engasgar nos cortes e toca até dois "
    "áudios ao mesmo tempo (o do vídeo e mais um, como uma música)."
)


class PreviewPanel(QWidget):
    play_toggled = Signal()
    start_requested = Signal()
    end_requested = Signal()
    effects_toggled = Signal(bool)
    framing_toggled = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("panel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        title = QLabel("Preview")
        title.setStyleSheet(HEADING_STYLE)
        title.setToolTip(PREVIEW_NOTE)
        header = QHBoxLayout()
        header.addWidget(title)
        header.addStretch()
        self.effects_label = QLabel()
        self.effects_label.setStyleSheet(MUTED_STYLE)
        header.addWidget(self.effects_label)
        self.effects_box = QCheckBox("Efeitos ao tocar")
        self.effects_box.setChecked(True)
        self.effects_box.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.effects_box.setToolTip(
            "Mostra cor, zoom, transições, legendas e imagens com o vídeo tocando. O AceClip "
            "prepara os próximos 30 segundos em segundo plano. Desligue se o computador ficar "
            "lento; o vídeo exportado não muda."
        )
        self.effects_box.toggled.connect(lambda _on: self._announce_effects())
        self.effects_box.hide()  # só com os players de efeitos ligados
        header.addWidget(self.effects_box)
        self.framing_button = QPushButton("Enquadrar")
        self.framing_button.setCheckable(True)
        self.framing_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.framing_button.setToolTip(
            "Mostra a gravação inteira e o resultado lado a lado, para escolher as partes que "
            "aparecem. Efeitos, legendas e transições só aparecem no resultado com o vídeo "
            "pausado; desligue para vê-los tocando."
        )
        self.framing_button.toggled.connect(self._on_framing)
        header.addWidget(self.framing_button)
        layout.addLayout(header)

        self.message_label = QLabel()
        self.message_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message_label.setStyleSheet(f"background: #000000; color: {MUTED};")
        self.stack = QStackedWidget()
        self.stack.addWidget(self.message_label)
        self.still_label = QLabel()  # quadro exato (cor e fade) com o vídeo pausado
        self.still_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.still_label.setStyleSheet("background: #000000;")
        self.still_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.stack.addWidget(self.still_label)
        self.framing = FramingStage()
        self.stack.addWidget(self.framing)
        self._still: QPixmap | None = None
        self._photo_failed = False
        self._photo: QPixmap | None = None  # sem efeitos, até a imagem certa ficar pronta
        self._video: QWidget | None = None
        self._showing_video = False
        self._message: str | None = ""
        self._effects = False  # o widget do vídeo está mostrando um trecho com efeitos
        # Legenda com o vídeo tocando, numa faixa abaixo dele: no Windows o vídeo do Qt é uma
        # janela nativa e nada desenhado por cima aparece. Pausado, o quadro exato já vem com
        # a legenda gravada, como na exportação.
        self.caption_label = QLabel()
        self.caption_label.setObjectName("liveCaption")
        self.caption_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.caption_label.setWordWrap(True)
        self.caption_label.setTextFormat(Qt.TextFormat.PlainText)
        self.caption_label.setStyleSheet(
            "background: #000000; color: #ffffff; font-size: 15px; font-weight: 800;"
            "padding: 2px 8px;"
        )
        self.caption_label.setToolTip(
            "Legenda do momento. Na exportação ela é gravada sobre o vídeo; pause para ver "
            "exatamente como fica."
        )
        self.caption_label.hide()
        self._caption = ""
        self.stack.setMinimumHeight(120)
        layout.addWidget(self.stack, 1)
        layout.addWidget(self.caption_label)

        bar = QHBoxLayout()
        self.time_label = QLabel()
        self.time_label.setStyleSheet(f"color: {ACCENT}; font-weight: 600;")
        self.total_label = QLabel()
        self.total_label.setStyleSheet(MUTED_STYLE)
        bar.addWidget(self.time_label)
        bar.addWidget(self.total_label)
        bar.addStretch()
        self.start_button = QPushButton("|◀")
        self.start_button.setToolTip("Ir para o início (Home)")
        self.play_button = QPushButton()
        self.play_button.setObjectName("primary")
        self.play_button.setMinimumWidth(56)
        self.play_button.setIconSize(QSize(16, 16))
        self.set_playing(False)
        self.end_button = QPushButton("▶|")
        self.end_button.setToolTip("Ir para o fim (End)")
        self.play_button.clicked.connect(self.play_toggled)
        self.start_button.clicked.connect(self.start_requested)
        self.end_button.clicked.connect(self.end_requested)
        for button in (self.start_button, self.play_button, self.end_button):
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            bar.addWidget(button)
        bar.addStretch()
        layout.addLayout(bar)

    def set_video_widget(self, widget: QWidget) -> None:
        self._video = widget
        self.stack.addWidget(widget)

    def show_message(self, message: str | None) -> None:
        """``None`` mostra o vídeo; texto (mesmo vazio) cobre com tela preta e aviso."""
        self._message = message
        self._showing_video = message is None and self._video is not None
        if not self._showing_video:
            self._show_text()
        self._refresh()

    def _show_text(self) -> None:
        failed = self._message == PHOTO and self._photo_failed
        self.message_label.setText(FAILED if failed else self._message or "")

    def show_still(self, path: Path) -> None:
        pixmap = QPixmap(str(path))
        self._still = None if pixmap.isNull() else pixmap
        self._refresh()

    def clear_still(self) -> None:
        self._still = None
        self._refresh()

    def show_photo(self, image: QImage | None) -> None:
        self._photo = None if image is None else QPixmap.fromImage(image)
        self._photo_failed = False
        self._show_text()
        self._refresh()

    def show_photo_failed(self) -> None:
        self._photo_failed = True
        self._show_text()

    def set_captions_available(self, available: bool) -> None:
        """Reserva a faixa só em projetos com legendas (o vídeo não pula a cada frase)."""
        if available:
            metrics = self.caption_label.fontMetrics()
            self.caption_label.setFixedHeight(metrics.lineSpacing() * 2 + 8)
        self.caption_label.setVisible(available)

    def show_caption(self, text: str) -> None:
        self._caption = text
        self._refresh()

    def set_effects_showing(self, showing: bool) -> None:
        self._effects = showing
        self._refresh()

    def show_effects_status(self, text: str) -> None:
        self.effects_label.setText(text)

    @property
    def framing_shown(self) -> bool:
        return self.framing_button.isChecked()

    def show_framing(self, shown: bool) -> None:
        self.framing_button.setChecked(shown)

    def _on_framing(self, shown: bool) -> None:
        if not shown:
            self.framing.wide_button.setChecked(False)
        self.effects_box.setEnabled(not shown)
        self.effects_label.setVisible(not shown)
        self._announce_effects()
        self._refresh()
        self.framing_toggled.emit(shown)

    def _announce_effects(self) -> None:
        """Enquadrando, os trechos com efeitos não aparecem: nada de prepará-los."""
        self.effects_toggled.emit(self.effects_box.isChecked() and not self.framing_shown)

    def _refresh(self) -> None:
        self.framing.set_exact(self._still)
        if self.framing_shown:
            self.stack.setCurrentWidget(self.framing)
            self.caption_label.setText("" if self._still is not None else self._caption)
            return
        # num vazio da timeline, um texto ou imagem por cima ainda aparece
        effects = self._effects and self._message in (None, NOTHING, AUDIO_ONLY, PHOTO)
        photo = self._message == PHOTO
        if self._picture() is not None and (self._showing_video or photo):
            self.stack.setCurrentWidget(self.still_label)
            self._fit_still()
        elif not (self._showing_video or effects):
            self.stack.setCurrentWidget(self.message_label)
        else:
            self.stack.setCurrentWidget(self._video)
        # no quadro exato e nos trechos com efeitos, a legenda já está na imagem
        self.caption_label.setText("" if self._still is not None or effects else self._caption)

    def _picture(self) -> QPixmap | None:
        """A imagem parada a mostrar: o quadro exato ou, numa foto sem trecho pronto, ela."""
        if self._still is not None:
            return self._still
        return self._photo if self._message == PHOTO and not self._effects else None

    def _fit_still(self) -> None:
        picture = self._picture()
        if picture is not None:
            self.still_label.setPixmap(
                picture.scaled(
                    self.stack.size(),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit_still()

    def set_playing(self, playing: bool) -> None:
        name = "Pausar" if playing else "Tocar"
        self.play_button.setIcon(play_icon(playing))
        self.play_button.setAccessibleName(name)  # sem texto, o leitor de tela usa isto
        self.play_button.setToolTip(f"{name} (Espaço). {PREVIEW_NOTE}")

    def set_time(self, frame: int, duration: int, frame_rate: FrameRate) -> None:
        self.time_label.setText(format_clock(frames_to_seconds(frame, frame_rate)))
        self.total_label.setText(f"/ {format_clock(frames_to_seconds(duration, frame_rate))}")
