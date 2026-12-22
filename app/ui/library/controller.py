"""Biblioteca no editor: ouvir um efeito, pô-lo na timeline (importa o arquivo como mídia
do projeto e coloca no cursor num passo de desfazer), pôr uma imagem ou vídeo por cima
(abre a janela da sobreposição), adicionar e tirar os seus arquivos."""

import contextlib
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, QSize, Qt
from PySide6.QtGui import QFontDatabase, QImageReader, QPixmap

from app.application.ports import UserPrompts
from app.application.use_cases import ImportBatch, LibraryUseCases, ProjectDocument, Workspace
from app.application.use_cases.library import media_at
from app.domain.library import LibraryError, LibraryItem, LibraryKind, Origin, filter_items
from app.ui.library.panel import IMAGE_SAMPLE_HEIGHT, LibraryPanel

PLACED = (
    "“{name}” no cursor. No preview, ele toca só onde não houver música junto (o preview "
    "toca no máximo dois sons); na exportação, sempre."
)
NO_PROJECT = "Abra ou crie um projeto para usar a biblioteca nele."
PROMPT = {
    LibraryKind.SOUND: ("Adicionar sons à biblioteca", "media", "som(ns)"),
    LibraryKind.IMAGE: ("Adicionar imagens à biblioteca", "image", "imagem(ns)"),
    LibraryKind.VIDEO: ("Adicionar vídeos à biblioteca", "video", "vídeo(s)"),
    LibraryKind.FONT: ("Adicionar fontes à biblioteca", "font", "fonte(s)"),
}


def describe(item: LibraryItem, missing: bool) -> str:
    if item.origin is Origin.PACK:
        return f"{item.name}  ·  {item.category}"
    origin = "AceClip" if item.origin is Origin.ACECLIP else "seu"
    text = f"{item.name}  ·  {origin}"
    return f"{text}  ·  arquivo não encontrado" if missing else text


def credit(item: LibraryItem) -> str:
    if item.origin is Origin.PACK:
        duty = "crédito obrigatório" if item.attribution_required else "crédito opcional"
        return f"{item.author}  ·  {item.license}  ·  {duty}\n{item.source_url}"
    return "Gerado pelo AceClip" if item.origin is Origin.ACECLIP else str(item.path)


def image_sample(path: Path) -> QPixmap | None:
    """Só a imagem escolhida, já reduzida ao ler (``None`` se sumiu ou não abre)."""
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    size = reader.size()
    if not size.isValid():
        return None
    box = QSize(2 * IMAGE_SAMPLE_HEIGHT, IMAGE_SAMPLE_HEIGHT)
    if size.width() > box.width() or size.height() > box.height():
        size.scale(box, Qt.AspectRatioMode.KeepAspectRatio)
        reader.setScaledSize(size.expandedTo(QSize(1, 1)))
    image = reader.read()
    return None if image.isNull() else QPixmap.fromImage(image)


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
        # (arquivo, é um efeito do AceClip): abre a janela da sobreposição
        place_image: Callable[[Path, bool], bool] = lambda _path, _effect: False,
        place_video: Callable[[Path, bool], bool] = lambda _path, _effect: False,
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
        self._place_video = place_video
        self._kind = LibraryKind.SOUND
        self._make_audition = audition
        self._audition = None
        self._items: dict[str, LibraryItem] = {}
        self._favorites: frozenset[str] = frozenset()
        self._shown_fonts: dict[Path, str | None] = {}
        panel.listen_requested.connect(self.listen)
        panel.stop_requested.connect(self.stop)
        panel.place_requested.connect(self.place)
        panel.add_requested.connect(self.add)
        panel.remove_requested.connect(self.remove)
        panel.kind_changed.connect(self.show_kind)
        panel.filter_changed.connect(self.refresh)
        panel.favorite_requested.connect(self.toggle_favorite)
        panel.selection_changed.connect(self._show_details)
        workspace.subscribe(self._on_document)
        self.refresh()
        self._on_document(workspace.document)

    def set_place_over(self, place_image, place_video) -> None:
        self._place_image, self._place_video = place_image, place_video

    def show_kind(self, kind: str) -> None:
        self._kind = LibraryKind(kind)
        self.refresh()

    def fonts(self) -> list[tuple[str, Path]]:
        """Fontes da biblioteca que podem ser usadas agora (família, arquivo)."""
        found = []
        for item in self._library.items(LibraryKind.FONT):
            with contextlib.suppress(LibraryError):  # saiu do lugar: não entra na lista
                found.append((item.name, self._library.file_for(item)))
        return found

    def refresh(self) -> None:
        self._panel.set_available(self._library.unavailable_reason)
        items = self._library.items(self._kind)
        self._panel.set_categories(sorted({i.category for i in items if i.category}))
        self._favorites = self._library.favorites()
        items = filter_items(
            items,
            self._panel.search.text(),
            self._panel.category(),
            self._favorites if self._panel.favorites_check.isChecked() else None,
        )
        self._items = {item.item_id: item for item in items}
        self._panel.show_items(
            [
                (
                    i.item_id,
                    ("★ " if i.item_id in self._favorites else "")
                    + describe(i, self._library.missing(i)),
                    i.removable,
                )
                for i in items
            ]
        )

    def toggle_favorite(self, item_id: str) -> None:
        try:
            self._library.toggle_favorite(item_id)
        except LibraryError as error:
            self._panel.set_status(str(error))
            return
        self.refresh()

    def _show_details(self, item_id: str | None) -> None:
        item = self._items.get(item_id) if item_id else None
        self._panel.show_details(credit(item) if item else "", item_id in self._favorites)
        is_font = item is not None and item.kind is LibraryKind.FONT
        self._panel.show_font_sample(self._font_for_display(item.path) if is_font else None)
        picture = item.path if item and item.kind is LibraryKind.IMAGE else item and item.sample
        if picture:
            image = image_sample(picture)
            if image is not None:
                self._panel.show_image_sample(image)

    def _font_for_display(self, path: Path) -> str | None:
        """Carrega a fonte no Qt uma vez, só para mostrar a amostra."""
        if path not in self._shown_fonts:
            number = QFontDatabase.addApplicationFont(str(path))
            families = QFontDatabase.applicationFontFamilies(number) if number >= 0 else []
            self._shown_fonts[path] = families[0] if families else None
        return self._shown_fonts[path]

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
            return self._place_image(path, self._items[item_id].origin is Origin.PACK)
        if self._items[item_id].kind is LibraryKind.VIDEO:
            return self._place_video(path, self._items[item_id].origin is Origin.PACK)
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
        self._panel.clear_filters()  # senão o que acabou de entrar poderia ficar escondido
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
