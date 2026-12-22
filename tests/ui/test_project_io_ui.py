"""Abrir e salvar sem travar a janela (Etapa 7.5), com um disco que só responde quando o
teste deixa: a janela continua respondendo, as ações de projeto ficam desligadas, uma edição
feita durante o salvamento continua por salvar e fechar espera o salvamento."""

import threading

import pytest
from PySide6.QtCore import QTimer
from tests.conftest import finish_io
from tests.ui.test_main_window import (
    create_project,
    new_requests,
    services,
    settings_choices,
    window,
)

from app.application.ports import CloseDecision

__all__ = ["new_requests", "services", "settings_choices", "window"]


@pytest.fixture
def slow_disk(services):
    """Leitura e gravação do projeto esperam ``release``."""
    store = services.projects._store
    gate = threading.Event()
    original_open, original_write = store.open, store.write

    def held(function):
        def wrapper(*args):
            assert gate.wait(10)
            return function(*args)

        return wrapper

    store.open, store.write = held(original_open), held(original_write)
    yield gate
    gate.set()


def ticks_while(qtbot, condition_ms=300):
    count = [0]
    timer = QTimer()
    timer.timeout.connect(lambda: count.__setitem__(0, count[0] + 1))
    timer.start(20)
    qtbot.wait(condition_ms)
    timer.stop()
    return count[0]


def test_saving_keeps_the_window_alive_and_blocks_project_actions(
    qtbot, window, new_requests, prompts, tmp_path, slow_disk
):
    create_project(window, new_requests)
    prompts.save_paths.append(tmp_path / "lento")
    window.save_action.trigger()
    assert window.io.busy and window.statusBar().currentMessage() == "Salvando o projeto…"
    assert ticks_while(qtbot) >= 5  # a interface não travou
    for action in (window.save_action, window.open_action, window.new_action,
                   window.close_project_action, window.export_action):  # fmt: skip
        assert not action.isEnabled()
    window.workspace.add_marker(3, "durante o salvamento")
    slow_disk.set()
    finish_io(window)
    assert (tmp_path / "lento.aceclip").is_file()
    assert window.workspace.document.has_unsaved_changes  # a edição depois dos bytes
    assert window.save_action.isEnabled() and window.open_action.isEnabled()


def test_opening_keeps_the_window_alive(qtbot, window, prompts, tmp_path, services, slow_disk):
    from app.domain.project import FrameRate, Resolution

    document = services.projects.create("Disco", FrameRate.FPS_30, Resolution.HD_720)
    target = tmp_path / "disco.aceclip"
    slow_disk.set()
    services.projects.save_as(document, target)
    slow_disk.clear()
    prompts.open_paths.append(target)
    window.open_action.trigger()
    assert window.statusBar().currentMessage() == "Abrindo disco.aceclip…"
    assert ticks_while(qtbot) >= 5 and window.workspace.document is None
    slow_disk.set()
    finish_io(window)
    assert window.workspace.document.path == target
    assert not window.workspace.document.has_unsaved_changes


def test_an_open_overtaken_by_another_project_is_ignored(
    window, prompts, tmp_path, services, slow_disk
):
    from app.domain.project import FrameRate, Resolution

    document = services.projects.create("Velho", FrameRate.FPS_30, Resolution.HD_720)
    slow_disk.set()
    services.projects.save_as(document, tmp_path / "velho.aceclip")
    slow_disk.clear()
    prompts.open_paths.append(tmp_path / "velho.aceclip")
    window.open_action.trigger()
    # enquanto lê, outro projeto entra (ex.: recuperação depois de uma queda)
    recovered = services.projects.create("Recuperado", FrameRate.FPS_30, Resolution.HD_720)
    window.workspace.restore(recovered.project, None, None)
    slow_disk.set()
    finish_io(window)
    assert window.workspace.document.display_name == "Recuperado"


def test_a_save_error_is_shown_and_the_project_stays_unsaved(
    window, new_requests, prompts, tmp_path
):
    create_project(window, new_requests)
    prompts.save_paths.append(tmp_path / "nao-existe" / "p")
    window.save_action.trigger()
    finish_io(window)
    assert prompts.errors[0][0] == "Salvar projeto" and "não existe" in prompts.errors[0][1]
    assert window.workspace.document.has_unsaved_changes
    assert window.statusBar().currentMessage() == "O projeto não foi salvo."


def test_closing_during_a_save_waits_for_it(window, new_requests, prompts, tmp_path, slow_disk):
    create_project(window, new_requests)
    prompts.save_paths.append(tmp_path / "fechar")
    window.save_action.trigger()
    threading.Timer(0.2, slow_disk.set).start()  # o disco responde logo depois
    window.close()
    assert (tmp_path / "fechar.aceclip").is_file()
    assert prompts.asked_unsaved == []  # salvou antes da pergunta: nada a perguntar
    prompts.default_unsaved_answer = CloseDecision.DISCARD


@pytest.mark.parametrize(
    ("answer", "expected"), [(CloseDecision.CANCEL, "Clipe"), (CloseDecision.DISCARD, "Outro")]
)
def test_editing_the_current_project_during_an_open_asks_again(
    window, new_requests, prompts, tmp_path, services, slow_disk, answer, expected
):
    from app.domain.project import FrameRate, Resolution

    other = services.projects.create("Outro", FrameRate.FPS_30, Resolution.HD_720)
    slow_disk.set()
    services.projects.save_as(other, tmp_path / "outro.aceclip")
    create_project(window, new_requests)
    prompts.save_paths.append(tmp_path / "atual")
    window.save_action.trigger()
    finish_io(window)
    slow_disk.clear()
    prompts.open_paths.append(tmp_path / "outro.aceclip")
    window.open_action.trigger()  # nada por salvar: não pergunta agora
    window.workspace.add_marker(1, "durante a leitura")
    prompts.unsaved_answers.append(answer)
    slow_disk.set()
    finish_io(window)
    assert window.workspace.document.display_name == expected
    assert prompts.asked_unsaved == ["Clipe"]
    if answer is CloseDecision.CANCEL:
        assert window.statusBar().currentMessage() == "Abertura cancelada."
        assert window.workspace.document.has_unsaved_changes  # a edição ficou
    prompts.default_unsaved_answer = CloseDecision.DISCARD


def test_an_open_with_no_edit_meanwhile_does_not_ask(window, prompts, tmp_path, services):
    from app.domain.project import FrameRate, Resolution

    other = services.projects.create("Outro", FrameRate.FPS_30, Resolution.HD_720)
    services.projects.save_as(other, tmp_path / "outro.aceclip")
    prompts.open_paths.append(tmp_path / "outro.aceclip")
    window.open_action.trigger()
    finish_io(window)
    assert window.workspace.document.display_name == "Outro" and prompts.asked_unsaved == []


def test_a_new_project_during_a_save_waits_for_it(
    window, new_requests, prompts, tmp_path, slow_disk
):
    import json

    from app.domain.project import FrameRate, Resolution

    create_project(window, new_requests)
    window.workspace.add_marker(9, "salvo")
    prompts.save_paths.append(tmp_path / "corrida")
    window.save_action.trigger()
    threading.Timer(0.2, slow_disk.set).start()
    # fluxos de música e gameplay criam projetos sem passar pelas ações desligadas
    assert window.workspace.new_project("Novo", FrameRate.FPS_30, Resolution.HD_720)
    assert prompts.asked_unsaved == []  # o salvamento terminou antes da pergunta
    saved = json.loads((tmp_path / "corrida.aceclip").read_text(encoding="utf-8"))
    assert [m["label"] for m in saved["markers"]] == ["salvo"]
