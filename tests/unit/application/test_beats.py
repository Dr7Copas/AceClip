"""Batidas na timeline: do tempo do arquivo para quadros, por clipe (corte e velocidade)."""

import uuid
from dataclasses import replace
from fractions import Fraction

import pytest
from tests.unit.application.test_preview import add, media, project

from app.application.commands.timeline import AddAudioAtCursor, SplitClip, execute
from app.application.use_cases.beats import (
    SongBeats,
    all_beats,
    beats_in_clip,
    clip_beats,
    song_options,
)
from app.domain.errors import DomainValidationError
from app.domain.music import BeatCorrection, MusicMap
from app.domain.project import FrameRate
from app.domain.timeline import Clip, TrackKind

FPS30 = FrameRate.FPS_30


def clip(start=0, duration=300, source_in=Fraction(0), speed=Fraction(1)):
    return Clip(
        str(uuid.uuid4()), str(uuid.uuid4()), TrackKind.AUDIO, 1, start, duration, source_in,
        speed=speed,
    )  # fmt: skip


def test_beats_follow_position_trim_and_speed():
    beats = (0, 500, 1000, 1500, 2000, 2500)
    assert beats_in_clip(beats, clip(start=30, duration=60), FPS30) == (30, 45, 60, 75)
    trimmed = clip(start=30, duration=30, source_in=Fraction(1))  # usa 1 s a 2 s
    assert beats_in_clip(beats, trimmed, FPS30) == (30, 45)
    fast = clip(start=0, duration=30, source_in=Fraction(1, 2), speed=Fraction(3, 2))
    # 0,5 s a 2 s do arquivo em 1 s de timeline: batidas a cada 10 quadros
    assert beats_in_clip(beats, fast, FPS30) == (0, 10, 20)


def with_song():
    video, song = media("jogo.mp4", duration=20), media("musica.mp3", video=False, duration=4)
    target = project(video, song)
    add(target, video)
    execute(target, AddAudioAtCursor(song.media_id, 0))
    stream = song.info.audio[0].index
    return target, song, SongBeats(stream, MusicMap(4000, 120.0, (0, 500, 1000, 1500, 2000)))


def test_split_song_maps_each_piece_and_corrections_apply():
    target, song, beats = with_song()
    whole = next(c for c in target.timeline.clips() if c.media_id == song.media_id)
    execute(target, SplitClip(whole.clip_id, 40))
    songs = {song.media_id: beats}
    found = clip_beats(target, songs)
    assert sorted(found.values()) == [(0, 15, 30), (45, 60)]  # 29,97 fps
    assert all_beats(found) == (0, 15, 30, 45, 60)
    fixed = BeatCorrection(song.media_id, bpm_milli=60_000, anchor_ms=0)
    trying = clip_beats(target, songs, fixed)  # prévia, sem mudar o projeto
    assert sorted(trying.values()) == [(0, 30), (60, 90)] and target.beat_corrections == ()
    target.restore(replace(target.state(), beat_corrections=(fixed,)))
    assert clip_beats(target, songs) == trying
    assert clip_beats(target, {}) == {}  # nada aparece sem pedir


def test_one_beat_in_every_few_is_counted_in_the_song_not_in_frames():
    target, song, beats = with_song()
    whole = next(c for c in target.timeline.clips() if c.media_id == song.media_id)
    execute(target, SplitClip(whole.clip_id, 20))
    second = clip_beats(target, {song.media_id: replace(beats, every=2, first=2)})
    assert all_beats(second) == (15, 45)
    for wrong in ({"every": 3}, {"first": 2}, {"first": 0}):
        with pytest.raises(DomainValidationError):
            replace(beats, **wrong)


def test_loose_music_comes_before_the_sound_of_recordings():
    target, song, beats = with_song()
    options = song_options(target)
    assert options[0].media_id == song.media_id and options[0].name.startswith("musica.mp3")
    assert len(options) == 1 + len(target.media[0].info.audio)
    other = replace(beats, stream_index=beats.stream_index + 9)
    assert clip_beats(target, {song.media_id: other}) == {}
