"""Liga a aba Sobreposições ao projeto: cada imagem, vídeo ou texto entra, muda ou sai num passo
de desfazer, sempre por um clique do usuário e com "Aplicar" na janela."""

from collections.abc import Callable
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QWidget

from app.application.ports import UserPrompts
from app.application.use_cases import ImportBatch, ProjectDocument, Workspace
from app.application.use_cases.library import media_at
from app.application.use_cases.render_plan import video_frames
from app.domain.media import MediaSource
from app.domain.overlays import (
    IMAGE_EXTENSIONS,
    Overlay,
    OverlayKind,
    OverlayPosition,
    default_window,
    new_overlay_id,
    with_added,
    with_replaced,
    without,
)
from app.ui.overlays.dialog import FontChoice, ask_overlay_with_dialog
from app.ui.overlays.panel import OverlaysPanel
from app.ui.overlays.video_dialog import ask_video_with_dialog

AskOverlay = Callable[[Overlay, Fraction, list[FontChoice], QWidget], Overlay | None]
AskVideo = Callable[[Overlay, Fraction, MediaSource, int, QWidget], Overlay | None]
ImportPaths = Callable[[list[Path], Callable[[ImportBatch], None]], bool]
EFFECT_SIZE = 45  # %: 486 px em 1080p, sem ampliar as imagens de 512 px
KINDS = {OverlayKind.IMAGE: "Imagem", OverlayKind.TEXT: "Texto", OverlayKind.VIDEO: "Vídeo"}
NO_PROJECT = "Abra ou crie um projeto para pôr imagens, vídeos e textos por cima do vídeo."


def describe(overlay: Overlay, rate: Fraction, media: MediaSource | None = None) -> str:
    kind = KINDS[overlay.kind]
    start, end = float(overlay.start / rate), float(overlay.end / rate)
    name = media.display_name if media is not None else overlay.name
    text = f"{kind} · {name}  ·  {start:.1f}s – {end:.1f}s"
    path = media.path if media is not None else overlay.image
    if path is not None and not path.is_file():
        text += "  ·  arquivo não encontrado"
    return text


class OverlaysController(QObject):
    def __init__(
        self,
        panel: OverlaysPanel,
        workspace: Workspace,
        prompts: UserPrompts,
        *,
        playhead: Callable[[], int],
        fonts: Callable[[], list[FontChoice]],
        ask_overlay: AskOverlay = ask_overlay_with_dialog,
        ask_video: AskVideo = ask_video_with_dialog,
        import_paths: ImportPaths = lambda _paths, _done: False,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.panel = panel
        self._workspace = workspace
        self._prompts = prompts
        self._playhead = playhead
        self._fonts = fonts
        self._ask = ask_overlay
        self._ask_video = ask_video
        self._import_paths = import_paths
        panel.image_requested.connect(self.add_image)
        panel.video_requested.connect(self.add_video)
        panel.text_requested.connect(self.add_text)
        panel.edit_requested.connect(self.edit)
        panel.remove_requested.connect(self.remove)
        workspace.subscribe(self._on_document)
        self._on_document(workspace.document)

    def add_image(self) -> bool:
        paths = self._prompts.choose_media_files(None, "Imagem por cima do vídeo", "image")
        return bool(paths) and self.add_image_path(paths[0])

    def add_image_path(self, path: Path, effect: bool = False) -> bool:
        """Também usada pela Biblioteca ("Pôr por cima do vídeo"). ``effect``: um brilho ou
        fumaça do AceClip começa no centro, maior e por 1 s; um logo, no canto até o fim."""
        if self._workspace.document is None:
            self.panel.set_status(NO_PROJECT)
            return False
        if path.suffix.lower() not in IMAGE_EXTENSIONS:
            self.panel.set_status(f"{path.name}: use PNG, JPG ou WebP.")
            return False
        start, end = self._window()
        overlay = Overlay(new_overlay_id(), OverlayKind.IMAGE, start, end, image=path)
        if effect:
            overlay = replace(
                overlay,
                end=min(end, start + max(1, round(self._rate()))),
                position=OverlayPosition.CENTER,
                size=EFFECT_SIZE,
            )
        return self._add(overlay, "pôr imagem por cima")

    def add_video(self) -> bool:
        paths = self._prompts.choose_media_files(None, "Vídeo por cima do vídeo", "video")
        return bool(paths) and self.add_video_path(paths[0])

    def add_video_path(self, path: Path, effect: bool = False) -> bool:
        """Também usada pela Biblioteca. ``effect``: uma animação do AceClip, no centro, em vez
        de cobrir a tela. O arquivo entra nas mídias do projeto (se ainda não estiver) e abre a
        janela.
        Devolve se foi posto, ou se a importação dele começou."""
        document = self._workspace.document
        if document is None:
            self.panel.set_status(NO_PROJECT)
            return False
        source = media_at(document.project, path)
        if source is not None:
            return self._place_video(source, effect)

        def imported(_batch: ImportBatch) -> None:
            found = media_at(document.project, path)
            if found is not None and self._workspace.document is document:
                self._place_video(found, effect)

        if not self._import_paths([path], imported):
            self.panel.set_status("A importação não está disponível agora.")
            return False
        self.panel.set_status(f"Importando “{path.name}”…")
        return True

    def _place_video(self, source: MediaSource, effect: bool) -> bool:
        if source.info.video is None:
            self.panel.set_status(f"{source.display_name}: este arquivo não tem imagem.")
            return False
        if source.info.is_photo:
            self.panel.set_status(f"{source.display_name} é uma foto: use o botão Imagem….")
            return False
        project = self._workspace.document.project
        start, _end = self._window()
        overlay = Overlay(
            new_overlay_id(), OverlayKind.VIDEO, start,
            start + video_frames(source, Fraction(0), project.frame_rate),
            position=OverlayPosition.CENTER, size=EFFECT_SIZE, media_id=source.media_id,
            fill=not effect,
        )  # fmt: skip
        return self._add(overlay, "pôr vídeo por cima")

    def _asked(self, overlay: Overlay) -> Overlay | None:
        if overlay.kind is not OverlayKind.VIDEO:
            return self._ask(overlay, self._rate(), self._fonts(), self.panel)
        project = self._workspace.document.project
        source = project.media_by_id[overlay.media_id]
        return self._ask_video(overlay, self._rate(), source, project.timeline.duration, self.panel)

    def add_text(self) -> bool:
        if self._workspace.document is None:
            self.panel.set_status(NO_PROJECT)
            return False
        start, end = self._window()
        overlay = Overlay(new_overlay_id(), OverlayKind.TEXT, start, end,
                          OverlayPosition.TOP, 7, text="Seu texto")  # fmt: skip
        return self._add(overlay, "pôr texto por cima")

    def edit(self, overlay_id: str) -> bool:
        document = self._workspace.document
        found = self._find(overlay_id)
        if document is None or found is None:
            return False
        chosen = self._asked(found)
        if chosen is None or chosen == found:
            return False
        overlays = with_replaced(document.project.overlays, chosen)
        return self._workspace.set_overlays("editar sobreposição", overlays)

    def remove(self, overlay_id: str) -> bool:
        document = self._workspace.document
        if document is None or self._find(overlay_id) is None:
            return False
        overlays = without(document.project.overlays, overlay_id)
        return self._workspace.set_overlays("tirar sobreposição", overlays)

    def _add(self, overlay: Overlay, label: str) -> bool:
        chosen = self._asked(overlay)
        document = self._workspace.document
        if chosen is None or document is None:
            return False
        if not self._workspace.set_overlays(label, with_added(document.project.overlays, chosen)):
            return False
        media = document.project.media_by_id.get(chosen.media_id)
        name = media.display_name if media is not None else chosen.name
        self.panel.set_status(f"“{name}” por cima do vídeo.")
        return True

    def _window(self) -> tuple[int, int]:
        project = self._workspace.document.project
        fps = round(project.frame_rate.as_fraction())
        return default_window(self._playhead(), project.timeline.duration, fps)

    def _rate(self) -> Fraction:
        return self._workspace.document.project.frame_rate.as_fraction()

    def _find(self, overlay_id: str) -> Overlay | None:
        document = self._workspace.document
        if document is None:
            return None
        return next((o for o in document.project.overlays if o.overlay_id == overlay_id), None)

    def _on_document(self, document: ProjectDocument | None) -> None:
        self.panel.set_enabled(document is not None)
        if document is None:
            self.panel.show_items([])
            return
        project = document.project
        rate, media = project.frame_rate.as_fraction(), project.media_by_id
        self.panel.show_items(
            [
                (o.overlay_id, describe(o, rate, media.get(o.media_id)))
                for o in reversed(project.overlays)
            ]
        )
