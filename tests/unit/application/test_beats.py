"""Batidas na timeline: do tempo do arquivo para quadros, por clipe (corte e velocidade)."""

import uuid
from fractions import Fraction

from tests.unit.application.test_preview import add, media, project

from app.application.commands.timeline import AddAudioAtCursor, SetTrackFlags, SplitClip, execute
from app.application.use_cases import beats_in_clip, clip_beats, preview_sources_at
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


def test_split_song_maps_each_piece_and_corrections_apply():
    video, song = media("jogo.mp4", duration=20), media("musica.mp3", video=False, duration=4)
    target = project(video, song)
    add(target, video)
    execute(target, AddAudioAtCursor(song.media_id, 0))
    music = MusicMap(4000, 120.0, (0, 500, 1000, 1500, 2000), (0.0,) * 5, ())
    whole = next(c for c in target.timeline.clips() if c.media_id == song.media_id)
    execute(target, SplitClip(whole.clip_id, 40))
    beats = clip_beats(target, {song.media_id: music})
    assert sorted(beats.values()) == [(0, 15, 30), (45, 60)]  # 29,97 fps
    target.set_beat_correction(BeatCorrection(song.media_id, bpm_milli=60_000, anchor_ms=0))
    fixed = clip_beats(target, {})  # andamento fixo: sem mapa
    assert sorted(fixed.values()) == [(0, 30), (60, 90)]
    assert clip_beats(project(song), {}) == {}


def test_muted_music_stays_silent_in_a_video_gap():
    video, song = media("jogo.mp4", duration=2), media("musica.mp3", video=False, duration=8)
    target = project(video, song)
    add(target, video)
    execute(target, AddAudioAtCursor(song.media_id, 0))
    track = next(
        t for t in target.timeline.tracks if any(c.media_id == song.media_id for c in t.clips)
    )
    execute(target, SetTrackFlags(track.track_id, muted=True))
    assert preview_sources_at(target, 150, two_players=True) == (None, None)
