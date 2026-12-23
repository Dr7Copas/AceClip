"""Liga a tela de enquadramento ao cursor, ao player e ao projeto.

Com clipes na timeline, ela edita o clipe no cursor (ou todos da mesma gravação). Sem nenhum,
como no Gameplay Clips antes de escolher os destaques, mostra um quadro da gravação e guarda a
escolha para os próximos clipes dela.
"""

import logging
from collections.abc import Callable
from fractions import Fraction

from PySide6.QtCore import QObject
from PySide6.QtGui import QImage

from app.application.commands.timeline import SetLayout
from app.application.ports import ThumbnailProvider
from app.application.task_manager import TaskHandle
from app.application.use_cases import Workspace
from app.application.use_cases.preview import clip_at
from app.domain.highlights import Highlight
from app.domain.media import MediaSource
from app.domain.project import AceClipProject
from app.domain.timeline import Clip, Layout, TrackKind
from app.domain.timeline.layout import centered_full
from app.ui.framing.feed import PictureFeed
from app.ui.framing.stage import FramingStage
from app.ui.preview.panel import PreviewPanel
from app.ui.preview.player import PreviewPlayer
from app.ui.tasks import TaskRunner

NO_VIDEO = "Escolha uma gravação na aba Mídia para enquadrar."
NO_CLIP = "Leve o cursor até um clipe de vídeo para enquadrar."
NO_PHOTO = "O enquadramento é para vídeos. Numa foto, use Zoom e Foco no painel do clipe."
PLANNED = "Os próximos clipes desta gravação entram com esse enquadramento."
REPLACED = "O zoom animado deu lugar ao novo enquadramento (Desfazer traz de volta)."

_logger = logging.getLogger(__name__)


class FramingController(QObject):
    def __init__(
        self,
        panel: PreviewPanel,
        player: PreviewPlayer,
        workspace: Workspace,
        thumbnails: ThumbnailProvider | None,
        runner: TaskRunner,
        *,
        selected_media: Callable[[], str | None],
        report: Callable[[str], None],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._panel = panel
        self.stage: FramingStage = panel.framing
        self._player = player
        self._workspace = workspace
        self._thumbnails = thumbnails
        self._runner = runner
        self._selected_media = selected_media
        self._report = report
        self._state: tuple[AceClipProject | None, int] = (None, 0)
        self._message: str | None = None  # aviso do preview no lugar do vídeo
        self._document = None
        self._chosen: dict[str, Layout] = {}  # por gravação, enquanto o projeto está aberto
        self._highlight: Highlight | None = None
        self._clip_id: str | None = None
        self._media_id: str | None = None
        self._still: tuple | None = None  # (gravação, instante) pedidos ou na tela
        self._still_task: TaskHandle | None = None
        self._feeding = False
        self._feed = PictureFeed(self)
        self._feed.picture.connect(self._on_picture)
        panel.framing_toggled.connect(lambda _shown: self.refresh())
        self.stage.layout_chosen.connect(self._apply)

    # --- o que os outros usam ---
    def layout_for(self, media_id: str) -> Layout | None:
        """O último enquadramento escolhido para a gravação neste projeto."""
        return self._chosen.get(media_id)

    def start_gameplay(self) -> None:
        """Gameplay Clips: a webcam fica no mesmo lugar a gravação toda."""
        self.stage.everywhere_box.setChecked(True)
        self.stage.wide_button.setChecked(False)  # a lista de destaques precisa aparecer
        self._panel.show_framing(True)
        self.refresh()

    def document_changed(self) -> None:
        document = self._workspace.document
        if document is self._document:
            return
        self._document = document
        self._chosen.clear()
        self._highlight = None
        self._message = None
        self._drop_picture()
        self.stage.everywhere_box.setChecked(False)
        self.stage.wide_button.setChecked(False)
        size = document.project.resolution if document is not None else None
        self._panel.show_framing(size is not None and size.height > size.width)

    def update(self, project: AceClipProject | None, frame: int, _playing: bool) -> None:
        self._state = (project, frame)
        self.refresh()

    def show_message(self, message: str | None) -> None:
        self._message = message
        self.refresh()

    def show_highlight(self, highlight: Highlight | None) -> None:
        self._highlight = highlight
        self.refresh()

    # --- o que aparece ---
    def refresh(self) -> None:
        if self.stage.dragging:
            return  # o clipe do clique continua sendo o alvo até soltar
        document = self._workspace.document
        if document is None or not self._panel.framing_shown:
            self._feed_from_player(False)
            return
        project = document.project
        if project.timeline.has_clips:
            self._show_clip(project)
        else:
            self._show_recording(project)

    def _show_clip(self, project: AceClipProject) -> None:
        frame = min(self._state[1], project.timeline.duration - 1)
        clip = clip_at(project.timeline, TrackKind.VIDEO, frame, topmost=True)
        if clip is None:
            self._show_nothing(NO_CLIP)
            return
        source = project.media_by_id[clip.media_id]
        if source.info.is_photo:
            self._show_nothing(NO_PHOTO)
            return
        if self._message:
            self._show_nothing(self._message)
            return
        if clip.media_id != self._media_id or self._still is not None:
            self._drop_picture()
        self._clip_id, self._media_id = clip.clip_id, clip.media_id
        locked = project.timeline.find(clip.clip_id)[0].locked
        self._show(project, source, _layout_at(clip, frame, project), not locked, False)
        self._feed_from_player(True)

    def _show_recording(self, project: AceClipProject) -> None:
        self._feed_from_player(False)
        source = project.media_by_id.get(self._selected_media() or "")
        if source is None or source.info.video is None or source.info.is_photo:
            self._show_nothing(NO_VIDEO)
            return
        self._clip_id, self._media_id = None, source.media_id
        size = (project.resolution.width, project.resolution.height)
        layout = self._chosen.get(source.media_id) or centered_full(
            source.info.video.display_size, size
        )
        self._show(project, source, layout, True, True)
        seconds = source.info.duration / 2
        if self._highlight is not None:
            seconds = min(self._highlight.peak, source.info.duration)
        self._load_still(source, seconds)

    def _show(self, project, source: MediaSource, layout: Layout, editable: bool, planned: bool):
        size = (project.resolution.width, project.resolution.height)
        self.stage.show_layout(
            layout, source.info.video.display_size, size, editable=editable, planned=planned
        )

    def _show_nothing(self, message: str) -> None:
        self._clip_id = self._media_id = None
        self._feed_from_player(False)
        self._drop_picture()
        self.stage.show_message(message)

    # --- imagens ---
    def _feed_from_player(self, wanted: bool) -> None:
        if wanted != self._feeding:
            self._feeding = wanted
            self._feed.forget()
            self._player.set_picture_handler(self._feed.push if wanted else None)

    def _on_picture(self, image: QImage) -> None:
        if self._feeding:
            self.stage.set_picture(image)

    def _drop_picture(self) -> None:
        self._feed.forget()
        self._still = None
        if self._still_task is not None:
            self._still_task.cancel()
            self._still_task = None
        self.stage.set_picture(None)

    def _load_still(self, source: MediaSource, seconds: Fraction) -> None:
        wanted = (source.path, seconds)
        if wanted == self._still or self._thumbnails is None:
            return
        same_recording = self._still is not None and self._still[0] == source.path
        if not same_recording:
            self._drop_picture()
        elif self._still_task is not None:
            self._still_task.cancel()
        self._still = wanted
        thumbnails = self._thumbnails

        def work(context) -> QImage | None:
            path = thumbnails.picture(source, seconds, context.raise_if_cancelled)
            return None if path is None else QImage(str(path))

        def done(image: QImage | None) -> None:
            if wanted == self._still:
                self._still_task = None
                if image is not None and not image.isNull():
                    self.stage.set_picture(image)

        def failed(message: str) -> None:
            _logger.warning("Sem quadro para enquadrar: %s", message)

        self._still_task = self._runner.run_with_context("Quadro da gravação", work, done, failed)

    # --- a escolha ---
    def _apply(self, layout: Layout) -> None:
        document = self._workspace.document
        if document is None or self._media_id is None:
            return
        media_id, clip_id = self._media_id, self._clip_id
        if clip_id is None:
            self._chosen[media_id] = layout
            self._report(PLANNED)
            return
        everywhere = self.stage.everywhere_box.isChecked()
        before = {c.clip_id: c for c in document.project.timeline.clips()}
        if self._workspace.run_timeline(SetLayout(clip_id, layout, everywhere)):
            self._chosen[media_id] = layout
            if any(
                _moving(before[c.clip_id]) and not _moving(c)
                for c in document.project.timeline.clips()
                if c.clip_id in before
            ):
                self._report(REPLACED)
        self.refresh()  # recusado, a tela volta ao que o projeto tem


def _moving(clip: Clip) -> bool:
    return any(value.animated for value in (clip.zoom, clip.focus_x, clip.focus_y))


def _layout_at(clip: Clip, frame: int, project: AceClipProject) -> Layout:
    if clip.stack is not None:
        return Layout(clip.stack)
    blur = clip.blur_background
    if not _moving(clip):
        return Layout(None, clip.zoom.base, clip.focus_x.base, clip.focus_y.base, blur)
    now = clip.source_at(Fraction(frame), project.frame_rate)
    values = (round(v.value_at(now)) for v in (clip.zoom, clip.focus_x, clip.focus_y))
    return Layout(None, *values, blur)
