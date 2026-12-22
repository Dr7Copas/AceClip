"""Música e voz no projeto: quais clipes mudam, o que é preservado e o que é recusado."""

from dataclasses import replace
from fractions import Fraction

import pytest
from tests.unit.domain.test_timeline import media, project, run

from app.application.commands.timeline import (
    AddAudioAtCursor,
    AddMediaToTimeline,
    SetAnimation,
    SetSpeed,
    SetTrackFlags,
    SetVolume,
)
from app.application.use_cases.silence_cut import plan_range_cut
from app.application.use_cases.voice_mix import (
    MixSettings,
    TrackRole,
    mix_tracks,
    plan_voice_mix,
    without_animation,
)
from app.domain.timeline import AnimatedValue, TimelineError
from app.domain.voice import DuckSettings

DUCK = DuckSettings(amount_db=20, down_ms=200, up_ms=400, pause_ms=1000)
LOUD, SOFT, QUIET = 150, 100, 5  # cerca de -20 dB, -29 dB e silêncio


def levels(*parts):
    return b"".join(bytes([value]) * round(seconds * 100) for seconds, value in parts)


@pytest.fixture
def setup():
    """Gravação de 10 s (jogo e microfone) com música de 10 s; fala de 4 a 6 s."""
    source, song = media(10, audio_tracks=2), media(10, video=False, name="musica.mp3")
    target = project(source, song)
    run(target, AddMediaToTimeline(source.media_id, start=0))
    run(target, AddAudioAtCursor(song.media_id, 0))
    data = {(source.media_id, 2): levels((4, QUIET), (2, LOUD), (4, QUIET))}
    return target, data


def roles(target):
    return {track.track_id: track.role for track in mix_tracks(target)}


def music(target):
    return target.timeline.tracks[-1].clips[0]


def apply(target, mix):
    target.set_timeline(mix.timeline)
    return mix


def test_suggested_roles(setup):
    target, _ = setup
    tracks = mix_tracks(target)
    assert [(t.name, t.role) for t in tracks] == [
        ("A1", TrackRole.NONE), ("A2", TrackRole.VOICE), ("A3", TrackRole.LOWER),
    ]  # fmt: skip
    assert tracks[2].detail == "musica.mp3"


def test_music_goes_down_on_whole_frames_and_nothing_else_changes(setup):
    target, data = setup
    run(target, SetVolume(music(target).clip_id, 80))
    before = target.timeline
    mix = apply(target, plan_voice_mix(target, data, MixSettings(roles(target), duck=DUCK)))
    assert mix.lowered == ((120, 180),) and mix.lowered_clips == 1
    volume = music(target).volume
    assert volume.base == 80  # o volume do usuário é o ponto de partida
    assert [(k.time * 30, k.value) for k in volume.keyframes] == [
        (114, 80), (120, 8), (180, 8), (192, 80),
    ]  # fmt: skip
    assert target.timeline.tracks[:-1] == before.tracks[:-1]


def test_applying_again_needs_permission_and_does_not_lower_twice(setup):
    target, data = setup
    settings = MixSettings(roles(target), duck=DUCK)
    apply(target, plan_voice_mix(target, data, settings))
    first = target.timeline
    again = plan_voice_mix(target, data, settings)
    assert again.skipped == 1 and again.timeline == first
    assert plan_voice_mix(target, data, replace(settings, replace_animated=True)).timeline == first
    back = apply(target, without_animation(target, roles(target)))
    assert back.leveled_clips == 1 and music(target).volume == AnimatedValue(100)


def test_replacing_brings_back_a_clip_that_no_longer_has_speech(setup):
    target, data = setup
    run(target, SetAnimation(music(target).clip_id, "volume",
                             AnimatedValue(90).with_keyframe(Fraction(1), 10)))  # fmt: skip
    silent = {key: levels((10, QUIET)) for key in data}
    settings = MixSettings(roles(target), duck=DUCK, replace_animated=True)
    apply(target, plan_voice_mix(target, silent, settings))
    assert music(target).volume == AnimatedValue(90)


def test_speed_of_the_voice_and_of_the_music(setup):
    target, data = setup
    run(target, SetSpeed(target.timeline.tracks[0].clips[0].clip_id, Fraction(2)))
    run(target, SetSpeed(music(target).clip_id, Fraction(2)))
    mix = apply(target, plan_voice_mix(target, data, MixSettings(roles(target), duck=DUCK)))
    assert mix.lowered == ((60, 90),)  # a fala ficou de 2 a 3 s
    clip = music(target)
    frames = [clip.frame_at(k.time, target.frame_rate) for k in clip.volume.keyframes]
    assert frames == [54, 60, 90, 102]


def test_locked_music_is_refused_but_a_locked_voice_is_only_read(setup):
    target, data = setup
    settings = MixSettings(roles(target), duck=DUCK)
    run(target, SetTrackFlags(target.timeline.tracks[2].track_id, locked=True))
    assert plan_voice_mix(target, data, settings).lowered_clips == 1
    run(target, SetTrackFlags(target.timeline.tracks[3].track_id, locked=True))
    with pytest.raises(TimelineError, match="A3 está travada"):
        plan_voice_mix(target, data, settings)


def test_leveling_brings_phrases_together_and_reports_the_limit(setup):
    target, data = setup
    (key,) = data
    data = {key: levels((2, LOUD), (1, QUIET), (2, LOUD), (1, QUIET), (2, SOFT), (2, QUIET))}
    settings = MixSettings(roles(target), duck=None, level=True)
    mix = plan_voice_mix(target, data, settings)
    assert (mix.phrases, mix.target_db, mix.limited) == (3, -20, 1)  # -29 dB pede mais de 200%
    assert mix.level_range == pytest.approx((-29.2, -19.8), abs=0.2)
    voice = mix.timeline.tracks[2].clips[0].volume
    assert voice.value_at(Fraction(1)) == pytest.approx(98, abs=2)
    assert voice.value_at(Fraction(7)) == 200
    assert mix.timeline.tracks[1] == target.timeline.tracks[1]  # o jogo não muda
    lower = plan_voice_mix(target, data, replace(settings, target_db=-26))
    assert lower.limited == 0 and lower.target_db == -26


def test_leveling_counts_the_volume_the_user_chose(setup):
    target, data = setup
    run(target, SetVolume(target.timeline.tracks[2].clips[0].clip_id, 50))
    mix = plan_voice_mix(target, data, MixSettings(roles(target), duck=None, level=True))
    assert mix.target_db == -26  # -20 dB com 50% de volume
    assert mix.timeline.tracks[2].clips[0].volume.value_at(Fraction(5)) == pytest.approx(50, abs=3)


def test_after_a_cut_the_music_is_redone_in_the_new_place(setup):
    target, data = setup
    settings = MixSettings(roles(target), duck=DUCK, replace_animated=True)
    apply(target, plan_voice_mix(target, data, settings))
    voice = [track_id for track_id, role in roles(target).items() if role is TrackRole.VOICE]
    target.restore(plan_range_cut(target, [(0, 60)], voice).applied_to(target.state()))

    def lowest(clip):
        return [clip.frame_at(k.time, target.frame_rate) for k in clip.volume.keyframes
                if k.value == 10]  # fmt: skip

    assert lowest(music(target)) == [120, 180]  # a música não foi cortada: ficou atrasada
    mix = apply(target, plan_voice_mix(target, data, settings))
    assert mix.lowered == ((60, 120),) and lowest(music(target)) == [60, 120]
