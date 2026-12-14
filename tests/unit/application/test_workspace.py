from datetime import UTC, datetime, timedelta

import pytest

from app.application.ports import CloseDecision
from app.application.use_cases import ProjectUseCases, Workspace
from app.domain.project import FrameRate, Resolution
from app.infrastructure.project_files import JsonProjectRepository

T0 = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)


class Clock:
    def __init__(self):
        self.now = T0

    def __call__(self):
        self.now += timedelta(seconds=1)
        return self.now


@pytest.fixture
def used():
    return []


@pytest.fixture
def workspace(prompts, used):
    projects = ProjectUseCases(
        JsonProjectRepository(), clock=Clock(), on_project_used=lambda p, n: used.append(p)
    )
    return Workspace(projects, prompts)


@pytest.fixture
def changes(workspace):
    seen = []
    workspace.subscribe(seen.append)
    return seen


def new(workspace, name="Clipe"):
    return workspace.new_project(name, FrameRate.FPS_60, Resolution.VERTICAL_FULL_HD)


def saved_project(workspace, prompts, tmp_path, name="Clipe"):
    assert new(workspace, name)
    prompts.save_paths.append(tmp_path / name)
    assert workspace.save()
    return workspace.document.path


def test_starts_empty(workspace):
    assert workspace.document is None
    assert not workspace.needs_save_prompt
    assert workspace.close_project()


def test_new_project_notifies_and_is_unsaved(workspace, changes):
    assert new(workspace)

    document = workspace.document
    assert document.project.frame_rate == FrameRate.FPS_60
    assert changes == [document]
    # Decisão: projeto novo nunca salvo conta como alteração não salva.
    assert workspace.needs_save_prompt


def test_invalid_new_project_shows_error_and_keeps_state(workspace, prompts):
    assert not new(workspace, "   ")
    assert workspace.document is None
    assert prompts.errors[0][0] == "Novo projeto"


def test_save_without_path_asks_where(workspace, prompts, tmp_path, changes, used):
    new(workspace, 'A/B: "teste"?')
    prompts.save_paths.append(tmp_path / "meu")

    assert workspace.save()

    assert prompts.suggested_save_paths[0].name == "A_B_ _teste__.aceclip"
    assert workspace.document.path == tmp_path / "meu.aceclip"
    assert not workspace.needs_save_prompt
    assert used == [tmp_path / "meu.aceclip"]
    assert len(changes) == 2


def test_save_as_cancelled(workspace, prompts):
    new(workspace)
    prompts.save_paths.append(None)

    assert not workspace.save_as()
    assert workspace.document.path is None


def test_save_failure_shows_error(workspace, prompts, tmp_path):
    new(workspace)
    prompts.save_paths.append(tmp_path / "nao_existe" / "x")

    assert not workspace.save()
    assert prompts.errors[0][0] == "Salvar projeto"
    assert workspace.needs_save_prompt


def test_save_as_suggests_current_folder(workspace, prompts, tmp_path):
    path = saved_project(workspace, prompts, tmp_path)
    prompts.save_paths.append(None)

    workspace.save_as()

    assert prompts.suggested_save_paths[-1] == path


def test_close_clean_project_does_not_ask(workspace, prompts, tmp_path, changes):
    saved_project(workspace, prompts, tmp_path)

    assert workspace.close_project()

    assert workspace.document is None
    assert prompts.asked_unsaved == []
    assert changes[-1] is None


@pytest.mark.parametrize(
    ("answer", "closed"), [(CloseDecision.DISCARD, True), (CloseDecision.CANCEL, False)]
)
def test_close_unsaved_asks(workspace, prompts, answer, closed):
    new(workspace)
    prompts.unsaved_answers.append(answer)

    assert workspace.close_project() is closed
    assert prompts.asked_unsaved == ["Clipe"]
    assert (workspace.document is None) is closed


def test_close_unsaved_choosing_save(workspace, prompts, tmp_path):
    new(workspace)
    prompts.unsaved_answers.append(CloseDecision.SAVE)
    prompts.save_paths.append(tmp_path / "salvo")

    assert workspace.close_project()
    assert (tmp_path / "salvo.aceclip").is_file()


def test_choosing_save_then_cancelling_dialog_keeps_project(workspace, prompts):
    new(workspace)
    prompts.unsaved_answers.append(CloseDecision.SAVE)
    prompts.save_paths.append(None)

    assert not workspace.close_project()
    assert workspace.document is not None


def test_open_replaces_project_after_guard(workspace, prompts, tmp_path):
    path = saved_project(workspace, prompts, tmp_path, "Primeiro")
    new(workspace, "Segundo")
    prompts.unsaved_answers.append(CloseDecision.DISCARD)
    prompts.open_paths.append(path)

    assert workspace.open_project()

    assert workspace.document.display_name == "Primeiro"
    assert not workspace.needs_save_prompt


def test_open_cancelled_or_failed_keeps_current(workspace, prompts, tmp_path):
    saved_project(workspace, prompts, tmp_path)
    current = workspace.document
    prompts.open_paths.append(None)
    assert not workspace.open_project()

    assert not workspace.open_project(tmp_path / "nao_existe.aceclip")

    assert workspace.document is current
    assert prompts.errors[0][0] == "Abrir projeto"


def test_open_dialog_starts_in_last_folder(workspace, prompts, tmp_path):
    saved_project(workspace, prompts, tmp_path)
    seen = []
    prompts.choose_project_to_open = lambda start_dir: seen.append(start_dir)

    workspace.open_project()

    assert seen == [tmp_path]


@pytest.mark.parametrize(
    ("name", "suggested"),
    [
        ("CON", "_CON.aceclip"),
        ("com1.final", "_com1.final.aceclip"),
        ("Lpt9", "_Lpt9.aceclip"),
        ("Console", "Console.aceclip"),
        ("COM10", "COM10.aceclip"),
    ],
)
def test_reserved_windows_device_names_are_prefixed(workspace, prompts, name, suggested):
    new(workspace, name)
    prompts.save_paths.append(None)

    workspace.save_as()

    assert prompts.suggested_save_paths[-1].name == suggested
