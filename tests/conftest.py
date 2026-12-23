"""Configuração global dos testes do AceClip."""

import logging
import os
import sys
import threading

import pytest

# Precisa ser definido antes de qualquer import do Qt: permite rodar testes de UI
# sem abrir janelas (CI, terminal sem desktop). Pode ser sobrescrito pelo ambiente.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def isolated_logging():
    """Restaura logger raiz, hooks de exceção e handler do Qt após testes que os alteram."""
    from app.infrastructure.logging.config import remove_aceclip_handlers
    from app.infrastructure.logging.qt_messages import uninstall_qt_message_handler

    root = logging.getLogger()
    previous_level = root.level
    previous_excepthook = sys.excepthook
    previous_threading_excepthook = threading.excepthook
    yield root
    remove_aceclip_handlers(root)
    root.setLevel(previous_level)
    logging.captureWarnings(False)
    sys.excepthook = previous_excepthook
    threading.excepthook = previous_threading_excepthook
    uninstall_qt_message_handler()


class FakeProber:
    """Lê "mídias" sem ffprobe: nomes com ``ruim`` falham; ``.mp3`` é só áudio; ``gate``
    segura a leitura."""

    def __init__(self):
        self.gate = None

    def probe(self, path, check_cancelled=None):
        from app.domain.media import (
            PHOTO_DURATION,
            AudioStreamInfo,
            MediaFingerprint,
            MediaInfo,
            MediaProbeError,
            MediaSource,
            VideoStreamInfo,
            new_media_id,
        )

        if self.gate is not None:
            for _ in range(500):  # como o probe real: consulta o cancelamento enquanto lê
                if self.gate.wait(0.01):
                    break
                if check_cancelled is not None:
                    check_cancelled()
        if "ruim" in path.name:
            raise MediaProbeError("Arquivo corrompido.", path)
        if path.suffix in (".jpg", ".png"):
            photo = VideoStreamInfo(0, "mjpeg", 4000, 3000, still=True)
            return MediaSource(
                new_media_id(), path, MediaFingerprint(1, 1), MediaInfo(PHOTO_DURATION, photo)
            )
        info = MediaInfo(
            75,
            None if path.suffix == ".mp3" else VideoStreamInfo(0, "h264", 1920, 1080),
            (AudioStreamInfo(1, "aac", 48000, 2),),
        )  # ".mp3": só áudio
        return MediaSource(new_media_id(), path, MediaFingerprint(1, 1), info)


@pytest.fixture
def prober():
    return FakeProber()


class SilentPlayer:
    """Player de preview que não toca nada (testes da janela)."""

    def __init__(self):
        self.calls = []

    def set_error_handler(self, handler):
        self.error = handler

    def video_widget(self):
        from PySide6.QtWidgets import QWidget

        return QWidget()

    def __getattr__(self, name):
        def record(*args):
            self.calls.append((name, *args))
            return 0

        return record


@pytest.fixture
def preview_player():
    return SilentPlayer()


class FakePrompts:
    def __init__(self):
        self.unsaved_answers = []
        self.open_paths = []
        self.media_paths = []
        self.media_titles = []
        self.export_paths = []
        self.text_answers = []
        self.suggested_export_paths = []
        self.save_paths = []
        self.confirm_answers = []
        self.preset_paths = []
        self.folders = []
        self.errors = []
        self.asked_unsaved = []
        self.suggested_save_paths = []
        self.confirmations = []
        self.default_unsaved_answer = None  # usado quando unsaved_answers acaba

    def ask_unsaved_changes(self, project_name):
        self.asked_unsaved.append(project_name)
        if not self.unsaved_answers and self.default_unsaved_answer is not None:
            return self.default_unsaved_answer
        return self.unsaved_answers.pop(0)

    def choose_project_to_open(self, start_dir):
        return self.open_paths.pop(0)

    def choose_media_files(self, start_dir, title="Importar mídia", kind="media"):
        self.media_titles.append(title)
        return self.media_paths.pop(0)

    def ask_text(self, title, label, current):
        return self.text_answers.pop(0)

    def choose_export_path(self, suggested):
        self.suggested_export_paths.append(suggested)
        return self.export_paths.pop(0)

    def choose_save_path(self, suggested):
        self.suggested_save_paths.append(suggested)
        return self.save_paths.pop(0)

    def choose_folder(self, start_dir, title):
        return self.folders.pop(0)

    def choose_preset_path(self, suggested):
        self.suggested_save_paths.append(suggested)
        return self.preset_paths.pop(0)

    def confirm(self, title, message):
        self.confirmations.append(title)
        return self.confirm_answers.pop(0)

    def show_error(self, title, message):
        self.errors.append((title, message))


@pytest.fixture
def prompts():
    """``UserPrompts`` com respostas programadas (listas consumidas em ordem)."""
    return FakePrompts()


def finish_io(window, timeout=10.0):
    """Espera o abrir/salvar em background da janela terminar (Etapa 7.5)."""
    import time

    from PySide6.QtCore import QCoreApplication

    deadline = time.monotonic() + timeout
    while window.io.busy:
        assert time.monotonic() < deadline, "abrir/salvar não terminou"
        QCoreApplication.processEvents()
        time.sleep(0.005)
