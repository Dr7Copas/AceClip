"""Regras do fluxo Music Edits: nome, trecho da música encaixado nas batidas e colocação."""

from fractions import Fraction
from pathlib import Path

import pytest
from tests.unit.application.test_preview import media, project

from app.application.commands.timeline import execute
from app.application.use_cases.music_edits import (
    Excerpt,
    media_at,
    place_song,
    project_name_for,
    snap_excerpt,
)
from app.domain.music import MusicMap
from app.domain.timeline import TimelineError, TrackKind

SONG = MusicMap(60_000, 120.0, tuple(range(400, 60_000, 500)), (-9.0,) * 120, ())


def test_project_name_comes_from_the_song():
    assert project_name_for(Path(r"C:\m\Minha   música.mp3")) == "Minha música - edit"
    assert project_name_for(Path(r"C:\m\   .mp3")) == "Music Edit - edit"


def test_excerpt_snaps_to_beats_and_keeps_a_minimum():
    assert snap_excerpt(Excerpt(0, 60_000), SONG, 60_000) == Excerpt(0, 60_000)  # inteira
    assert snap_excerpt(Excerpt(10_120, 40_000), SONG, 60_000) == Excerpt(9_900, 39_900)
    short = snap_excerpt(Excerpt(10_000, 10_100), SONG, 60_000)
    assert short.end_ms - short.start_ms >= 2000
    assert snap_excerpt(Excerpt(5_000, 99_000), SONG, 60_000).end_ms == 60_000


def test_the_excerpt_goes_to_frame_zero_sound_only():
    song = media("musica.mp4", duration=60)  # música em .mp4: só o som entra
    target = project(song)
    execute(target, place_song(song, Excerpt(9_900, 39_900), target.frame_rate))
    clips = list(target.timeline.clips())
    assert [c.kind for c in clips] == [TrackKind.AUDIO]
    assert clips[0].start == 0 and clips[0].source_in == Fraction(99, 10)
    assert clips[0].duration == 899  # 30 s a 29,97 fps
    assert media_at(target, Path(r"c:\M\MUSICA.mp4")) is song


def test_a_file_with_video_still_needs_the_flag():
    from app.application.commands.timeline import AddAudioAtCursor

    song = media("musica.mp4")
    target = project(song)
    with pytest.raises(TimelineError):
        execute(target, AddAudioAtCursor(song.media_id, 0))


def test_excerpt_near_the_end_moves_the_start_back():
    near = snap_excerpt(Excerpt(59_000, 60_000), SONG, 60_000)
    assert near.end_ms == 60_000 and near.end_ms - near.start_ms >= 2000
    backwards = snap_excerpt(Excerpt(30_000, 10_000), SONG, 60_000)
    assert backwards.end_ms - backwards.start_ms >= 2000
