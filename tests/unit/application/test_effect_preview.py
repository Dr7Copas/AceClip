"""Pedaços do preview com efeitos: só onde o player erra, estáveis entre edições."""

from dataclasses import replace
from itertools import pairwise

import pytest
from tests.unit.domain.test_timeline import media, run

from app.application.commands.timeline import AddMediaToTimeline, MoveClip, SplitClip
from app.application.use_cases.effect_preview import (
    CHUNK_SECONDS,
    chunk_plan,
    effect_chunks,
    preview_size,
)
from app.application.use_cases.render_plan import build_still_plan, video_segments
from app.domain.export.plan import TransitionSegment
from app.domain.project import AceClipProject, FrameRate, Resolution
from app.domain.timeline import AnimatedValue, TrackKind, Transition, TransitionKind

LONG = CHUNK_SECONDS * 30


@pytest.fixture
def project():
    project = AceClipProject.create(
        "P", frame_rate=FrameRate.FPS_30, resolution=Resolution(1920, 1080)
    )
    source = media(60)
    project.add_media(source)
    run(project, AddMediaToTimeline(source.media_id, start=0, duration=600))
    return project


def video(project):
    return next(t for t in project.timeline.tracks if t.kind is TrackKind.VIDEO)


def change(project, index=0, **values):
    track = video(project)
    clips = list(track.clips)
    clips[index] = replace(clips[index], **values)
    tracks = tuple(
        replace(t, clips=tuple(clips)) if t is track else t for t in project.timeline.tracks
    )
    project.restore(replace(project.state(), timeline=replace(project.timeline, tracks=tracks)))


def covered(project):
    return {f for c in effect_chunks(project) for f in range(c.start, c.end)}


def test_nothing_is_prepared_without_effects(project):
    assert effect_chunks(project) == ()
    assert effect_chunks(AceClipProject.create("vazio")) == ()


@pytest.mark.parametrize(
    "values",
    [{"fade_in": 20}, {"fade_out": 45}, {"contrast": AnimatedValue(20)},
     {"zoom": AnimatedValue(130)}, {"fade_in": 200, "fade_out": 200}],
)  # fmt: skip
def test_the_same_frames_the_paused_preview_needs_are_covered(project, values):
    change(project, **values)
    needed = {f for f in range(600) if build_still_plan(project, f) is not None}
    assert needed and needed <= covered(project)
    if "fade_in" in values and len(values) == 1:
        assert needed == covered(project)


def test_chunks_are_short_contiguous_and_follow_the_source(project):
    change(project, contrast=AnimatedValue(20))
    chunks = effect_chunks(project)
    assert [c.start for c in chunks] == list(range(0, 600, LONG))
    (whole,) = [s for _start, s in video_segments(project)]
    for chunk in chunks:
        (piece,) = chunk.segments
        assert piece.frames == chunk.end - chunk.start <= LONG
        assert piece.offset == chunk.start
        assert (
            piece.source_start == whole.source_start + chunk.start * FrameRate.FPS_30.frame_duration
        )


def test_a_transition_stays_whole_and_short_clips_share_a_chunk(project):
    for frame in (110, 130, 150):
        run(project, SplitClip(video(project).clips[-1].clip_id, frame))
    change(project, 0, transition_out=Transition(TransitionKind.FADE, 20))
    chunks = effect_chunks(project)
    assert len(chunks) == 1
    assert [type(s) for s in chunks[0].segments] == [TransitionSegment]
    for index in range(4):
        change(project, index, contrast=AnimatedValue(20))
    chunks = effect_chunks(project)
    assert covered(project) == set(range(600))
    assert all(a.end == b.start for a, b in pairwise(chunks))
    assert sum(isinstance(s, TransitionSegment) for c in chunks for s in c.segments) == 1


def test_an_edit_elsewhere_or_a_push_keeps_the_plans(project):
    run(project, SplitClip(video(project).clips[0].clip_id, 300))
    change(project, 1, contrast=AnimatedValue(20))
    before = [chunk_plan(project, c) for c in effect_chunks(project)]
    run(project, MoveClip(video(project).clips[1].clip_id, 337))
    after = [chunk_plan(project, c) for c in effect_chunks(project)]
    assert after == before
    assert {hash(p) for p in after} == {hash(p) for p in before}


@pytest.mark.parametrize(
    ("size", "expected"),
    [((1920, 1080), (1138, 640)), ((1080, 1920), (640, 1138)), ((640, 360), (640, 360))],
)
def test_the_preview_is_small_with_even_sides(size, expected):
    assert preview_size(Resolution(*size)) == expected
