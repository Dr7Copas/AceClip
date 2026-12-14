import random
from datetime import UTC, datetime, timedelta
from fractions import Fraction
from itertools import pairwise
from pathlib import Path

import pytest

from app.application.commands.timeline import (
    AddMediaToTimeline,
    DeleteClip,
    MoveClip,
    SplitClip,
    TrimClipEnd,
    TrimClipStart,
    execute,
)
from app.domain.errors import DomainValidationError
from app.domain.frame_rate import FrameRate
from app.domain.media import (
    AudioStreamInfo,
    MediaFingerprint,
    MediaInfo,
    MediaSource,
    VideoStreamInfo,
    new_media_id,
)
from app.domain.project import AceClipProject
from app.domain.timeline import (
    Clip,
    Timeline,
    TimelineError,
    Track,
    TrackKind,
    new_id,
)
from app.domain.timing import frames_to_seconds

T0 = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)


class Clock:
    def __init__(self):
        self.now = T0

    def __call__(self):
        self.now += timedelta(seconds=1)
        return self.now


def media(duration=10, *, video=True, audio_tracks=1, name="jogo.mp4", rate=None):
    stream = VideoStreamInfo(0, "hevc", 1920, 1080, rate, variable_frame_rate=rate is not None)
    return MediaSource(
        new_media_id(),
        Path(rf"C:\midia\{name}"),
        MediaFingerprint(1, 1),
        MediaInfo(
            Fraction(duration),
            stream if video else None,
            tuple(AudioStreamInfo(i + 1, "aac", 48000, 2) for i in range(audio_tracks)),
        ),
    )


def project(*sources, frame_rate=FrameRate.FPS_30):
    result = AceClipProject.create("P", frame_rate=frame_rate, clock=Clock())
    for source in sources:
        result.add_media(source, clock=Clock())
    return result


def run(target, command):
    execute(target, command, clock=Clock())


def add(target, source, **kwargs):
    run(target, AddMediaToTimeline(source.media_id, **kwargs))
    return next(c for c in target.timeline.clips() if c.start == kwargs.get("start", c.start))


def clips(target):
    return list(target.timeline.clips())


def check_invariants(target):
    for track in target.timeline.tracks:
        for previous, current in pairwise(track.clips):
            assert previous.end <= current.start
    for clip in clips(target):
        source = target.media_by_id[clip.media_id]
        end = clip.source_in + frames_to_seconds(clip.duration, target.frame_rate)
        assert clip.source_in >= 0 and end <= source.info.duration
        assert clip.start >= 0 and clip.duration >= 1
    groups = {}
    for clip in clips(target):
        if clip.link_id:
            groups.setdefault(clip.link_id, []).append(clip)
    for members in groups.values():
        assert len({(c.start, c.duration, c.source_in) for c in members}) == 1


# --- adicionar -------------------------------------------------------------------------


def test_add_creates_linked_video_and_audio_tracks():
    source = media()
    target = project(source)

    add(target, source)

    video, audio = target.timeline.tracks
    assert (video.kind, audio.kind) == (TrackKind.VIDEO, TrackKind.AUDIO)
    assert video.clips[0].duration == audio.clips[0].duration == 300
    assert video.clips[0].link_id == audio.clips[0].link_id is not None
    assert audio.clips[0].stream_index == 1
    check_invariants(target)


def test_game_and_mic_tracks_are_never_dropped():
    source = media(audio_tracks=2)
    target = project(source)

    add(target, source)

    assert [t.kind for t in target.timeline.tracks] == ["video", "audio", "audio"]
    assert [c.stream_index for c in clips(target)] == [0, 1, 2]


def test_append_goes_after_last_clip_reusing_tracks():
    source = media(2)
    target = project(source)

    add(target, source)
    add(target, source)

    assert len(target.timeline.tracks) == 2
    assert [c.start for c in target.timeline.tracks[0].clips] == [0, 60]
    assert target.timeline.duration == 120


def test_audio_only_and_video_only_are_not_linked():
    music, silent = media(video=False, name="m.mp3"), media(audio_tracks=0, name="v.mp4")
    target = project(music, silent)

    add(target, music)
    add(target, silent)

    assert all(c.link_id is None for c in clips(target))


def test_overlap_is_refused_and_nothing_changes():
    source = media()
    target = project(source)
    add(target, source)
    before, stamp = target.timeline, target.modified_at

    with pytest.raises(TimelineError, match="sobrepõem"):
        run(target, AddMediaToTimeline(source.media_id, start=10))

    assert target.timeline is before and target.modified_at == stamp


@pytest.mark.parametrize(
    "command",
    [
        {"media_id": "desconhecida"},
        {"duration": 301},
        {"duration": 0},
        {"source_in": Fraction(10)},
    ],
)
def test_add_beyond_media_is_refused(command):
    source = media()
    target = project(source)
    kwargs = {"media_id": source.media_id, **command}
    with pytest.raises(TimelineError):
        run(target, AddMediaToTimeline(**kwargs))
    assert not target.timeline.has_clips


def test_60fps_variable_source_in_ntsc_project_uses_only_whole_frames():
    source = media(Fraction("59.464"), rate=FrameRate(1772000000, 29726377))
    target = project(source, frame_rate=FrameRate.NTSC_29_97)

    add(target, source)

    last = clips(target)[0].duration
    assert last == 1782  # floor(59.464 * 30000/1001)
    with pytest.raises(TimelineError):
        run(project(source, frame_rate=FrameRate.NTSC_29_97),
            AddMediaToTimeline(source.media_id, duration=last + 1))  # fmt: skip
    check_invariants(target)


# --- mover / aparar / dividir / apagar -------------------------------------------------


@pytest.fixture
def loaded():
    source = media(10)
    target = project(source)
    add(target, source)
    return target, source


def test_move_moves_the_linked_partner(loaded):
    target, _ = loaded
    run(target, MoveClip(clips(target)[0].clip_id, 45))

    assert [c.start for c in clips(target)] == [45, 45]


def test_move_to_track_of_other_kind_is_refused(loaded):
    target, _ = loaded
    video, audio = target.timeline.tracks
    with pytest.raises(TimelineError, match="outro tipo"):
        run(target, MoveClip(video.clips[0].clip_id, 0, audio.track_id))


def test_move_to_another_track_keeps_partner_on_its_track():
    source = media(2)
    target = project(source)
    add(target, source)
    extra = Track(new_id(), TrackKind.VIDEO)
    target.set_timeline(Timeline((*target.timeline.tracks, extra)), clock=Clock())
    video_clip = clips(target)[0]

    run(target, MoveClip(video_clip.clip_id, 30, extra.track_id))

    assert target.timeline.tracks[0].clips == ()
    assert target.timeline.tracks[2].clips[0].start == 30
    assert target.timeline.tracks[1].clips[0].start == 30


@pytest.mark.parametrize("start", [-1, 2.5, True])
def test_move_to_invalid_position_is_refused(loaded, start):
    target, _ = loaded
    with pytest.raises(TimelineError):
        run(target, MoveClip(clips(target)[0].clip_id, start))


def test_trim_start_shifts_source_and_can_extend_back(loaded):
    target, _ = loaded
    clip_id = clips(target)[0].clip_id

    run(target, TrimClipStart(clip_id, 30))
    assert [(c.start, c.duration, c.source_in) for c in clips(target)] == [(30, 270, 1)] * 2

    run(target, TrimClipStart(clip_id, -500))  # limitado ao início do arquivo
    assert [(c.start, c.duration, c.source_in) for c in clips(target)] == [(0, 300, 0)] * 2


def test_trim_is_clamped_to_one_frame_and_media_end(loaded):
    target, _ = loaded
    clip_id = clips(target)[0].clip_id

    run(target, TrimClipStart(clip_id, 9999))
    assert clips(target)[0].duration == 1
    run(target, TrimClipStart(clip_id, 0))
    run(target, TrimClipEnd(clip_id, 9999))
    assert clips(target)[0].end == 300
    run(target, TrimClipEnd(clip_id, -5))
    assert clips(target)[0].duration == 1
    check_invariants(target)


def test_trim_stops_at_neighbour():
    source = media(10)
    target = project(source)
    add(target, source, duration=60)
    run(target, AddMediaToTimeline(source.media_id, start=90, duration=60, source_in=Fraction(3)))
    first, second = target.timeline.tracks[0].clips

    run(target, TrimClipEnd(first.clip_id, 200))
    assert target.timeline.tracks[0].clips[0].end == 90
    run(target, TrimClipStart(second.clip_id, 0))
    assert target.timeline.tracks[0].clips[1].start == 90


def test_split_and_trim_back_restores_original_range(loaded):
    target, _ = loaded
    original = clips(target)[0]

    run(target, SplitClip(original.clip_id, 100))

    left, right = target.timeline.tracks[0].clips
    assert (left.duration, right.start, right.duration) == (100, 100, 200)
    assert right.source_in == Fraction(100, 30)
    assert left.link_id != right.link_id and right.link_id is not None
    _, audio_right = target.timeline.tracks[1].clips
    assert audio_right.link_id == right.link_id
    check_invariants(target)

    run(target, DeleteClip(right.clip_id))
    run(target, TrimClipEnd(left.clip_id, 300))
    restored = clips(target)[0]
    assert (restored.start, restored.duration, restored.source_in) == (0, 300, 0)


@pytest.mark.parametrize("frame", [0, 300, -1, 500])
def test_split_outside_the_clip_is_refused(loaded, frame):
    target, _ = loaded
    with pytest.raises(TimelineError, match="dentro"):
        run(target, SplitClip(clips(target)[0].clip_id, frame))


def test_delete_removes_linked_clips(loaded):
    target, _ = loaded
    run(target, DeleteClip(clips(target)[1].clip_id))
    assert not target.timeline.has_clips


def test_unknown_clip_is_refused(loaded):
    target, _ = loaded
    with pytest.raises(TimelineError, match="não encontrado"):
        run(target, DeleteClip(new_id()))


# --- regras do projeto ------------------------------------------------------------------


def test_edits_mark_the_project_modified(loaded):
    target, _ = loaded
    stamp = target.modified_at
    execute(target, MoveClip(clips(target)[0].clip_id, 10), clock=lambda: stamp.replace(year=2027))
    assert target.modified_at > stamp


def test_no_op_does_not_mark_modified(loaded):
    target, _ = loaded
    stamp = target.modified_at
    run(target, MoveClip(clips(target)[0].clip_id, 0))
    assert target.modified_at == stamp


def test_frame_rate_cannot_change_with_clips(loaded):
    target, _ = loaded
    stamp = target.modified_at

    with pytest.raises(DomainValidationError, match="taxa de quadros"):
        target.change_frame_rate(FrameRate.FPS_60)

    target.change_frame_rate(FrameRate.FPS_30, clock=Clock())  # mesma taxa: permitido
    assert target.frame_rate == FrameRate.FPS_30
    assert target.modified_at >= stamp


def test_media_in_use_cannot_be_removed(loaded):
    target, source = loaded
    with pytest.raises(DomainValidationError, match="em uso"):
        target.remove_media(source.media_id)

    run(target, DeleteClip(clips(target)[0].clip_id))
    target.remove_media(source.media_id, clock=Clock())
    assert target.media == ()


def test_media_pool_rules():
    source = media()
    target = project(source)
    with pytest.raises(DomainValidationError, match="já está"):
        target.add_media(source)
    with pytest.raises(DomainValidationError, match="não encontrada"):
        target.remove_media(new_media_id())


def test_set_timeline_checks_media_and_streams():
    source = media(audio_tracks=1)
    target = project(source)
    for stream_index, media_id in ((9, source.media_id), (1, new_media_id())):
        clip = Clip(new_id(), media_id, TrackKind.AUDIO, stream_index, 0, 30)
        with pytest.raises(TimelineError):
            target.set_timeline(Timeline((Track(new_id(), TrackKind.AUDIO, (clip,)),)))
    video = Clip(new_id(), media(video=False).media_id, TrackKind.VIDEO, 0, 0, 30)
    with pytest.raises(TimelineError):
        target.set_timeline(Timeline((Track(new_id(), TrackKind.VIDEO, (video,)),)))


@pytest.mark.parametrize(
    "changes",
    [
        {"duration": 0},
        {"duration": True},
        {"start": -1},
        {"source_in": 1.5},
        {"clip_id": "x"},
        {"link_id": "y"},
        {"kind": "video"},
    ],
)
def test_invalid_clip(changes):
    values = {
        "clip_id": new_id(),
        "media_id": new_media_id(),
        "kind": TrackKind.VIDEO,
        "stream_index": 0,
        "start": 0,
        "duration": 10,
    }
    with pytest.raises(DomainValidationError):
        Clip(**{**values, **changes})


def test_touching_clips_are_allowed_but_overlap_and_wrong_kind_are_not():
    def clip(start, kind=TrackKind.VIDEO):
        return Clip(new_id(), new_media_id(), kind, 0, start, 10)

    Track(new_id(), TrackKind.VIDEO, (clip(10), clip(0)))
    with pytest.raises(TimelineError):
        Track(new_id(), TrackKind.VIDEO, (clip(0), clip(9)))
    with pytest.raises(TimelineError):
        Track(new_id(), TrackKind.VIDEO, (clip(0, TrackKind.AUDIO),))


def test_misaligned_linked_clips_are_rejected():
    link, media_id = new_id(), new_media_id()
    first = Clip(new_id(), media_id, TrackKind.VIDEO, 0, 0, 10, 0, link)
    second = Clip(new_id(), media_id, TrackKind.AUDIO, 1, 0, 11, 0, link)
    with pytest.raises(TimelineError, match="alinhados"):
        Timeline(
            (
                Track(new_id(), TrackKind.VIDEO, (first,)),
                Track(new_id(), TrackKind.AUDIO, (second,)),
            )
        )


def random_edit(choice, clip_id, frame):
    if choice == "move":
        return MoveClip(clip_id, max(0, frame))
    if choice == "trim_start":
        return TrimClipStart(clip_id, frame)
    if choice == "trim_end":
        return TrimClipEnd(clip_id, frame)
    if choice == "split":
        return SplitClip(clip_id, frame)
    return DeleteClip(clip_id)


def test_random_edits_keep_the_invariants():
    rng = random.Random(1234)
    sources = [media(8, audio_tracks=2), media(Fraction("5.5"), name="b.mp4"),
               media(6, video=False, name="c.mp3")]  # fmt: skip
    target = project(*sources, frame_rate=FrameRate.NTSC_29_97)
    applied = refused = 0

    for _ in range(600):
        existing = clips(target)
        choice = rng.choice(["add", "move", "trim_start", "trim_end", "split", "delete"])
        if choice == "add" or not existing:
            command = AddMediaToTimeline(
                rng.choice(sources).media_id,
                start=rng.choice([None, rng.randrange(0, 900)]),
                source_in=Fraction(rng.randrange(0, 90), 30),
                duration=rng.choice([None, rng.randrange(1, 120)]),
            )
        else:
            clip = rng.choice(existing)
            frame = rng.randrange(-50, 1200)
            command = random_edit(choice, clip.clip_id, frame)
        try:
            run(target, command)
            applied += 1
        except TimelineError:
            refused += 1
        check_invariants(target)

    assert applied > 100 and refused > 20
