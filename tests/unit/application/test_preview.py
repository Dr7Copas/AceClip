from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path

from app.application.commands.timeline import (
    AddMediaToTimeline,
    MoveClip,
    SplitClip,
    execute,
)
from app.application.use_cases import next_boundary, preview_at
from app.domain.media import (
    AudioStreamInfo,
    MediaFingerprint,
    MediaInfo,
    MediaSource,
    VideoStreamInfo,
    new_media_id,
)
from app.domain.project import AceClipProject, FrameRate
from app.domain.timeline import Timeline, Track, TrackKind, new_id

NTSC = FrameRate.NTSC_29_97


def media(name, *, video=True, audio=1, duration=10):
    stream = VideoStreamInfo(0, "hevc", 1920, 1080, variable_frame_rate=True)
    return MediaSource(
        new_media_id(),
        Path(rf"C:\m\{name}"),
        MediaFingerprint(1, 1),
        MediaInfo(
            Fraction(duration),
            stream if video else None,
            tuple(AudioStreamInfo(i + 1, "aac", 48000, 2) for i in range(audio)),
        ),
    )


def project(*sources):
    result = AceClipProject.create(
        "P", frame_rate=NTSC, clock=lambda: datetime(2026, 12, 14, tzinfo=UTC)
    )
    for source in sources:
        result.add_media(source)
    return result


def add(target, source, **kwargs):
    execute(target, AddMediaToTimeline(source.media_id, **kwargs))


def clips(target, track=0):
    return target.timeline.tracks[track].clips


def test_empty_timeline_and_gaps_show_nothing():
    source = media("a.mp4")
    target = project(source)
    assert preview_at(target, 0) is None

    add(target, source, start=30, duration=30)

    assert preview_at(target, 29) is None
    assert preview_at(target, 30) is not None
    assert preview_at(target, 60) is None


def test_source_instant_is_exact_in_ntsc():
    source = media("a.mp4")
    target = project(source)
    add(target, source, source_in=Fraction(2), duration=100)
    add(target, source, start=200, duration=30)

    shown = preview_at(target, 45)

    assert shown.media == source and shown.has_picture and shown.audio_track == 0
    assert shown.seconds_at(45, NTSC) == 2 + Fraction(45 * 1001, 30000)
    assert preview_at(target, 200).seconds_at(200, NTSC) == 0


def test_split_clip_continues_from_the_cut():
    source = media("a.mp4")
    target = project(source)
    add(target, source, duration=90)
    execute(target, SplitClip(clips(target)[0].clip_id, 40))

    left, right = preview_at(target, 39), preview_at(target, 40)

    assert right.clip_start == 40
    assert right.seconds_at(40, NTSC) == left.seconds_at(40, NTSC)


def test_second_audio_stream_is_addressed_by_position():
    source = media("a.mp4", audio=2)
    target = project(source)
    add(target, source)
    game, mic = clips(target, 1)[0], clips(target, 2)[0]
    assert (game.stream_index, mic.stream_index) == (1, 2)

    tracks = (target.timeline.tracks[0], target.timeline.tracks[2])
    target.set_timeline(Timeline(tracks))

    assert preview_at(target, 0).audio_track == 1


def test_video_without_audio_clip_is_silent():
    source = media("mudo.mp4", audio=0)
    target = project(source)
    add(target, source)
    assert preview_at(target, 0).audio_track is None


def test_audio_only_has_no_picture():
    music = media("m.mp3", video=False)
    target = project(music)
    add(target, music)

    shown = preview_at(target, 10)

    assert not shown.has_picture and shown.audio_track == 0


def test_later_video_track_is_on_top():
    bottom, top = media("baixo.mp4"), media("cima.mp4", audio=0)
    target = project(bottom, top)
    add(target, bottom, duration=100)
    extra = Track(new_id(), TrackKind.VIDEO)
    target.set_timeline(Timeline((*target.timeline.tracks, extra)))
    add(target, top, start=200, duration=30)
    top_clip = next(c for c in target.timeline.clips() if c.start == 200)
    execute(target, MoveClip(top_clip.clip_id, 20, extra.track_id))

    assert preview_at(target, 25).media == top
    assert preview_at(target, 10).media == bottom
    assert preview_at(target, 60).media == bottom
    assert next_boundary(target.timeline, 0) == 20
    assert next_boundary(target.timeline, 20) == 50
    assert next_boundary(target.timeline, 500) == target.timeline.duration
