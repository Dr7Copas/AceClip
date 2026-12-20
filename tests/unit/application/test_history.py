from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.application.commands.timeline import (
    AddMediaToTimeline,
    DeleteClip,
    MoveClip,
    SplitClip,
)
from app.application.ports import CloseDecision
from app.application.use_cases import MediaImporter, ProjectUseCases, Workspace
from app.application.use_cases.history import History
from app.domain.project import FrameRate, ProjectState, Resolution
from app.domain.timeline import Timeline
from app.infrastructure.project_files import JsonProjectRepository

FILES = [Path(r"C:\m\a.mp4"), Path(r"C:\m\b.mp4")]


def state(name):
    return ProjectState(name, FrameRate.FPS_30, Resolution.FULL_HD, (), Timeline())


def test_history_undo_redo_and_new_action_clears_redo():
    history = History()
    history.record("um", state("a"))
    history.record("dois", state("b"))

    assert history.undo(state("c")).name == "b"
    assert (history.undo_label, history.redo_label) == ("um", "dois")
    assert history.redo(state("b")).name == "c"
    history.undo(state("c"))

    history.record("três", state("b"))

    assert history.redo_label is None
    assert history.redo(state("x")) is None


def test_history_limit_drops_the_oldest():
    history = History(limit=3)
    for number in range(10):
        history.record(str(number), state(str(number)))

    labels = []
    while history.undo_label:
        labels.append(history.undo_label)
        history.undo(state("x"))

    assert labels == ["9", "8", "7"]
    assert history.undo(state("x")) is None


# --- no Workspace ------------------------------------------------------------------


@pytest.fixture
def workspace(prompts):
    workspace = Workspace(ProjectUseCases(JsonProjectRepository()), prompts)
    workspace.new_project("P", FrameRate.FPS_30, Resolution.FULL_HD)
    return workspace


@pytest.fixture
def imported(workspace, prober):
    workspace.add_media(workspace.document, MediaImporter(prober).read(FILES).sources)
    return workspace


def project(workspace):
    return workspace.document.project


def clips(workspace):
    return list(project(workspace).timeline.clips())


def test_an_import_batch_is_one_step(imported):
    assert len(project(imported).media) == 2
    assert imported.history.undo_label == "importar mídia"

    assert imported.undo()
    assert project(imported).media == ()
    assert imported.redo()
    assert len(project(imported).media) == 2


def test_timeline_edits_undo_one_by_one(imported):
    media_id = project(imported).media[0].media_id
    imported.run_timeline(AddMediaToTimeline(media_id, duration=100))
    imported.run_timeline(SplitClip(clips(imported)[0].clip_id, 40))
    after_split = project(imported).timeline

    assert imported.history.undo_label == "dividir clipe"
    imported.undo()
    assert len(clips(imported)) == 2
    imported.undo()
    assert clips(imported) == []
    imported.redo()
    imported.redo()
    assert project(imported).timeline == after_split
    assert not imported.redo()


def test_refused_or_empty_commands_leave_no_history(imported, prompts):
    media_id = project(imported).media[0].media_id
    imported.run_timeline(AddMediaToTimeline(media_id, duration=100))
    before = imported.history.undo_label

    imported.run_timeline(MoveClip(clips(imported)[0].clip_id, 0))  # não muda nada
    assert not imported.run_timeline(AddMediaToTimeline(media_id, start=10))  # sobrepõe
    assert not imported.remove_media(media_id)  # em uso

    assert imported.history.undo_label == before == "adicionar à timeline"


def test_remove_media_can_be_undone(imported):
    media_id = project(imported).media[0].media_id
    imported.remove_media(media_id)
    assert imported.history.undo_label == "remover mídia"

    imported.undo()

    assert media_id in project(imported).media_by_id


def test_undo_back_to_saved_is_clean_and_history_survives_save(imported, prompts, tmp_path):
    media_id = project(imported).media[0].media_id
    prompts.save_paths.append(tmp_path / "p")
    assert imported.save()
    assert not imported.needs_save_prompt

    imported.run_timeline(AddMediaToTimeline(media_id, duration=30))
    assert imported.needs_save_prompt
    imported.undo()
    assert not imported.needs_save_prompt  # voltou ao que foi salvo
    imported.redo()
    assert imported.needs_save_prompt

    assert imported.save()
    imported.undo()
    assert imported.needs_save_prompt  # agora o salvo é o com o clipe


def test_never_saved_project_stays_unsaved_after_undo(imported, prompts):
    imported.undo()
    assert imported.needs_save_prompt
    prompts.unsaved_answers.append(CloseDecision.CANCEL)
    assert not imported.close_project()


def test_history_is_cleared_when_the_document_changes(imported, prompts, tmp_path):
    prompts.save_paths.append(tmp_path / "p")
    imported.save()
    imported.close_project()
    assert imported.history.undo_label is None and not imported.undo()

    imported.open_project(tmp_path / "p.aceclip")

    assert imported.history.undo_label is None
    assert not imported.needs_save_prompt


def test_delete_then_undo_restores_the_linked_pair(imported):
    media_id = project(imported).media[0].media_id
    imported.run_timeline(AddMediaToTimeline(media_id, duration=60))
    before = project(imported).timeline

    imported.run_timeline(DeleteClip(clips(imported)[0].clip_id))
    imported.undo()

    assert project(imported).timeline == before


def test_restore_refuses_a_state_that_breaks_the_rules(imported):
    from app.domain.timeline import TimelineError

    media_id = project(imported).media[0].media_id
    imported.run_timeline(AddMediaToTimeline(media_id, duration=60))
    current = project(imported)
    broken = ProjectState(
        current.name, current.frame_rate, current.resolution, (), current.timeline
    )
    stamp = current.modified_at

    with pytest.raises(TimelineError):
        current.restore(broken, clock=lambda: datetime(2030, 1, 1, tzinfo=UTC))

    assert current.media and current.modified_at == stamp


def test_highlights_go_to_the_end_in_source_order_as_one_step(imported, prompts):
    from fractions import Fraction

    from app.application.commands.timeline import AddHighlights
    from app.domain.timeline import TrackKind

    media_id = project(imported).media[0].media_id
    ranges = ((Fraction(40), Fraction(50)), (Fraction(10), Fraction(31, 2)))
    assert imported.run_timeline(AddHighlights(media_id, ranges))

    video = [c for c in clips(imported) if c.kind is TrackKind.VIDEO]
    assert [(c.start, c.duration, c.source_in) for c in video] == [
        (0, 165, Fraction(10)),
        (165, 300, Fraction(40)),
    ]
    assert len(clips(imported)) == 4  # cada trecho com seu áudio vinculado
    assert imported.history.undo_label == "adicionar destaques"
    imported.undo()
    assert clips(imported) == []

    late = AddHighlights(media_id, ((Fraction(70), Fraction(80)),))  # passa do fim (75 s)
    assert not imported.run_timeline(late)
    assert not imported.run_timeline(AddHighlights(media_id, ()))
    assert clips(imported) == [] and len(prompts.errors) == 2


def test_change_format_fills_and_undoes_in_one_step(imported, prompts):
    media_id = project(imported).media[0].media_id
    imported.run_timeline(AddMediaToTimeline(media_id, duration=100))

    assert imported.change_format(Resolution.VERTICAL_FULL_HD, fill=True)

    video = next(c for c in clips(imported) if c.kind == "video")
    assert project(imported).resolution == Resolution.VERTICAL_FULL_HD
    assert video.zoom.base == 317 and imported.history.undo_label == "mudar formato"
    imported.undo()
    video = next(c for c in clips(imported) if c.kind == "video")
    assert project(imported).resolution == Resolution.FULL_HD and not video.framed
    imported.redo()
    assert project(imported).resolution == Resolution.VERTICAL_FULL_HD


def test_change_format_without_fill_keeps_the_clips(imported):
    media_id = project(imported).media[0].media_id
    imported.run_timeline(AddMediaToTimeline(media_id, duration=100))
    imported.change_format(Resolution.SQUARE_1080, fill=False)
    assert project(imported).resolution == Resolution.SQUARE_1080
    assert not any(c.framed for c in clips(imported))
