"""Arquivo › Limpar cache…: mede em background, pergunta o que apagar e apaga em
background. Quem decide o que é rápido ou demorado de refazer é o ``CacheStore``."""

from collections.abc import Callable
from enum import Enum

from PySide6.QtWidgets import QMessageBox, QStatusBar, QWidget

from app.application.ports import CacheStore, CacheUsage, UserPrompts
from app.ui.tasks import TaskRunner


class ClearChoice(Enum):
    QUICK = "rápido"
    EVERYTHING = "tudo"


def describe_bytes(size: int) -> str:
    if size < 1_000_000:
        return f"{size / 1000:,.0f} KB".replace(",", ".")
    return f"{size / 1_000_000:,.1f} MB".replace(",", "X").replace(".", ",").replace("X", ".")


def ask_clear_with_dialog(usage: CacheUsage, parent: QWidget) -> ClearChoice | None:
    box = QMessageBox(parent)
    box.setWindowTitle("Limpar cache")
    box.setIcon(QMessageBox.Icon.Question)
    box.setText(
        f"Miniaturas, ondas do som e quadros do preview: {describe_bytes(usage.quick)} "
        "(refeitos em segundos quando precisar).\n\n"
        f"Transcrições e leituras da imagem e das músicas: {describe_bytes(usage.slow)} "
        "(refazer leva minutos na placa de vídeo e mais de uma hora sem ela; as transcrições "
        "guardam o texto das falas das gravações).\n\n"
        "Suas gravações, projetos e vídeos exportados não são tocados."
    )
    quick = box.addButton("Só o que refaz rápido", QMessageBox.ButtonRole.AcceptRole)
    everything = box.addButton("Tudo", QMessageBox.ButtonRole.DestructiveRole)
    box.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(quick)
    box.exec()
    clicked = box.clickedButton()
    if clicked is quick:
        return ClearChoice.QUICK
    if clicked is everything:
        return ClearChoice.EVERYTHING
    return None


AskClear = Callable[[CacheUsage, QWidget], ClearChoice | None]


class CacheController:
    def __init__(
        self,
        cache: CacheStore | None,
        runner: TaskRunner,
        prompts: UserPrompts,
        status_bar: QStatusBar,
        parent: QWidget,
        ask: AskClear = ask_clear_with_dialog,
    ) -> None:
        self._cache = cache
        self._runner = runner
        self._prompts = prompts
        self._status = status_bar
        self._parent = parent
        self._ask = ask

    @property
    def available(self) -> bool:
        return self._cache is not None

    def clear(self) -> None:
        if self._cache is None:
            return
        cache = self._cache

        def failed(message: str) -> None:
            self._prompts.show_error("Limpar cache", message)

        def ask(usage: CacheUsage) -> None:
            choice = self._ask(usage, self._parent)
            if choice is None:
                return
            everything = choice is ClearChoice.EVERYTHING
            self._status.showMessage("Limpando o cache…")
            self._runner.run("Limpar cache", lambda: cache.clear(everything), done, failed)

        def done(freed: int) -> None:
            self._status.showMessage(f"Cache limpo: {describe_bytes(freed)} liberados.")

        self._runner.run("Medir cache", cache.usage, ask, failed)
