"""Pergunta de recuperação ao abrir e saída limpa (Etapa 7.4)."""

import pytest
from tests.ui.test_main_window import services, wait_recent_loaded

from app.application.ports import CloseDecision
from app.application.use_cases import ProjectUseCases, Workspace
from app.application.use_cases.recovery import AutoRecovery
from app.domain.project import FrameRate, Resolution
from app.infrastructure.project_files import JsonProjectRepository
from app.infrastructure.project_files.recovery import FileRecoveryStore
from app.ui.main_window import MainWindow
from app.ui.recovery_controller import RecoveryChoice, describe_entry

__all__ = ["services"]


def dead(_pid, _since):
    return False


def leave_copy(folder, prompts, name="Caiu"):
    """Uma sessão que gravou a cópia e "caiu" (o processo some sem apagar)."""
    workspace = Workspace(ProjectUseCases(JsonProjectRepository()), prompts)
    auto = AutoRecovery(workspace, FileRecoveryStore(folder), prompts)
    workspace.new_project(name, FrameRate.FPS_30, Resolution.FULL_HD)
    workspace.add_marker(7, "marcado antes de cair")
    auto.write(auto.snapshot())


def make_window(qtbot, services, prompts, folder, answers, asked):
    def ask(entry, parent):
        asked.append(entry)
        return answers.pop(0)

    main = MainWindow(
        services.projects, services.recent, services.settings, services.tasks,
        services.media_import, prompts=prompts,
        recovery=FileRecoveryStore(folder, alive=dead), ask_recovery=ask,
    )  # fmt: skip

    def before_close(_window):
        prompts.default_unsaved_answer = CloseDecision.DISCARD

    qtbot.addWidget(main, before_close_func=before_close)
    wait_recent_loaded(qtbot, main)
    return main


@pytest.mark.parametrize("choice", list(RecoveryChoice))
def test_offer_follows_the_choice(qtbot, services, prompts, tmp_path, choice):
    folder = tmp_path / "recuperacao"
    leave_copy(folder, prompts)
    asked = []
    window = make_window(qtbot, services, prompts, folder, [choice], asked)
    window.recovery.offer()
    qtbot.waitUntil(lambda: bool(asked), timeout=5000)
    assert asked[0].name == "Caiu"
    document = window.workspace.document
    if choice is RecoveryChoice.RECOVER:
        assert document.has_unsaved_changes and document.path is None
        assert [m.label for m in document.project.markers] == ["marcado antes de cair"]
        assert len(list(folder.glob("*.aceclip"))) == 1  # só a cópia desta sessão
    else:
        assert document is None
        expected = 0 if choice is RecoveryChoice.DISCARD else 1
        assert len(list(folder.glob("*.aceclip"))) == expected


def test_nothing_to_offer_asks_nothing(qtbot, services, prompts, tmp_path):
    asked = []
    window = make_window(qtbot, services, prompts, tmp_path / "vazia", [], asked)
    window.recovery.offer()
    wait_recent_loaded(qtbot, window)
    assert asked == []


def test_tick_writes_a_copy_and_a_clean_close_removes_it(qtbot, services, prompts, tmp_path):
    folder = tmp_path / "recuperacao"
    window = make_window(qtbot, services, prompts, folder, [], [])
    window.workspace.new_project("Aberto", FrameRate.FPS_30, Resolution.FULL_HD)
    assert window.recovery.timer.isActive()
    window.recovery.tick()
    qtbot.waitUntil(lambda: len(list(folder.glob("*.aceclip"))) == 1, timeout=5000)
    prompts.unsaved_answers.append(CloseDecision.DISCARD)
    window.close()
    assert list(folder.iterdir()) == []


def test_the_question_says_what_happens(tmp_path):
    from app.domain.recovery import RecoveryEntry

    text = describe_entry(RecoveryEntry("k", "Live", tmp_path / "live.aceclip", None, 0.0))
    assert "Live" in text and "live.aceclip" in text and "só muda quando você salvar" in text
