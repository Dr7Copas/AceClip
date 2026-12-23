"""Fluxo Gameplay Clips: o clipe vertical montado a partir dos destaques escolhidos."""

from fractions import Fraction
from pathlib import Path

from tests.unit.application.test_captions_use_case import FakeSpeech

from app.application.use_cases import (
    CaptionGenerator,
    MediaImporter,
    ProjectUseCases,
    Workspace,
    caption_requests,
    gameplay_clips,
)
from app.domain.highlights import Highlight
from app.domain.project import FrameRate
from app.domain.timeline import TrackKind, cover_zoom
from app.infrastructure.project_files import JsonProjectRepository

LIVE = Path(r"C:\m\Minha Live  02.mp4")


def highlight(start, end):
    return Highlight(
        Fraction(start), Fraction(end), Fraction(start + 1), 80, ("reação",), "vai, vai"
    )


def vertical_workspace(prompts, prober):
    workspace = Workspace(ProjectUseCases(JsonProjectRepository()), prompts)
    name = gameplay_clips.project_name_for(LIVE)
    workspace.new_project(name, FrameRate.FPS_30, gameplay_clips.GAMEPLAY_RESOLUTION)
    workspace.add_media(workspace.document, MediaImporter(prober).read([LIVE]).sources)
    return workspace


def test_chosen_highlights_become_a_vertical_clip_without_borders(prompts, prober):
    workspace = vertical_workspace(prompts, prober)
    project = workspace.document.project
    assert project.name == "Minha Live 02"
    assert (project.resolution.width, project.resolution.height) == (1080, 1920)
    source = project.media[0]

    chosen = [highlight(50, 58), highlight(2, 10)]
    assert workspace.run_timeline(gameplay_clips.clip_command(source.media_id, chosen))

    video = [c for c in project.timeline.clips() if c.kind is TrackKind.VIDEO]
    assert [c.source_in for c in sorted(video, key=lambda c: c.start)] == [2, 50]
    expected = cover_zoom(*source.info.video.display_size, 1080, 1920)
    assert expected > 100 and all(c.zoom.base == expected for c in video)
    assert all((c.focus_x.base, c.focus_y.base) == (500, 500) for c in video)
    assert workspace.history.undo_label == "adicionar destaques"
    workspace.undo()
    assert not project.timeline.has_clips  # um passo só de desfazer


def test_existing_clips_keep_their_framing(prompts, prober):
    workspace = vertical_workspace(prompts, prober)
    source = workspace.document.project.media[0]
    workspace.run_timeline(gameplay_clips.clip_command(source.media_id, [highlight(0, 4)]))
    plain = gameplay_clips.clip_command(source.media_id, [highlight(20, 24)])
    workspace.run_timeline(type(plain)(plain.media_id, plain.ranges))  # sem preencher
    zooms = sorted(c.zoom.base for c in workspace.document.project.timeline.clips()
                   if c.kind is TrackKind.VIDEO)  # fmt: skip
    assert zooms[0] == 100 and zooms[1] > 100


def test_captions_cover_only_the_chosen_ranges(prompts, prober):
    workspace = vertical_workspace(prompts, prober)
    source = workspace.document.project.media[0]
    workspace.run_timeline(gameplay_clips.clip_command(source.media_id, [highlight(19, 22)]))
    captions = CaptionGenerator(FakeSpeech()).generate(caption_requests(workspace.document.project))
    assert [c.text for c in captions] == ["Nossa, pessoal!"]  # "Boa!" (2 s) ficou de fora


def test_clip_is_suggested_next_to_the_recording(prompts, prober):
    source = vertical_workspace(prompts, prober).document.project.media[0]
    assert gameplay_clips.clip_output(source) == Path(r"C:\m\Minha Live  02 - clipe.mp4")
    assert gameplay_clips.project_name_for(Path(r"C:\m\   .mp4")) == "Clipe vertical"
    assert gameplay_clips.unavailable_reason(None, "Sem modelo.") == "Sem modelo."
    assert gameplay_clips.unavailable_reason("Sem FFmpeg.", "Sem modelo.") == "Sem FFmpeg."
    assert gameplay_clips.unavailable_reason(None, None) is None
