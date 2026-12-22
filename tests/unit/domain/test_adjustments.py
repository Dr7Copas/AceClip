import random
from dataclasses import replace
from datetime import UTC, datetime
from fractions import Fraction
from itertools import pairwise
from pathlib import Path

import pytest

from app.application.commands.timeline import (
    AddMediaToTimeline,
    DeleteClip,
    MoveClip,
    SetAnimation,
    SetColor,
    SetSpeed,
    SetTransition,
    SplitClip,
    TrimClipEnd,
    TrimClipStart,
    execute,
)
from app.application.use_cases import (
    build_render_plan,
    build_still_plan,
    preview_at,
)
from app.domain.errors import DomainValidationError
from app.domain.export.plan import TransitionSegment
from app.domain.media import (
    AudioStreamInfo,
    MediaFingerprint,
    MediaInfo,
    MediaSource,
    VideoStreamInfo,
    new_media_id,
)
from app.domain.project import AceClipProject, FrameRate, Marker, new_marker_id
from app.domain.timeline import (
    AnimatedValue,
    Clip,
    Direction,
    Interpolation,
    Keyframe,
    Timeline,
    TimelineError,
    Track,
    TrackKind,
    Transition,
    TransitionKind,
    max_duration_frames,
    new_id,
)

T0 = datetime(2026, 12, 14, tzinfo=UTC)
NTSC = FrameRate.NTSC_29_97
FADE = Transition(TransitionKind.FADE, 10)


def media(duration=20, name="a.mp4"):
    return MediaSource(
        new_media_id(),
        Path(rf"C:\m\{name}"),
        MediaFingerprint(1, 1),
        MediaInfo(
            Fraction(duration),
            VideoStreamInfo(0, "hevc", 1920, 1080, variable_frame_rate=True),
            (AudioStreamInfo(1, "aac", 48000, 2),),
        ),
    )


def project(*sources, rate=FrameRate.FPS_30):
    result = AceClipProject.create("P", frame_rate=rate, clock=lambda: T0)
    for source in sources:
        result.add_media(source)
    return result


def add(target, source, **kwargs):
    execute(target, AddMediaToTimeline(source.media_id, **kwargs))


def video(target):
    return next(t for t in target.timeline.tracks if t.kind is TrackKind.VIDEO)


def change_clips(target, track_index, *changes):
    """Aplica ``replace`` nos clipes de uma trilha (como as próximas etapas farão)."""
    tracks = list(target.timeline.tracks)
    clips = list(tracks[track_index].clips)
    for index, values in changes:
        clips[index] = replace(clips[index], **values)
    tracks[track_index] = replace(tracks[track_index], clips=tuple(clips))
    target.set_timeline(Timeline(tuple(tracks)))


def set_speed(target, speed, duration):
    """Acelera o par vídeo+áudio do primeiro clipe."""
    change_clips_all = {"speed": Fraction(speed), "duration": duration}
    tracks = tuple(
        replace(t, clips=tuple(replace(c, **change_clips_all) for c in t.clips))
        for t in target.timeline.tracks
    )
    target.set_timeline(Timeline(tracks))


# --- velocidade ----------------------------------------------------------------------


def test_speed_limits_how_much_fits_and_where_the_source_goes():
    source = media(Fraction("59.464"))
    assert max_duration_frames(source, Fraction(0), NTSC, Fraction(1)) == 1782
    assert max_duration_frames(source, Fraction(0), NTSC, Fraction(2)) == 891
    assert max_duration_frames(source, Fraction(0), NTSC, Fraction(1, 2)) == 3564
    target = project(source, rate=NTSC)
    add(target, source, duration=100)
    set_speed(target, 2, 891)  # o último quadro válido
    with pytest.raises(TimelineError, match="passa do fim"):
        set_speed(target, 2, 892)
    shown = preview_at(target, 100)
    assert shown.seconds_at(100, NTSC) == 2 * Fraction(100 * 1001, 30000)


@pytest.mark.parametrize("speed", [Fraction(1, 2), Fraction(3, 2), Fraction(4)])
def test_split_and_trim_back_keep_the_exact_source_range_with_speed(speed):
    source = media(40)
    target = project(source, rate=NTSC)
    add(target, source, duration=100)
    set_speed(target, speed, 100)
    clip_id = video(target).clips[0].clip_id

    execute(target, SplitClip(clip_id, 40))

    left, right = video(target).clips
    assert right.source_in == left.source_seconds(40, NTSC) == Fraction(40 * 1001, 30000) * speed
    assert (left.speed, right.speed) == (speed, speed)
    execute(target, TrimClipStart(right.clip_id, 60))
    execute(target, TrimClipStart(right.clip_id, 40))
    assert video(target).clips[1].source_in == right.source_in
    execute(target, DeleteClip(right.clip_id))
    execute(target, TrimClipEnd(left.clip_id, 100))
    whole = video(target).clips[0]
    assert (whole.duration, whole.source_in) == (100, 0)


@pytest.mark.parametrize("speed", [Fraction(1, 8), 5, 1.5, -1])
def test_speed_out_of_range(speed):
    with pytest.raises(DomainValidationError):
        Clip(new_id(), new_media_id(), TrackKind.VIDEO, 0, 0, 10, speed=speed)


def test_linked_clips_must_share_the_speed():
    link, media_id = new_id(), new_media_id()
    first = Clip(new_id(), media_id, TrackKind.VIDEO, 0, 0, 10, 0, link, speed=2)
    second = Clip(new_id(), media_id, TrackKind.AUDIO, 1, 0, 10, 0, link)
    with pytest.raises(TimelineError, match="alinhados"):
        Timeline(
            (
                Track(new_id(), TrackKind.VIDEO, (first,)),
                Track(new_id(), TrackKind.AUDIO, (second,)),
            )
        )


# --- ajustes ----------------------------------------------------------------------------


def clip(kind=TrackKind.VIDEO, **values):
    return Clip(new_id(), new_media_id(), kind, 0, 0, 30, **values)


@pytest.mark.parametrize(
    "values",
    [
        {"brightness": AnimatedValue(101)},
        {"contrast": AnimatedValue(0, (Keyframe(1, -101),))},
        {"volume": AnimatedValue(50)},  # volume em vídeo
        {"fade_in": 20, "fade_out": 11},
        {"fade_in": -1},
        {"transition_out": "fade"},
    ],
)
def test_invalid_video_adjustments(values):
    with pytest.raises(DomainValidationError):
        clip(**values)


@pytest.mark.parametrize(
    "values",
    [
        {"volume": AnimatedValue(201)},
        {"saturation": AnimatedValue(1)},
        {"transition_out": FADE},
    ],
)
def test_invalid_audio_adjustments(values):
    with pytest.raises(DomainValidationError):
        clip(TrackKind.AUDIO, **values)


def test_keyframes_must_be_ordered_and_unique():
    AnimatedValue(0, (Keyframe(1, 0), Keyframe(2, 5)))
    for times in ((2, 1), (1, 1)):
        with pytest.raises(DomainValidationError):
            AnimatedValue(0, tuple(Keyframe(t, 0) for t in times))
    with pytest.raises(DomainValidationError):
        Keyframe(1.5, 0)


def test_default_values_compare_equal():
    assert clip().brightness == AnimatedValue(0) and clip().volume == AnimatedValue(100)


def test_trim_shortens_fades_and_split_shares_them():
    source = media()
    target = project(source)
    add(target, source, duration=100)
    change_clips(target, 0, (0, {"fade_in": 20, "fade_out": 30}))
    clip_id = video(target).clips[0].clip_id

    execute(target, SplitClip(clip_id, 50))
    left, right = video(target).clips
    assert (left.fade_in, left.fade_out, right.fade_in, right.fade_out) == (20, 0, 0, 30)

    execute(target, TrimClipEnd(left.clip_id, 10))
    assert video(target).clips[0].fade_in == 10


# --- transições -----------------------------------------------------------------------


def two_touching(source_in=Fraction(1)):
    """Dois clipes de 30 quadros encostados, com sobra de ambos os lados."""
    source = media()
    target = project(source)
    add(target, source, start=0, duration=30, source_in=source_in)
    add(target, source, start=30, duration=30, source_in=source_in + 5)
    return target, source


def with_transition(target, transition=FADE):
    change_clips(target, 0, (0, {"transition_out": transition}))
    return video(target).clips


def test_transition_needs_touching_clips_and_handles():
    target, _ = two_touching()
    assert with_transition(target)[0].transition_out == FADE

    source = media()
    target = project(source)
    add(target, source, start=0, duration=30, source_in=Fraction(1))
    add(target, source, start=30, duration=30, source_in=Fraction(0))  # sem sobra antes
    with pytest.raises(TimelineError, match="começo do segundo"):
        with_transition(target)

    source = media(2)  # o primeiro clipe vai até o fim do arquivo
    target = project(source)
    add(target, source, start=0, duration=30, source_in=Fraction(1))
    add(target, source, start=30, duration=30, source_in=Fraction(1, 2))
    with pytest.raises(TimelineError, match="fim do primeiro"):
        with_transition(target)


def test_transition_kinds_and_handle_split():
    odd = Transition(TransitionKind.SLIDE, 7, Direction.DOWN)
    assert (odd.after_left, odd.before_right) == (4, 3)
    for bad in ({"duration": 0}, {"duration": True}, {"kind": "fade"}, {"direction": "up"}):
        with pytest.raises(DomainValidationError):
            Transition(**{"kind": TransitionKind.FADE, "duration": 5, **bad})


@pytest.mark.parametrize("edit", ["move_right", "move_left", "delete", "trim_end", "trim_start"])
def test_edits_that_break_the_cut_drop_the_transition(edit):
    target, _ = two_touching()
    left, right = with_transition(target)
    command = {
        "move_right": MoveClip(right.clip_id, 40),
        "move_left": MoveClip(left.clip_id, 100),
        "delete": DeleteClip(right.clip_id),
        "trim_end": TrimClipEnd(left.clip_id, 20),
        "trim_start": TrimClipStart(right.clip_id, 40),
    }[edit]

    execute(target, command)

    assert all(c.transition_out is None for c in target.timeline.clips())


def test_split_moves_the_transition_to_the_second_half():
    target, _ = two_touching()
    left, _ = with_transition(target)

    execute(target, SplitClip(left.clip_id, 10))

    first, second, _ = video(target).clips
    assert first.transition_out is None and second.transition_out == FADE


def test_split_too_close_to_the_cut_drops_it():
    target, _ = two_touching()
    left, _ = with_transition(target)

    execute(target, SplitClip(left.clip_id, 28))  # sobram 2 quadros para 5

    assert all(c.transition_out is None for c in target.timeline.clips())


def test_a_file_like_state_with_a_bad_transition_is_refused():
    lonely = Clip(new_id(), new_media_id(), TrackKind.VIDEO, 0, 0, 30, transition_out=FADE)
    with pytest.raises(TimelineError, match="não a comporta"):
        Track(new_id(), TrackKind.VIDEO, (lonely,))


# --- trilhas ----------------------------------------------------------------------------


def locked_project():
    source = media()
    target = project(source)
    add(target, source, duration=30)
    tracks = list(target.timeline.tracks)
    tracks[1] = replace(tracks[1], locked=True)  # só o áudio
    target.set_timeline(Timeline(tuple(tracks)))
    return target, source


@pytest.mark.parametrize(
    "make",
    [
        lambda c: DeleteClip(c),
        lambda c: MoveClip(c, 50),
        lambda c: SplitClip(c, 10),
        lambda c: TrimClipStart(c, 5),
        lambda c: TrimClipEnd(c, 10),
    ],
)
def test_locked_track_protects_the_linked_group(make):
    target, _ = locked_project()
    before = target.timeline
    with pytest.raises(TimelineError, match="travada"):
        execute(target, make(video(target).clips[0].clip_id))
    assert target.timeline is before


def test_add_skips_locked_tracks():
    target, source = locked_project()

    add(target, source, duration=30)

    kinds = [t.kind for t in target.timeline.tracks]
    assert kinds == [TrackKind.VIDEO, TrackKind.AUDIO, TrackKind.AUDIO]
    assert len(target.timeline.tracks[2].clips) == 1


def test_flags_match_the_track_kind():
    for kind, flags in ((TrackKind.VIDEO, {"muted": True}), (TrackKind.AUDIO, {"hidden": True})):
        with pytest.raises(TimelineError):
            Track(new_id(), kind, **flags)


def test_hidden_and_muted_tracks_are_left_out_of_preview_and_export():
    source = media()
    target = project(source)
    add(target, source, duration=30)
    video_track, audio_track = target.timeline.tracks
    target.set_timeline(
        Timeline((replace(video_track, hidden=True), replace(audio_track, muted=True)))
    )

    assert preview_at(target, 5) is None
    plan = build_render_plan(target)
    assert plan.audio == () and plan.video[0].media is None


# --- exportação ainda não aplica os ajustes --------------------------------------------


class Engine:
    def render(self, *args):
        raise AssertionError("não deveria renderizar")


def test_transitions_now_export_as_a_window_between_the_clips():
    target, _ = two_touching()
    with_transition(target, Transition(TransitionKind.WIPE, 10, Direction.UP))

    plan = build_render_plan(target)

    first, window, last = plan.video
    assert (first.frames, window.frames, last.frames) == (25, 10, 25)
    assert sum(s.frames for s in plan.video) == plan.total_frames
    assert (window.kind, window.direction) == ("wipe", "up")
    assert (window.left.offset, window.right.offset) == (25, -5)
    assert window.left.source_start == 1 + Fraction(25, 30)
    assert window.right.source_start == 6 - Fraction(5, 30)


# --- marcadores ---------------------------------------------------------------------------


def test_markers_are_sorted_validated_and_undoable():
    target = project()
    later, sooner = Marker(new_marker_id(), 90, "b"), Marker(new_marker_id(), 10, " Ação ")
    target.add_marker(later)
    before = target.state()

    target.add_marker(sooner)

    assert [m.label for m in target.markers] == ["Ação", "b"]
    target.restore(before)
    assert target.markers == (later,)
    with pytest.raises(DomainValidationError, match="repetidos"):
        target.add_marker(later)
    with pytest.raises(DomainValidationError, match="não encontrado"):
        target.remove_marker(sooner.marker_id)
    with pytest.raises(DomainValidationError, match="marcadores"):
        target.change_frame_rate(FrameRate.FPS_60)
    target.remove_marker(later.marker_id)
    assert target.markers == ()


@pytest.mark.parametrize(
    "values",
    [
        {"frame": -1},
        {"label": "a" * 61},
        {"label": "a\nb"},
        {"color": "vermelho"},
        {"marker_id": "x"},
    ],
)
def test_invalid_marker(values):
    with pytest.raises(DomainValidationError):
        Marker(**{"marker_id": new_marker_id(), "frame": 0, "label": "", **values})


# --- edições aleatórias com velocidade, transições e trilha travada ---------------------


def check(target):
    for track in target.timeline.tracks:
        for left, right in pairwise(track.clips):
            assert left.end <= right.start
        for index, c in enumerate(track.clips):
            end = c.source_in + c.source_seconds(c.duration, target.frame_rate)
            incoming = track.clips[index - 1].transition_out if index else None
            used = incoming.after_left if incoming else 0
            used += c.transition_out.before_right if c.transition_out else 0
            assert used <= c.duration, "transições cruzadas"
            assert c.source_in >= 0 and end <= target.media_by_id[c.media_id].info.duration
            if c.transition_out:
                after = track.clips[index + 1]
                assert after.start == c.end
    groups = {}
    for c in target.timeline.clips():
        if c.link_id:
            groups.setdefault(c.link_id, set()).add((c.start, c.duration, c.source_in, c.speed))
    assert all(len(shapes) == 1 for shapes in groups.values())


def test_random_edits_with_speed_and_transitions_keep_the_rules():
    """Inclui trilha travada e transições de duração par e ímpar."""
    rng = random.Random(77)
    sources = [media(30), media(25, "b.mp4")]
    target = project(*sources, rate=NTSC)
    frozen = Clip(new_id(), sources[0].media_id, TrackKind.VIDEO, 0, 0, 60)
    target.set_timeline(Timeline((Track(new_id(), TrackKind.VIDEO, (frozen,), locked=True),)))
    applied = refused = transitions = 0

    for _ in range(700):
        clips = list(target.timeline.clips())
        choice = rng.choice(
            ["add", "move", "trim_start", "trim_end", "split", "delete", "speed", "transition"]
        )
        try:
            if choice == "add" or not clips:
                add(
                    target,
                    rng.choice(sources),
                    start=rng.choice([None, rng.randrange(0, 900)]),
                    source_in=Fraction(rng.randrange(30, 150), 30),
                    duration=rng.randrange(1, 120),
                )
            elif choice in ("speed", "transition"):
                group = target.timeline.group(rng.choice(clips).clip_id)
                ids = {c.clip_id for c in group}
                speed = rng.choice([Fraction(1, 2), Fraction(3, 2), Fraction(1)])
                tracks = []
                for track in target.timeline.tracks:
                    if track.locked:  # os comandos de propriedades terão de respeitar a trava
                        tracks.append(track)
                        continue
                    changed = []
                    for c in track.clips:
                        if choice == "speed" and c.clip_id in ids:
                            c = replace(c, speed=speed)
                        if choice == "transition" and c.clip_id in ids and c.kind == "video":
                            d = rng.choice([1, 4, 5, 6, 9])  # pares e ímpares
                            c = replace(c, transition_out=Transition(TransitionKind.FADE, d))
                        changed.append(c)
                    tracks.append(replace(track, clips=tuple(changed)))
                target.set_timeline(Timeline(tuple(tracks)))
            else:
                clip_id, frame = rng.choice(clips).clip_id, rng.randrange(-50, 1200)
                execute(target, {
                    "move": MoveClip(clip_id, max(0, frame)),
                    "trim_start": TrimClipStart(clip_id, frame),
                    "trim_end": TrimClipEnd(clip_id, frame),
                    "split": SplitClip(clip_id, frame),
                    "delete": DeleteClip(clip_id),
                }[choice])  # fmt: skip
            applied += 1
        except TimelineError:
            refused += 1
        check(target)
        assert target.timeline.tracks[0].clips == (frozen,)  # a trilha travada nunca muda
        transitions += any(c.transition_out for c in target.timeline.clips())

    assert applied > 150 and refused > 30 and transitions > 20


def chain(first, middle_frames, second):
    """Três clipes encostados; o do meio tem ``middle_frames`` e duas transições."""
    media_id = new_media_id()

    def piece(start, duration, transition=None):
        return Clip(
            new_id(), media_id, TrackKind.VIDEO, 0, start, duration, transition_out=transition
        )

    return (
        piece(0, 30, Transition(TransitionKind.FADE, first)),
        piece(30, middle_frames, Transition(TransitionKind.FADE, second)),
        piece(30 + middle_frames, 30),
    )


def test_two_transitions_must_not_overlap_inside_the_middle_clip():
    # d=5 entra 3 quadros no clipe do meio; d=4 ocupa os 2 últimos: 5 > 4
    with pytest.raises(TimelineError, match="não a comporta"):
        Track(new_id(), TrackKind.VIDEO, chain(5, 4, 4))
    # d=4 entra 2 quadros; d=5 ocupa os 2 últimos: cabe exatamente
    Track(new_id(), TrackKind.VIDEO, chain(4, 4, 5))


# --- comando de velocidade ------------------------------------------------------------


def speed_of(target, value, index=0):
    execute(target, SetSpeed(video(target).clips[index].clip_id, Fraction(value)))
    return video(target).clips[index]


def test_speed_keeps_the_source_range_and_changes_the_duration():
    source = media(20)
    target = project(source)
    add(target, source, duration=120, source_in=Fraction(2))

    fast = speed_of(target, 2)
    assert (fast.duration, fast.source_in) == (60, 2)
    assert [c.speed for c in target.timeline.clips()] == [2, 2]  # áudio vinculado junto
    slow = speed_of(target, "1/2")
    assert slow.duration == 240
    assert speed_of(target, 1).duration == 120


def test_slowing_down_is_limited_by_the_next_clip_and_the_media():
    source = media(10)
    target = project(source)
    add(target, source, duration=60)
    add(target, source, start=90, duration=60, source_in=Fraction(8))

    assert speed_of(target, "1/2").duration == 90  # encosta no próximo
    assert speed_of(target, "1/4", index=1).duration == 240  # fim do arquivo: 2 s a 0,25x


def test_speed_drops_transitions_and_shortens_fades():
    target, _ = two_touching()
    with_transition(target)
    change_clips(target, 0, (1, {"fade_in": 10, "fade_out": 10}))

    faster = speed_of(target, 4, index=1)

    assert faster.duration == 8 and faster.fade_in + faster.fade_out <= 8
    assert all(c.transition_out is None for c in target.timeline.clips())


def test_speed_respects_lock_and_no_change_is_free():
    target, _ = locked_project()
    with pytest.raises(TimelineError, match="travada"):
        speed_of(target, 2)
    source = media()
    free = project(source)
    add(free, source, duration=30)
    before = free.timeline
    speed_of(free, 1)
    assert free.timeline is before


def test_too_fast_for_a_tiny_clip():
    source = media()
    target = project(source)
    add(target, source, duration=1)
    with pytest.raises(TimelineError, match="menor que um quadro"):
        speed_of(target, 4)


def test_plan_carries_speed_and_source_positions():
    source = media()
    target = project(source)
    add(target, source, duration=60, source_in=Fraction(1))
    speed_of(target, 2)

    plan = build_render_plan(target)

    (segment,), (piece,) = plan.video, plan.audio
    assert (segment.frames, segment.speed, segment.source_start) == (30, 2, 1)
    assert (piece.duration, piece.speed) == (1, 2)


# --- comando de cor e quadro do preview ---------------------------------------------------


def test_set_color_changes_only_video_even_from_the_audio_clip():
    source = media()
    target = project(source)
    add(target, source, duration=30)
    audio = next(c for c in target.timeline.clips() if c.kind is TrackKind.AUDIO)

    execute(target, SetColor(audio.clip_id, 30, -20, 100))

    clip_ = video(target).clips[0]
    values = (clip_.brightness.base, clip_.contrast.base, clip_.saturation.base)
    assert values == (30, -20, 100)
    assert all(
        c.brightness == AnimatedValue(0) for c in target.timeline.clips() if c.kind == "audio"
    )
    with pytest.raises(DomainValidationError):
        execute(target, SetColor(audio.clip_id, 101, 0, 0))


def test_set_color_refuses_locked_and_replaces_animation():
    source = media()
    target = project(source)
    add(target, source, duration=30)
    change_clips(target, 0, (0, {"brightness": AnimatedValue(0, (Keyframe(0, 5),))}))
    execute(target, SetColor(video(target).clips[0].clip_id, 1, 1, 1))  # redefinir: fixa
    assert video(target).clips[0].brightness == AnimatedValue(1)
    locked = project(source)
    add(locked, source, duration=30)
    tracks = list(locked.timeline.tracks)
    tracks[0] = replace(tracks[0], locked=True)
    locked.set_timeline(Timeline(tuple(tracks)))
    with pytest.raises(TimelineError, match="travada"):
        execute(locked, SetColor(video(locked).clips[0].clip_id, 1, 1, 1))


def test_still_plan_only_when_the_player_cannot_show_the_frame():
    source = media()
    target = project(source)
    assert build_still_plan(target, 0) is None
    add(target, source, duration=60, source_in=Fraction(2))
    assert build_still_plan(target, 10) is None

    change_clips(target, 0, (0, {"fade_in": 10, "fade_out": 10}))
    assert build_still_plan(target, 30) is None  # fora dos fades
    for frame in (0, 9, 50, 59):
        assert build_still_plan(target, frame) is not None

    change_clips(target, 0, (0, {"saturation": AnimatedValue(-100)}))
    plan = build_still_plan(target, 30)
    (segment,) = plan.video
    assert (plan.total_frames, segment.frames, segment.saturation) == (1, 1, -100)
    assert (segment.source_start, segment.offset) == (3, 30)


# --- comando de transição e plano --------------------------------------------------------


def transition_on(target, transition, index=0):
    execute(target, SetTransition(video(target).clips[index].clip_id, transition))
    return video(target).clips[index].transition_out


def test_set_transition_from_the_audio_clip_and_remove():
    target, _ = two_touching()
    audio = next(c for c in target.timeline.clips() if c.kind is TrackKind.AUDIO)

    execute(target, SetTransition(audio.clip_id, FADE))
    assert video(target).clips[0].transition_out == FADE
    assert transition_on(target, None) is None


@pytest.mark.parametrize(
    ("transition", "message"),
    [
        (Transition(TransitionKind.FADE, 70), "longa demais"),
    ],
)
def test_set_transition_refuses_what_does_not_fit(transition, message):
    target, _ = two_touching()
    with pytest.raises(TimelineError, match=message):
        transition_on(target, transition)


def test_set_transition_needs_a_following_clip_and_explains_missing_handles():
    source = media()
    target = project(source)
    add(target, source, duration=30)
    with pytest.raises(TimelineError, match="Encoste outro clipe"):
        transition_on(target, FADE)

    add(target, source, start=30, duration=30, source_in=Fraction(0))
    with pytest.raises(TimelineError, match=r"apare o começo do segundo em 5 quadro"):
        transition_on(target, FADE)


def test_two_whole_recordings_report_both_sides_at_once():
    first, second = media(1, "a.mp4"), media(1, "b.mp4")
    target = project(first, second)
    add(target, first)  # o arquivo inteiro: sem sobra no fim
    add(target, second)  # sem sobra no começo

    with pytest.raises(TimelineError) as error:
        transition_on(target, FADE)

    message = str(error.value)
    assert "fim do primeiro em 5 quadro" in message
    assert "começo do segundo em 5 quadro" in message
    assert "encoste-os de novo" in message


def test_covered_cut_has_no_transition_in_the_plan():
    target, source = two_touching()
    with_transition(target)
    extra = Track(new_id(), TrackKind.VIDEO)
    target.set_timeline(Timeline((*target.timeline.tracks, extra)))
    top = Clip(new_id(), source.media_id, TrackKind.VIDEO, 0, 27, 6, Fraction(10))
    tracks = list(target.timeline.tracks)
    tracks[-1] = replace(extra, clips=(top,))
    target.set_timeline(Timeline(tuple(tracks)))

    plan = build_render_plan(target)

    assert not any(isinstance(s, TransitionSegment) for s in plan.video)
    assert sum(s.frames for s in plan.video) == plan.total_frames


def test_still_inside_a_transition_picks_the_frame_of_the_window():
    target, _ = two_touching()
    with_transition(target)

    still = build_still_plan(target, 28)

    (window,) = still.video
    assert isinstance(window, TransitionSegment)
    assert (still.total_frames, still.still_index) == (10, 3)
    assert build_still_plan(target, 10) is None


# --- keyframes ------------------------------------------------------------------------------


def ramp(*points, hold=()):
    return AnimatedValue(
        0,
        tuple(
            Keyframe(Fraction(t), v, Interpolation.HOLD if t in hold else Interpolation.LINEAR)
            for t, v in points
        ),
    )


def test_value_at_follows_the_documented_rules():
    value = ramp((1, 10), (3, 50), (4, -20), hold=(3,))
    assert value.value_at(Fraction(0)) == 10  # antes do primeiro
    assert value.value_at(Fraction(2)) == 30  # linear no meio
    assert value.value_at(Fraction(7, 2)) == 50  # hold segura até o próximo
    assert value.value_at(Fraction(4)) == -20
    assert value.value_at(Fraction(9)) == -20  # depois do último
    assert AnimatedValue(7).value_at(Fraction(5)) == 7


def test_add_replace_and_remove_keyframes():
    value = AnimatedValue(40).with_keyframe(Fraction(2), 10).with_keyframe(Fraction(1), 0)
    assert [(k.time, k.value) for k in value.keyframes] == [(1, 0), (2, 10)]
    held = AnimatedValue(0, (Keyframe(Fraction(1), 5, Interpolation.HOLD),))
    assert held.with_keyframe(Fraction(1), 9).keyframes[0].interpolation is Interpolation.HOLD
    single = value.without_keyframe(Fraction(1))
    assert single.keyframes == (Keyframe(Fraction(2), 10),)
    assert single.without_keyframe(Fraction(2)) == AnimatedValue(10)  # sem saltos
    assert value.without_keyframe(Fraction(9)) is value


def test_set_animation_targets_audio_or_video_and_respects_rules():
    source = media()
    target = project(source)
    add(target, source, duration=30)
    video_id = video(target).clips[0].clip_id
    animated = ramp((0, 0), (1, 100))

    execute(target, SetAnimation(video_id, "brightness", animated))
    execute(target, SetAnimation(video_id, "volume", ramp((0, 0), (1, 150))))

    video_clip, audio_clip = (t.clips[0] for t in target.timeline.tracks)
    assert video_clip.brightness == animated
    assert audio_clip.volume.keyframes[-1].value == 150
    with pytest.raises(DomainValidationError):
        execute(target, SetAnimation(video_id, "brightness", ramp((0, 101))))
    with pytest.raises(TimelineError, match="não se anima"):
        execute(target, SetAnimation(video_id, "speed", animated))


def test_trimming_hides_a_keyframe_and_trimming_back_restores_it():
    source = media()
    target = project(source)
    add(target, source, duration=90)
    clip_id = video(target).clips[0].clip_id
    animated = ramp((Fraction(1, 2), 0), (2, 100))
    execute(target, SetAnimation(clip_id, "brightness", animated))

    execute(target, TrimClipStart(clip_id, 30))  # o primeiro keyframe sai da vista
    execute(target, TrimClipStart(clip_id, 0))

    assert video(target).clips[0].brightness == animated


def test_plan_carries_keyframes_and_still_plan_sees_animation():
    source = media()
    target = project(source)
    add(target, source, duration=30)
    clip_id = video(target).clips[0].clip_id
    execute(target, SetAnimation(clip_id, "saturation", ramp((0, 0), (1, 0))))

    (segment,) = build_render_plan(target).video
    assert segment.saturation_keys == video(target).clips[0].saturation.keyframes
    assert build_still_plan(target, 10) is not None


def test_within_keeps_only_the_keyframes_that_matter():
    keys = tuple(Keyframe(Fraction(i), i % 3 * 10) for i in range(10))
    value = AnimatedValue(5, keys)
    part = value.within(Fraction(7, 2), Fraction(6))
    assert [k.time for k in part.keyframes] == [3, 4, 5, 6] and part.base == 5
    for start, end in ((Fraction(-3), Fraction(-1)), (Fraction(20), Fraction(30)),
                       (Fraction(0), Fraction(9)), (Fraction(4), Fraction(4)),
                       (Fraction(1, 3), Fraction(2, 3))):  # fmt: skip
        part = value.within(start, end)
        for step in range(5):
            time = start + (end - start) * step / 4
            assert part.value_at(time) == value.value_at(time)
    assert AnimatedValue(5).within(Fraction(0), Fraction(1)) == AnimatedValue(5)
