"""Legendas no projeto: gerar da fala, editar, desfazer, e o que é gerado (só o usado)."""

from fractions import Fraction
from pathlib import Path

import pytest

from app.application.commands.timeline import AddMediaToTimeline, TrimClipStart
from app.application.use_cases import (
    CaptionGenerator,
    MediaImporter,
    ProjectUseCases,
    Workspace,
    caption_requests,
)
from app.domain.captions import Caption, CaptionWord, captions_on_timeline
from app.domain.highlights import AnalysisError
from app.domain.project import FrameRate, Resolution
from app.domain.speech import Transcript, TranscriptSegment, TranscriptWord
from app.infrastructure.project_files import JsonProjectRepository

FILES = [Path(r"C:\m\live.mp4"), Path(r"C:\m\outra.mp4")]


class FakeSpeech:
    def __init__(self, available=True):
        self.available = available
        self.unavailable_reason = None if available else "Destaques desabilitados. Sem modelo."
        self.needs_model = not available
        self.calls = []
        self.doubtful, self.aligned = (), []

    def transcribe(self, source, on_progress=lambda f: None, check_cancelled=lambda: None):
        self.calls.append(source.path.name)
        on_progress(0.5)
        boa = TranscriptWord(2.0, 2.4, "Boa!")
        nossa = (TranscriptWord(20.0, 20.5, "Nossa,"), TranscriptWord(20.5, 21.0, "pessoal!"))
        longe = TranscriptWord(60.0, 60.5, "Longe.")
        segments = (
            TranscriptSegment(2.0, 2.4, "Boa!", (boa,)),
            TranscriptSegment(20.0, 21.0, "Nossa, pessoal!", nossa),
            TranscriptSegment(60.0, 60.5, "Longe.", (longe,)),
        )
        return Transcript("pt", segments, self.doubtful)

    def align(self, source, transcript, ranges, on_progress=None, check_cancelled=None):
        self.aligned.append(tuple(ranges))
        first = TranscriptWord(6.0, 6.4, "Boa!")
        on_progress(1.0)
        return Transcript(
            "pt", (TranscriptSegment(6.0, 6.4, "Boa!", (first,)), *transcript.segments[1:])
        )


@pytest.fixture
def workspace(prompts, prober):
    workspace = Workspace(ProjectUseCases(JsonProjectRepository()), prompts)
    workspace.new_project("P", FrameRate.FPS_30, Resolution.FULL_HD)
    workspace.add_media(workspace.document, MediaImporter(prober).read(FILES).sources)
    return workspace


def project(workspace):
    return workspace.document.project


def test_requests_cover_only_the_used_parts_of_recordings_on_the_timeline(workspace):
    live = project(workspace).media[0].media_id
    workspace.run_timeline(AddMediaToTimeline(live, source_in=Fraction(10), duration=30 * 15))
    workspace.run_timeline(AddMediaToTimeline(live, source_in=Fraction(20), duration=30 * 10))
    requests = caption_requests(project(workspace))
    assert [r.source.media_id for r in requests] == [live]  # a outra não está na timeline
    assert requests[0].ranges == ((10.0, 30.0),)  # trechos sobrepostos viram um


def test_generate_replaces_captions_in_one_undo_step(workspace):
    live = project(workspace).media[0].media_id
    workspace.run_timeline(AddMediaToTimeline(live, source_in=Fraction(0), duration=30 * 30))
    speech = FakeSpeech()
    progress = []
    captions = CaptionGenerator(speech).generate(caption_requests(project(workspace)),
                                                 progress.append)  # fmt: skip
    assert [c.text for c in captions] == ["Boa!", "Nossa, pessoal!"]  # 60 s fica de fora
    assert progress[-1] == 1.0 and speech.calls == ["live.mp4"]

    assert workspace.replace_captions({live}, captions)
    assert workspace.history.undo_label == "gerar legendas"
    assert workspace.document.has_unsaved_changes
    first = project(workspace).captions[0]
    assert workspace.edit_caption_text(first.caption_id, "Boa demais!")
    assert workspace.retime_caption(first.caption_id, 1500, 2600)
    edited = project(workspace).captions[0]
    assert (edited.text, edited.start_ms, edited.end_ms, edited.words) == (
        "Boa demais!", 1500, 2600, ())  # fmt: skip
    assert workspace.remove_caption(first.caption_id)
    assert len(project(workspace).captions) == 1
    for label in ("remover legenda", "ajustar tempo da legenda", "editar legenda"):
        assert workspace.history.undo_label == label
        workspace.undo()
    assert project(workspace).captions == captions
    workspace.undo()
    assert project(workspace).captions == ()
    workspace.redo()
    assert project(workspace).captions == captions


def test_bad_edits_become_messages_and_leave_no_history(workspace, prompts):
    live = project(workspace).media[0].media_id
    first = Caption("aaaa0000-0000-4000-8000-000000000001", live, 1000, 2000, "Boa")
    second = Caption("aaaa0000-0000-4000-8000-000000000002", live, 3000, 4000, "Nossa")
    workspace.replace_captions({live}, (first, second))
    label = workspace.history.undo_label
    assert not workspace.edit_caption_text(first.caption_id, "   ")
    assert not workspace.retime_caption(first.caption_id, 1000, 3500)  # cobriria a segunda
    assert not workspace.remove_caption("aaaa0000-0000-4000-8000-000000000009")
    assert len(prompts.errors) == 3 and workspace.history.undo_label == label


def test_removing_a_recording_takes_its_captions_along_and_undo_brings_them_back(workspace):
    other = project(workspace).media[1].media_id
    caption = Caption("aaaa0000-0000-4000-8000-000000000001", other, 0, 500, "Oi",
                      (CaptionWord(0, 500, "Oi"),))  # fmt: skip
    workspace.replace_captions({other}, (caption,))
    assert workspace.remove_media(other)
    assert project(workspace).captions == ()
    workspace.undo()
    assert project(workspace).captions == (caption,)


def test_captions_stay_in_sync_after_trimming_the_clip(workspace):
    live = project(workspace).media[0].media_id
    workspace.run_timeline(AddMediaToTimeline(live, duration=30 * 30))
    caption = Caption("aaaa0000-0000-4000-8000-000000000001", live, 20000, 21000, "Nossa")
    workspace.replace_captions({live}, (caption,))
    clip = next(project(workspace).timeline.clips())
    before = captions_on_timeline(project(workspace).timeline, project(workspace).captions,
                                  FrameRate.FPS_30)  # fmt: skip
    workspace.run_timeline(TrimClipStart(clip.clip_id, clip.start + 150))  # corta 5 s
    after = captions_on_timeline(project(workspace).timeline, project(workspace).captions,
                                 FrameRate.FPS_30)  # fmt: skip
    assert before[0].start == 600 and after[0].start == 600  # o trecho falado não muda


def test_generator_messages():
    generator = CaptionGenerator(FakeSpeech(available=False))
    assert not generator.available and generator.needs_model
    assert generator.unavailable_reason.startswith("Legendas da fala indisponíveis")
    with pytest.raises(AnalysisError, match="Coloque na timeline"):
        CaptionGenerator(FakeSpeech()).generate(())


def test_doubtful_times_are_fixed_only_where_the_timeline_uses_them(workspace):
    live = project(workspace).media[0].media_id
    workspace.run_timeline(AddMediaToTimeline(live, duration=30 * 15))
    requests = caption_requests(project(workspace))
    speech, progress = FakeSpeech(), []
    assert CaptionGenerator(speech).generate(requests)[0].start_ms == 2000
    assert speech.aligned == []  # sem trecho duvidoso não se ouve de novo
    speech.doubtful = ((0.0, 15.0),)
    captions = CaptionGenerator(speech).generate(requests, progress.append)
    assert captions[0].start_ms == 6000 and speech.aligned == [requests[0].ranges]
    assert progress == sorted(progress) and progress[-1] == 1.0
