"""Biblioteca no editor: ouvir um efeito, pô-lo na timeline (importa o arquivo como mídia
do projeto e coloca no cursor num passo de desfazer), pôr uma imagem por cima do vídeo
(abre a janela da sobreposição), adicionar e tirar os seus sons, imagens e fontes."""

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject

from app.application.ports import UserPrompts
from app.application.use_cases import ImportBatch, LibraryUseCases, ProjectDocument, Workspace
from app.application.use_cases.music_edits import media_at
from app.domain.library import LibraryError, LibraryItem, LibraryKind, Origin
from app.ui.library.panel import LibraryPanel

PLACED = (
    "“{name}” no cursor. No preview, ele toca só onde não houver música junto (o preview "
    "toca no máximo dois sons); na exportação, sempre."
)
NO_PROJECT = "Abra ou crie um projeto para usar a biblioteca nele."
PROMPT = {
    LibraryKind.SOUND: ("Adicionar sons à biblioteca", "media", "som(ns)"),
    LibraryKind.IMAGE: ("Adicionar imagens à biblioteca", "image", "imagem(ns)"),
    LibraryKind.FONT: ("Adicionar fontes à biblioteca", "font", "fonte(s)"),
}


def describe(item: LibraryItem, missing: bool) -> str:
    origin = "AceClip" if item.origin is Origin.ACECLIP else "seu"
    text = f"{item.name}  ·  {origin}"
    return f"{text}  ·  arquivo não encontrado" if missing else text


class Audition:
    """Toca um arquivo sozinho (o "Ouvir" da biblioteca), fora do preview do projeto."""

    def __init__(self, on_stopped: Callable[[], None], parent: QObject) -> None:
        from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

        self._player = QMediaPlayer(parent)
        self._output = QAudioOutput(parent)
        self._player.setAudioOutput(self._output)
        self._player.playbackStateChanged.connect(
            lambda state: on_stopped() if state == QMediaPlayer.PlaybackState.StoppedState else None
        )

    def play(self, path: Path) -> None:
        from PySide6.QtCore import QUrl

        self._player.setSource(QUrl.fromLocalFile(str(path)))
        self._player.play()

    def stop(self) -> None:
        self._player.stop()


class LibraryController(QObject):
    def __init__(
        self,
        library: LibraryUseCases,
        panel: LibraryPanel,
        prompts: UserPrompts,
        workspace: Workspace,
        *,
        import_paths: Callable[[list[Path], Callable[[ImportBatch], None]], bool],
        place: Callable[[str], None],  # media_id: põe no cursor (um passo de desfazer)
        place_image: Callable[[Path], bool] = lambda _path: False,
        audition: Callable[[Callable[[], None], QObject], object] = Audition,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._library = library
        self._panel = panel
        self._prompts = prompts
        self._workspace = workspace
        self._import_paths = import_paths
        self._place = place
        self._place_image = place_image
        self._kind = LibraryKind.SOUND
        self._make_audition = audition
        self._audition = None
        self._items: dict[str, LibraryItem] = {}
        panel.listen_requested.connect(self.listen)
        panel.stop_requested.connect(self.stop)
        panel.place_requested.connect(self.place)
        panel.add_requested.connect(self.add)
        panel.remove_requested.connect(self.remove)
        panel.kind_changed.connect(self.show_kind)
        workspace.subscribe(self._on_document)
        self.refresh()
        self._on_document(workspace.document)

    def set_place_image(self, place_image) -> None:
        self._place_image = place_image

    def show_kind(self, kind: str) -> None:
        self._kind = LibraryKind(kind)
        self.refresh()

    def fonts(self) -> list[tuple[str, Path]]:
        """Fontes do usuário que ainda estão no lugar (família, arquivo)."""
        return [
            (i.name, i.path)
            for i in self._library.items(LibraryKind.FONT)
            if not self._library.missing(i)
        ]

    def refresh(self) -> None:
        self._panel.set_available(self._library.unavailable_reason)
        items = self._library.items(self._kind)
        self._items = {item.item_id: item for item in items}
        self._panel.show_items(
            [(i.item_id, describe(i, self._library.missing(i)), i.removable) for i in items]
        )

    def listen(self, item_id: str) -> None:
        path = self._file(item_id)
        if path is None:
            self._panel.set_listening(False)
            return
        if self._audition is None:
            self._audition = self._make_audition(lambda: self._panel.set_listening(False), self)
        self._audition.play(path)
        self._panel.set_listening(True)

    def stop(self) -> None:
        if self._audition is not None:
            self._audition.stop()
        self._panel.set_listening(False)

    def place(self, item_id: str) -> bool:
        """Devolve se o efeito foi posto (ou se a importação dele começou)."""
        document = self._workspace.document
        if document is None:
            self._panel.set_status(NO_PROJECT)
            return False
        path = self._file(item_id)
        if path is None:
            return False
        name = self._items[item_id].name
        if self._items[item_id].kind is LibraryKind.IMAGE:
            return self._place_image(path)
        if self._items[item_id].kind is not LibraryKind.SOUND:
            return False
        source = media_at(document.project, path)
        if source is not None:
            return self._put(document, source.media_id, name)

        def imported(_batch: ImportBatch) -> None:
            found = media_at(document.project, path)
            if found is not None and self._workspace.document is document:
                self._put(document, found.media_id, name)

        if not self._import_paths([path], imported):
            self._panel.set_status("A importação não está disponível agora.")
            return False
        self._panel.set_status(f"Importando “{name}”…")
        return True

    def add(self) -> None:
        title, filter_kind, noun = PROMPT[self._kind]
        paths = self._prompts.choose_media_files(None, title, filter_kind)
        if not paths:
            return
        try:
            added, refused = self._library.add(paths, self._kind)
        except LibraryError as error:
            self._panel.set_status(str(error))
            return
        self.refresh()
        message = f"{len(added)} {noun} adicionada(s) à biblioteca."
        if self._kind is LibraryKind.SOUND:
            message = f"{len(added)} som(ns) adicionado(s) à biblioteca."
        if refused:
            message += " Recusados: " + "; ".join(refused)
        self._panel.set_status(message)

    def remove(self, item_id: str) -> None:
        item = self._items.get(item_id)
        if item is None or not item.removable:
            return
        try:
            self._library.remove(item_id)
        except LibraryError as error:
            self._panel.set_status(str(error))
            return
        self.refresh()
        self._panel.set_status(f"“{item.name}” saiu da biblioteca (o arquivo continua onde está).")

    def _put(self, document: ProjectDocument, media_id: str, name: str) -> bool:
        if self._workspace.document is not document:
            return False
        self._place(media_id)
        self._panel.set_status(PLACED.format(name=name))
        return True

    def _file(self, item_id: str) -> Path | None:
        item = self._items.get(item_id)
        if item is None:
            return None
        try:
            return self._library.file_for(item)
        except LibraryError as error:
            self._panel.set_status(str(error))
            self.refresh()
            return None

    def _on_document(self, document: ProjectDocument | None) -> None:
        self._panel.set_can_place(document is not None, "" if document else NO_PROJECT)
