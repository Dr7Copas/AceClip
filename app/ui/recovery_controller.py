"""Cópia de recuperação a cada minuto e a pergunta ao abrir depois de uma queda. As regras
ficam em ``AutoRecovery``; aqui só o relógio e a janela."""

import logging
from collections.abc import Callable
from datetime import datetime
from enum import Enum

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QMessageBox, QWidget

from app.application.ports import RecoveryStore, UserPrompts
from app.application.use_cases import Workspace
from app.application.use_cases.recovery import AUTOSAVE_INTERVAL_SECONDS, AutoRecovery
from app.domain.recovery import RecoveryEntry
from app.ui.tasks import TaskRunner

_logger = logging.getLogger(__name__)


class RecoveryChoice(Enum):
    RECOVER = "recuperar"
    DISCARD = "descartar"
    LATER = "agora não"


def describe_entry(entry: RecoveryEntry) -> str:
    when = datetime.fromtimestamp(entry.written_at).strftime("%d/%m às %H:%M")
    where = f"\nArquivo: {entry.original}" if entry.original else "\nO projeto nunca foi salvo."
    if entry.is_older_than_original:
        assert entry.original_saved_at is not None
        saved = datetime.fromtimestamp(entry.original_saved_at).strftime("%d/%m às %H:%M")
        where += (
            f"\n\nAtenção: o arquivo foi salvo depois desta cópia ({saved}). "
            "Recuperar traz uma versão mais antiga."
        )
    return (
        f"O AceClip fechou sem salvar as alterações de “{entry.name}”.\n"
        f"Há uma cópia de {when} (até um minuto antes de fechar).{where}\n\n"
        "Recuperar abre o projeto como não salvo: o seu arquivo só muda quando você salvar."
    )


def ask_recovery_with_dialog(entry: RecoveryEntry, parent: QWidget) -> RecoveryChoice:
    box = QMessageBox(parent)
    box.setWindowTitle("Recuperar projeto")
    box.setIcon(QMessageBox.Icon.Question)
    box.setText(describe_entry(entry))
    recover = box.addButton("Recuperar", QMessageBox.ButtonRole.AcceptRole)
    discard = box.addButton("Descartar a cópia", QMessageBox.ButtonRole.DestructiveRole)
    later = box.addButton("Agora não", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(later if entry.is_older_than_original else recover)
    box.exec()
    if box.clickedButton() is recover:
        return RecoveryChoice.RECOVER
    if box.clickedButton() is discard:
        return RecoveryChoice.DISCARD
    return RecoveryChoice.LATER


AskRecovery = Callable[[RecoveryEntry, QWidget], RecoveryChoice]


class RecoveryController(QObject):
    def __init__(
        self,
        workspace: Workspace,
        store: RecoveryStore | None,
        runner: TaskRunner,
        prompts: UserPrompts,
        parent: QWidget,
        ask: AskRecovery = ask_recovery_with_dialog,
    ) -> None:
        super().__init__(parent)
        self._auto = AutoRecovery(workspace, store, prompts) if store is not None else None
        self._runner = runner
        self._parent = parent
        self._ask = ask
        self.timer = QTimer(self)
        self.timer.setInterval(AUTOSAVE_INTERVAL_SECONDS * 1000)
        self.timer.timeout.connect(self.tick)
        if self._auto is not None:
            self.timer.start()

    def tick(self) -> None:
        if self._auto is None:
            return
        copy = self._auto.snapshot()
        if copy is None:
            return
        auto = self._auto

        def failed(message: str) -> None:
            _logger.warning("Cópia de recuperação não gravada: %s", message)
            auto.write_failed()

        self._runner.run("Cópia de recuperação", lambda: auto.write(copy), lambda _ok: None, failed)

    def offer(self) -> None:
        """Ao abrir: procura em background e pergunta sobre cada cópia, a mais nova primeiro."""
        if self._auto is None:
            return
        auto = self._auto

        def ask(entries: list[RecoveryEntry]) -> None:
            for entry in entries:
                choice = self._ask(entry, self._parent)
                if choice is RecoveryChoice.RECOVER:
                    auto.recover(entry)
                    return  # as outras ficam para a próxima abertura
                if choice is RecoveryChoice.DISCARD:
                    auto.drop(entry)

        def failed(message: str) -> None:
            _logger.warning("Cópias de recuperação não lidas: %s", message)

        self._runner.run("Procurar cópias de recuperação", auto.leftovers, ask, failed)

    def finish(self) -> None:
        self.timer.stop()
        if self._auto is not None:
            self._auto.finish()
