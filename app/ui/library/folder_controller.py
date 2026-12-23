"""Liga o botão "Pasta…" da Biblioteca: escolher, ler em background, conferir e guardar."""

from pathlib import Path

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QWidget

from app.application.ports import ThumbnailProvider, UserPrompts
from app.application.task_manager import TaskContext, TaskHandle
from app.application.use_cases import LibraryUseCases, MediaImporter
from app.application.use_cases.library_folder import read_folder
from app.domain.library import FolderContents, FoundAsset, LibraryError, LibraryKind
from app.ui.library.controller import LibraryController, image_sample
from app.ui.library.describe import counted
from app.ui.library.folder_dialog import FolderDialog
from app.ui.library.panel import SAMPLE
from app.ui.library.video_samples import VideoSamples
from app.ui.tasks import TaskRunner

TITLE = "Importar pasta"


class FolderImport(QObject):
    def __init__(
        self,
        library: LibraryUseCases,
        controller: LibraryController,
        runner: TaskRunner,
        samples: VideoSamples,
        prompts: UserPrompts,
        window: QWidget,
    ) -> None:
        super().__init__(window)
        self._library = library
        self._controller = controller
        self._runner = runner
        self._samples = samples
        self._prompts = prompts
        self._window = window
        self._last: Path | None = None
        self._task: TaskHandle | None = None
        self._audition = None
        self.dialog: FolderDialog | None = None

    def open(self) -> bool:
        if self.dialog is not None:
            return False
        root = self._prompts.choose_folder(self._last, TITLE)
        if root is None:
            return False
        self._last = root
        dialog = self.dialog = FolderDialog(str(root), self._window)
        dialog.sample_requested.connect(self._show_sample)
        dialog.listen_requested.connect(self._listen)
        dialog.stop_requested.connect(self._stop)
        dialog.finished.connect(self._closed)
        library = self._library

        def work(context: TaskContext) -> FolderContents:
            return read_folder(
                root,
                library,
                lambda done, total, name: context.report_progress(
                    done / total, f"Lendo {done} de {total}: {name}"
                ),
                context.raise_if_cancelled,
            )

        def ready(contents: FolderContents) -> None:
            if self.dialog is dialog:
                dialog.show_contents(contents)

        def failed(message: str) -> None:
            if self.dialog is dialog:
                dialog.show_failure(message)

        def progress(step) -> None:
            if self.dialog is dialog and step.fraction is not None:
                dialog.show_progress(step.fraction, step.message)

        self._task = self._runner.run_with_context(
            "Ler pasta para a Biblioteca", work, ready, failed, on_progress=progress
        )
        dialog.open()
        return True

    def _closed(self, accepted: int) -> None:
        dialog, self.dialog = self.dialog, None
        if self._task is not None:
            self._task.cancel()  # sem efeito se já terminou
            self._task = None
        self._samples.cancel()
        self._stop()
        if dialog is None:
            return
        chosen, details = dialog.chosen(), dialog.details()
        dialog.deleteLater()
        if not accepted or not chosen:
            return
        try:
            added, refused = self._library.add_found(chosen, details)
        except LibraryError as error:
            self._prompts.show_error(TITLE, str(error))
            return
        kinds = [item.kind for item in added]
        message = f"Na Biblioteca: {counted(kinds)}." if kinds else "Nada foi adicionado."
        if refused:
            message += f" Recusados: {'; '.join(refused[:3])}"
            message += f"; e mais {len(refused) - 3}." if len(refused) > 3 else "."
        self._controller.show_added(kinds, message)

    def _show_sample(self, asset: FoundAsset | None) -> None:
        self._stop()
        self._samples.cancel()
        dialog = self.dialog
        if dialog is None or asset is None:
            return
        if asset.kind is LibraryKind.IMAGE:
            dialog.show_sample(image_sample(asset.path))
        elif asset.kind is LibraryKind.VIDEO:

            def show(picture: Path) -> None:
                if self.dialog is dialog and dialog.current() is asset:
                    dialog.show_sample(image_sample(picture))

            self._samples.request(asset.path, show)
        elif asset.kind is LibraryKind.FONT:
            family = self._controller.font_for_display(asset.path)
            if family:
                dialog.show_font_sample(family, SAMPLE)

    def _listen(self, asset: FoundAsset) -> None:
        if self._audition is None:
            self._audition = self._controller.new_audition(self._listening_ended, self)
        self._audition.play(asset.path)
        self.dialog.set_listening(True)

    def _stop(self) -> None:
        if self._audition is not None:
            self._audition.stop()
        self._listening_ended()

    def _listening_ended(self) -> None:
        if self.dialog is not None:
            self.dialog.set_listening(False)


def connect_folder_import(
    library: LibraryUseCases,
    controller: LibraryController,
    prompts: UserPrompts,
    window: QWidget,
    *,
    importer: MediaImporter | None,
    thumbnails: ThumbnailProvider | None,
    runner: TaskRunner,
    sample_runner: TaskRunner,
) -> FolderImport:
    controller.video_samples = VideoSamples(importer, thumbnails, sample_runner)
    samples = VideoSamples(importer, thumbnails, sample_runner)
    folder = FolderImport(library, controller, runner, samples, prompts, window)
    controller.folder_requested.connect(folder.open)
    return folder
