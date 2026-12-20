"""Janela "Modelos de IA": consentimento antes de baixar, progresso e remoção."""

import threading
from pathlib import Path

from app.application.task_manager import TaskManager
from app.application.use_cases import ModelManager
from app.domain.models import WHISPER_TURBO
from app.ui.models import ModelsController, ModelsDialog
from app.ui.models.controller import consent_message
from app.ui.tasks import TaskRunner

WAIT_MS = 5000


class SlowStore:
    """Baixa em passos, esperando o teste liberar (para ver progresso e cancelar)."""

    def __init__(self, root: Path):
        self.root = root
        self.installed = None
        self.release = threading.Event()
        self.downloads = 0

    def location(self, spec):
        return self.root / spec.model_id / spec.file_name

    def installed_path(self, spec):
        return self.installed

    def download(self, spec, on_progress, check):
        self.downloads += 1
        on_progress(0.25)
        while not self.release.wait(0.01):
            check()
        self.installed = self.location(spec)
        return self.installed

    def install_file(self, spec, source, on_progress, check):
        self.installed = self.location(spec)
        return self.installed

    def remove(self, spec):
        self.installed = None

    def clean_partials(self, spec):
        pass


def make(qtbot, prompts, tmp_path, **kwargs):
    store = SlowStore(tmp_path)
    tasks = TaskManager(max_workers=1)
    dialog = ModelsDialog((WHISPER_TURBO,))
    qtbot.addWidget(dialog)
    changes = []
    controller = ModelsController(
        dialog, ModelManager(store), TaskRunner(tasks, dialog), prompts,
        on_changed=lambda: changes.append(1), **kwargs,
    )  # fmt: skip
    return controller, dialog.cards["whisper"], store, tasks, changes


def test_consent_names_file_host_size_license_and_destination(tmp_path):
    text = consent_message(WHISPER_TURBO, tmp_path / "models" / "whisper")
    for expected in ("ggml-large-v3-turbo-q5_0.bin", "huggingface.co", "574 MB", "MIT",
                     str(tmp_path / "models" / "whisper"), "SHA-256"):  # fmt: skip
        assert expected in text


def test_declining_downloads_nothing(qtbot, prompts, tmp_path):
    controller, card, store, tasks, _ = make(qtbot, prompts, tmp_path)
    prompts.confirm_answers.append(False)
    card.download_button.click()
    assert store.downloads == 0 and not controller.busy
    assert prompts.confirmations == ["Baixar modelo"]
    tasks.shutdown(wait=True, timeout=5)


def test_download_shows_progress_then_installed(qtbot, prompts, tmp_path):
    controller, card, store, tasks, changes = make(qtbot, prompts, tmp_path)
    assert card.status_label.text() == "Não instalado" and card.remove_button.isHidden()
    prompts.confirm_answers.append(True)
    card.download_button.click()

    qtbot.waitUntil(lambda: card.progress.value() == 25, timeout=WAIT_MS)
    assert "Baixando" in card.status_label.text() and not card.cancel_button.isHidden()
    assert card.download_button.isHidden()
    store.release.set()
    qtbot.waitUntil(lambda: not controller.busy, timeout=WAIT_MS)

    assert card.status_label.text().startswith("✔ Instalado — Instalado pelo AceClip")
    assert not card.remove_button.isHidden() and changes
    tasks.shutdown(wait=True, timeout=5)


def test_cancel_stops_the_download(qtbot, prompts, tmp_path):
    controller, card, store, tasks, _ = make(qtbot, prompts, tmp_path)
    prompts.confirm_answers.append(True)
    card.download_button.click()
    qtbot.waitUntil(lambda: card.progress.value() == 25, timeout=WAIT_MS)
    card.cancel_button.click()
    qtbot.waitUntil(lambda: not controller.busy, timeout=WAIT_MS)
    assert store.installed is None and card.status_label.text() == "Não instalado"
    tasks.shutdown(wait=True, timeout=5)


def test_remove_asks_and_is_refused_while_an_analysis_runs(qtbot, prompts, tmp_path):
    analysing = [True]
    controller, card, store, tasks, _ = make(qtbot, prompts, tmp_path, in_use=lambda: analysing[0])
    store.installed = store.location(WHISPER_TURBO)
    controller.refresh()
    card.remove_button.click()
    assert prompts.errors[-1][0] == "Remover modelo" and store.installed is not None
    analysing[0] = False
    prompts.confirm_answers.append(True)
    card.remove_button.click()
    assert store.installed is None and card.status_label.text() == "Não instalado"
    tasks.shutdown(wait=True, timeout=5)


def test_install_from_a_file(qtbot, prompts, tmp_path):
    chosen = []
    controller, card, store, tasks, _ = make(
        qtbot, prompts, tmp_path,
        choose_file=lambda parent, spec: chosen.append(spec) or tmp_path / "meu.bin",
    )  # fmt: skip
    card.install_button.click()
    qtbot.waitUntil(lambda: not controller.busy, timeout=WAIT_MS)
    assert chosen == [WHISPER_TURBO] and store.installed is not None
    assert prompts.confirmations == []  # usar um arquivo próprio não baixa nada
    tasks.shutdown(wait=True, timeout=5)
