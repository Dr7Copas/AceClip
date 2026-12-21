"""Montagem nas batidas na timeline: trilhas, volume do jogo, tela cheia e erros."""

import time
from fractions import Fraction

import pytest
from tests.unit.application.test_preview import media, project

from app.application.commands.timeline import AddAudioAtCursor, execute
from app.application.use_cases import MontageRequest, fills_by_default, montage_clips, plan_montage
from app.domain.music import MontageError, MusicMap
from app.domain.project import Resolution
from app.domain.timeline import TrackKind

NO_SONG_MAP = {}


def song_map(song, seconds=20, bpm=120):
    beats = tuple(range(500, seconds * 1000, round(60_000 / bpm)))
    return {song.media_id: MusicMap(seconds * 1000, float(bpm), beats, (0.0,) * len(beats), ())}


def setup(clips=3, seconds=20):
    song = media("musica.mp3", video=False, duration=seconds)
    videos = [media(f"clipe{k}.mp4", duration=30) for k in range(clips)]
    target = project(song, *videos)
    execute(target, AddAudioAtCursor(song.media_id, 0))  # timeline vazia: trilha de áudio 1
    return target, song, videos


def test_montage_never_touches_the_song_track_and_lowers_the_game():
    target, song, _videos = setup()
    request = MontageRequest(song.media_id, montage_clips(target))
    plan = plan_montage(target, request, song_map(song))
    execute(target, plan.command)
    audio = [t for t in target.timeline.tracks if t.kind is TrackKind.AUDIO]
    assert [c.media_id for c in audio[0].clips] == [song.media_id]  # a música ficou sozinha
    game = [c for t in audio[1:] for c in t.clips]
    assert game and all(c.volume.base == 25 for c in game)
    video = [c for t in target.timeline.tracks if t.kind is TrackKind.VIDEO for c in t.clips]
    assert len(video) == plan.cuts and video[0].start == 0
    assert video[-1].end == audio[0].clips[0].end  # cobre a música toda
    assert all(c.link_id for c in video)
    linked = {c.link_id for c in game}
    assert linked == {c.link_id for c in video}
    assert not plan.repeated


def test_fill_covers_the_screen_in_vertical_projects():
    target, song, _ = setup(clips=1)
    target.change_resolution(Resolution(1080, 1920))
    assert fills_by_default(target)
    request = MontageRequest(song.media_id, montage_clips(target), fill=True)
    execute(target, plan_montage(target, request, song_map(song)).command)
    video = [c for t in target.timeline.tracks if t.kind is TrackKind.VIDEO for c in t.clips]
    assert all(c.zoom.base > 100 for c in video)


def test_clear_messages_when_it_cannot_be_done():
    target, song, _ = setup()
    request = MontageRequest(song.media_id, montage_clips(target))
    with pytest.raises(MontageError, match="não tem batidas"):
        plan_montage(target, request, NO_SONG_MAP)
    with pytest.raises(MontageError, match="ao menos um"):
        plan_montage(target, MontageRequest(song.media_id, ()), song_map(song))
    other = media("outra.mp3", video=False)
    target.add_media(other)
    with pytest.raises(MontageError, match="Ponha a música"):
        plan_montage(target, MontageRequest(other.media_id, montage_clips(target)), {})


def test_three_minute_song_cut_on_every_beat_is_quick():
    target, song, _ = setup(clips=4, seconds=200)
    request = MontageRequest(song.media_id, montage_clips(target), beats_per_cut=1)
    began = time.perf_counter()
    plan = plan_montage(target, request, song_map(song, seconds=200))
    execute(target, plan.command)
    elapsed = time.perf_counter() - began
    assert plan.cuts > 380 and elapsed < 2.0, (plan.cuts, elapsed)
    assert sum(1 for _ in target.timeline.clips()) == plan.cuts * 2 + 1
    assert all(
        c.source_in >= Fraction(3, 10) for c in target.timeline.clips() if c.kind is TrackKind.VIDEO
    )


def test_preview_plays_the_song_over_game_and_mic():
    from app.application.use_cases.preview import extra_audio_at, preview_at

    song = media("musica.mp3", video=False, duration=20)
    recording = media("gravacao.mp4", audio=2, duration=30)  # jogo e microfone
    target = project(song, recording)
    execute(target, AddAudioAtCursor(song.media_id, 0))
    request = MontageRequest(song.media_id, montage_clips(target, song.media_id))
    execute(target, plan_montage(target, request, song_map(song)).command)
    frame = 100
    assert preview_at(target, frame).media.media_id == recording.media_id
    assert extra_audio_at(target, frame).media.media_id == song.media_id  # a música, não o mic
    audio = [t for t in target.timeline.tracks if t.kind is TrackKind.AUDIO]
    assert len(audio) == 3 and [c.media_id for c in audio[0].clips] == [song.media_id]


def test_short_clips_end_on_whole_frames():
    song = media("musica.mp3", video=False, duration=4)
    tiny = media("curto.mp4", duration=Fraction(103, 100))  # 1,03 s: 30 quadros completos
    target = project(song, tiny)
    execute(target, AddAudioAtCursor(song.media_id, 0))
    request = MontageRequest(song.media_id, (tiny.media_id,), beats_per_cut=1)
    plan = plan_montage(target, request, song_map(song, seconds=4))
    rate = target.frame_rate.frame_duration
    assert all(s.source_in + s.frames * rate <= 30 * rate for s in plan.command.shots)
