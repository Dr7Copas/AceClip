"""Comando "enquadrar": um clipe ou todos da mesma gravação, com um só Desfazer."""

from dataclasses import replace
from fractions import Fraction

import pytest
from tests.unit.application.test_gameplay_clips import highlight, vertical_workspace

from app.application.commands.timeline import (
    AddMediaToTimeline,
    SetAnimation,
    SetBlurBackground,
    SetLayout,
    SetTrackFlags,
    SplitClip,
)
from app.application.use_cases import build_still_plan, gameplay_clips
from app.application.use_cases.render_plan import looks_different, video_segments
from app.domain.errors import DomainValidationError
from app.domain.timeline import (
    AnimatedValue,
    Crop,
    Keyframe,
    Layout,
    Stack,
    TrackKind,
    fill_canvas,
)

STACK = Stack(Crop(0, 0, 3000, 3033), Crop(2600, 0, 4600, 10_000), 320)
STACKED = Layout(STACK)


@pytest.fixture
def workspace(prompts, prober):
    return vertical_workspace(prompts, prober)


def videos(workspace):
    clips = workspace.document.project.timeline.clips()
    return sorted((c for c in clips if c.kind is TrackKind.VIDEO), key=lambda c: c.start)


def make(workspace, layout=None):
    media_id = workspace.document.project.media[0].media_id
    chosen = [highlight(2, 10), highlight(50, 58)]
    assert workspace.run_timeline(gameplay_clips.clip_command(media_id, chosen, layout))
    return videos(workspace)


def test_the_new_clips_are_born_with_the_chosen_layout(workspace):
    clips = make(workspace, STACKED)
    assert [c.stack for c in clips] == [STACK, STACK] and all(c.zoom.base == 100 for c in clips)
    workspace.undo()
    assert not workspace.document.project.timeline.has_clips
    full = make(workspace, Layout(None, 350, 400, 500))
    assert all((c.stack, c.zoom.base, c.focus_x.base) == (None, 350, 400) for c in full)


def test_one_clip_or_every_clip_of_the_recording(workspace):
    first, second = make(workspace)
    assert workspace.run_timeline(SetLayout(first.clip_id, STACKED))
    assert [c.stack for c in videos(workspace)] == [STACK, None]
    workspace.undo()
    assert workspace.run_timeline(SetLayout(second.clip_id, STACKED, everywhere=True))
    assert [c.stack for c in videos(workspace)] == [STACK, STACK]
    assert workspace.history.undo_label == "enquadrar"
    workspace.undo()
    assert [c.stack for c in videos(workspace)] == [None, None]


def test_changing_the_crops_keeps_the_zoom_over_the_stack(workspace):
    clip = make(workspace, STACKED)[0]
    zoom = AnimatedValue(100, (Keyframe(Fraction(2), 100), Keyframe(Fraction(3), 130)))
    workspace.run_timeline(SetAnimation(clip.clip_id, "zoom", zoom))
    other = replace(STACK, split=400)
    workspace.run_timeline(SetLayout(clip.clip_id, Layout(other)))
    changed = videos(workspace)[0]
    assert changed.stack == other and changed.zoom == zoom
    workspace.run_timeline(SetLayout(clip.clip_id, Layout(None, 317)))
    changed = videos(workspace)[0]
    assert changed.stack is None and changed.zoom == AnimatedValue(317)


def test_a_locked_track_is_not_touched(workspace, prompts):
    clip = make(workspace)[0]
    track, _ = workspace.document.project.timeline.find(clip.clip_id)
    workspace.run_timeline(SetTrackFlags(track.track_id, locked=True))
    assert not workspace.run_timeline(SetLayout(clip.clip_id, STACKED, everywhere=True))
    assert prompts.errors and videos(workspace)[0].stack is None


def test_the_preview_knows_it_differs_and_a_new_format_keeps_the_stack(workspace):
    make(workspace, STACKED)
    project = workspace.document.project
    assert build_still_plan(project, 5).video[0].stack == STACK
    assert all(looks_different(s, project.resolution) for _start, s in video_segments(project))
    wide = fill_canvas(project.timeline, project.media_by_id, (1080, 1920), (1920, 1080))
    assert wide == project.timeline


def test_audio_never_has_a_stack(workspace):
    make(workspace)
    audio = next(c for c in workspace.document.project.timeline.clips()
                 if c.kind is TrackKind.AUDIO)  # fmt: skip
    with pytest.raises(DomainValidationError):
        replace(audio, stack=STACK)


def test_a_photo_is_refused(workspace, prompts, prober, tmp_path):
    photo = prober.probe(tmp_path / "foto.jpg")
    workspace.add_media(workspace.document, (photo,))
    workspace.run_timeline(AddMediaToTimeline(photo.media_id, duration=60))
    clip = videos(workspace)[-1]
    assert not workspace.run_timeline(SetLayout(clip.clip_id, STACKED))
    assert "fotos" in prompts.errors[-1][1]


def test_blurred_background_follows_the_clip(workspace):
    wide = Layout(None, 178, 400, 500, blur_background=True)
    first, second = make(workspace, wide)
    assert first.blur_background and second.blur_background
    project = workspace.document.project
    assert build_still_plan(project, 5).video[0].blur_background
    kept = fill_canvas(project.timeline, project.media_by_id, (1080, 1920), (1920, 1080))
    assert kept == project.timeline
    assert workspace.run_timeline(SplitClip(first.clip_id, 30))
    assert all(c.blur_background for c in videos(workspace))
    workspace.run_timeline(SetBlurBackground(second.clip_id, False))
    assert [c.blur_background for c in videos(workspace)] == [True, True, False]
    workspace.undo()
    workspace.run_timeline(SetLayout(first.clip_id, STACKED))
    assert not videos(workspace)[0].blur_background
    audio = next(c for c in project.timeline.clips() if c.kind is TrackKind.AUDIO)
    with pytest.raises(DomainValidationError):
        replace(audio, blur_background=True)


def test_blurred_background_works_on_a_photo(workspace, prober, tmp_path):
    photo = prober.probe(tmp_path / "foto.jpg")
    workspace.add_media(workspace.document, (photo,))
    workspace.run_timeline(AddMediaToTimeline(photo.media_id, duration=60))
    assert workspace.run_timeline(SetBlurBackground(videos(workspace)[-1].clip_id, True))
    assert videos(workspace)[-1].blur_background
