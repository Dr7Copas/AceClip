"""Fotos na timeline (9.14): duração, lugar, sobra para transições e o que não vale para elas."""

from dataclasses import replace
from fractions import Fraction

import pytest
from tests.unit.domain.test_timeline import media

from app.application.commands.timeline import (
    AddManyToTimeline,
    AddMediaToTimeline,
    SetTransition,
    add_media_command,
    execute,
)
from app.application.use_cases import build_render_plan
from app.application.use_cases.preview import preview_at
from app.domain.errors import DomainValidationError
from app.domain.media import PHOTO_DURATION, PHOTO_START, MediaInfo, VideoStreamInfo
from app.domain.overlays import Overlay, OverlayKind, new_overlay_id
from app.domain.project import AceClipProject
from app.domain.timeline import AnimatedValue, Keyframe, TrackKind, Transition, TransitionKind
from app.infrastructure.ffmpeg.render_graph import build_graph
from app.infrastructure.ffmpeg.render_parts import split_video


def photo(width=4000, height=3000, rotation=0):
    video = VideoStreamInfo(0, "mjpeg", width, height, rotation=rotation, still=True)
    return replace(media(20), info=MediaInfo(PHOTO_DURATION, video))


def project_with(*sources):
    project = AceClipProject.create("P")
    for source in sources:
        project.add_media(source)
    return project


def pictures(project):
    return next(t for t in project.timeline.tracks if t.kind is TrackKind.VIDEO).clips


def test_photos_last_five_seconds_and_accept_transitions():
    first, second = photo(), photo()
    project = project_with(first, second)
    for source in (first, second):
        execute(project, add_media_command(project, source.media_id, 0))
    rate = project.frame_rate.as_fraction()
    assert [(c.start, c.duration) for c in pictures(project)] == [
        (0, 5 * rate), (5 * rate, 5 * rate)
    ]  # fmt: skip
    assert {c.source_in for c in pictures(project)} == {PHOTO_START}
    execute(
        project, SetTransition(pictures(project)[0].clip_id, Transition(TransitionKind.FADE, 20))
    )
    assert pictures(project)[0].transition_out is not None


def test_many_keep_the_order_and_go_after_the_picture_not_after_the_music():
    video = media(20)
    song = replace(media(200), info=MediaInfo(200, None, media(20).info.audio))
    one, two = photo(), photo()
    project = project_with(video, song, one, two)
    ids = (video.media_id, song.media_id, two.media_id, one.media_id)
    execute(project, AddManyToTimeline(ids, 0, photo_frames=40))
    assert [c.media_id for c in pictures(project)] == [video.media_id, two.media_id, one.media_id]
    end = pictures(project)[0].end
    assert [(c.start, c.duration) for c in pictures(project)[1:]] == [(end, 40), (end + 40, 40)]
    source = preview_at(project, end + 5)
    assert source.is_photo and not preview_at(project, 5).is_photo


def test_a_locked_track_is_left_alone():
    source = photo()
    project = project_with(source)
    execute(project, AddMediaToTimeline(source.media_id))
    track = project.timeline.tracks[0]
    project.set_timeline(replace(project.timeline, tracks=(replace(track, locked=True),)))
    execute(project, AddMediaToTimeline(source.media_id))
    assert [len(t.clips) for t in project.timeline.tracks] == [1, 1]


def test_big_photos_shrink_once_but_keep_what_the_zoom_shows():
    source = photo()
    project = project_with(source)
    execute(project, AddMediaToTimeline(source.media_id))
    inputs, graph, _ = build_graph(build_render_plan(project))
    (opening,) = inputs
    assert opening[2:] == [
        "-f", "image2", "-pattern_type", "none", "-c:v", "mjpeg", "-i", str(source.path)
    ]  # fmt: skip
    assert "scale=1440:1080:out_color_matrix=bt709" in graph
    assert graph.index("scale=1440:1080") < graph.index("loop=loop=")
    clip = pictures(project)[0]
    zoom = AnimatedValue(100, (Keyframe(PHOTO_START, 100), Keyframe(PHOTO_START + 3, 200)))
    track = replace(project.timeline.tracks[0], clips=(replace(clip, zoom=zoom),))
    project.set_timeline(replace(project.timeline, tracks=(track,)))
    assert "scale=2880:2160:" in build_graph(build_render_plan(project))[1]


@pytest.mark.parametrize(("size", "per_part"), [((1920, 1080), 24), ((6000, 4000), 8),
                                               ((8000, 6000), 4)])  # fmt: skip
def test_big_photos_share_a_part_with_fewer_others(size, per_part):
    source = photo(*size)
    project = project_with(source)
    execute(project, AddManyToTimeline((source.media_id,) * 30, 0, photo_frames=10))
    parts = split_video(build_render_plan(project))
    assert max(len(segments) for _origin, segments in parts) == per_part
    assert sum(len(segments) for _origin, segments in parts) == 30


def test_a_photo_is_not_a_video_over_the_project():
    source = photo()
    project = project_with(source)
    over = Overlay(new_overlay_id(), OverlayKind.VIDEO, 0, 30, media_id=source.media_id)
    with pytest.raises(DomainValidationError, match="é uma foto"):
        project.set_overlays((over,))


def test_the_middle_leaves_room_on_both_sides():
    assert PHOTO_START * 2 == PHOTO_DURATION == Fraction(3600)
