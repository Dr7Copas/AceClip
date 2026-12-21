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


def loud_map(song, seconds=20):
    """120 BPM; uma batida em cada quatro bem mais alta."""
    beats = tuple(range(500, seconds * 1000, 500))
    levels = tuple(-3.0 if k % 4 == 0 else -15.0 for k in range(len(beats)))
    return {song.media_id: MusicMap(seconds * 1000, 120.0, beats, levels, ())}


def video_clips(target):
    tracks = [t for t in target.timeline.tracks if t.kind is TrackKind.VIDEO]
    return [c for t in tracks for c in t.clips]


def test_pulse_on_top_of_fill_and_fades_on_strong_beats():
    from app.domain.music import MontageStyle

    target, song, _ = setup()
    target.change_resolution(Resolution(1080, 1920))
    request = MontageRequest(song.media_id, montage_clips(target), 1, fill=True,
                             style=MontageStyle.IMPACT)  # fmt: skip
    plan = plan_montage(target, request, loud_map(song))
    execute(target, plan.command)
    clips = video_clips(target)
    assert not clips[0].zoom.keyframes  # antes da primeira batida não há pulso
    assert all(c.zoom.keyframes and c.zoom.base > 100 for c in clips[1:])  # o pulso não sumiu
    assert all(k.value in (c.zoom.base, round(c.zoom.base * 1.08)) for c in clips
               for k in c.zoom.keyframes)  # fmt: skip
    faded = [c for c in clips if c.transition_out is not None]
    strong = plan.command.strong
    assert faded and not plan.no_strength and len(strong) >= len(faded)
    loud = {round(t * 30_000 / 1001 / 1000) for t in range(500, 20_000, 2000)}  # 1ª de cada 4
    assert strong <= loud  # só nas batidas altas
    assert all(c.end in strong for c in faded)


def test_impact_without_measured_loudness_has_no_fades():
    from app.domain.music import BeatCorrection, MontageStyle

    target, song, _ = setup()
    target.set_beat_correction(BeatCorrection(song.media_id, bpm_milli=120_000))
    request = MontageRequest(song.media_id, montage_clips(target), style=MontageStyle.IMPACT)
    plan = plan_montage(target, request, loud_map(song))
    assert plan.no_strength and plan.command.strong == frozenset()


def test_variation_replaces_the_montage_in_one_step():
    target, song, _ = setup()
    request = MontageRequest(song.media_id, montage_clips(target), 1)
    first = plan_montage(target, request, song_map(song))
    execute(target, first.command)
    before = {c.clip_id for c in target.timeline.clips()}
    order = [c.media_id for c in video_clips(target)]
    tracks = len(target.timeline.tracks)
    song_clip = {c.clip_id for c in target.timeline.clips() if c.media_id == song.media_id}
    again = MontageRequest(song.media_id, montage_clips(target), 1, seed=1)
    second = plan_montage(target, again, song_map(song), frozenset(before - song_clip))
    execute(target, second.command)  # um comando só: um passo de desfazer
    assert second.command.label == "nova variação"
    assert len(target.timeline.tracks) == tracks
    assert sum(1 for _ in target.timeline.clips()) == len(before)
    assert [c.media_id for c in video_clips(target)] != order
    assert not before - song_clip & {c.clip_id for c in target.timeline.clips()}


def test_strong_beats_are_the_loudest_inside_the_trimmed_song():
    from app.application.commands.timeline import TrimClipStart
    from app.domain.music import MontageStyle

    target, song, _ = setup()
    beats = tuple(range(500, 20_000, 500))
    # o trecho mais alto (0–10 s) fica fora: a música é aparada a partir de 10 s
    levels = tuple(-3.0 if b < 10_000 else (-10.0 if k % 4 == 0 else -15.0)
                   for k, b in enumerate(beats))  # fmt: skip
    maps = {song.media_id: MusicMap(20_000, 120.0, beats, levels, ())}
    song_clip = next(c for c in target.timeline.clips() if c.media_id == song.media_id)
    execute(target, TrimClipStart(song_clip.clip_id, round(10 * 30_000 / 1001)))
    request = MontageRequest(song.media_id, montage_clips(target), 1, style=MontageStyle.IMPACT)
    plan = plan_montage(target, request, maps)
    assert plan.command.strong  # sem isso, um Short aparado ficaria sem nenhum fade


def test_avoiding_bad_stretches_keeps_dark_out_and_still_only_when_there_is_room():
    from dataclasses import replace

    from app.domain.footage import FootageMap

    target, song, videos = setup(clips=2)  # clipes de 30 s, música de 20 s
    maps = song_map(song)
    first, second = videos[0].media_id, videos[1].media_id
    footage = {
        first: FootageMap(30.0, dark=((10.0, 14.0),), still=((14.0, 22.0),)),
        second: FootageMap(30.0, still=((0.0, 30.0),)),  # tudo "parado": câmera fixa
    }
    request = MontageRequest(song.media_id, (first, second), 1)
    plain = plan_montage(target, request, maps)
    assert plain.dark_avoided == 0
    plan = plan_montage(target, replace(request, avoid_bad=True), maps, footage=footage)
    rate = target.frame_rate.frame_duration
    used = {first: [], second: []}
    for shot in plan.command.shots:
        used[shot.media_id].append((shot.source_in, shot.source_in + shot.frames * rate))
    assert all(end <= 10 or start >= 14 for start, end in used[first])  # escuro: nunca
    assert all(end <= 14 or start >= 22 for start, end in used[first])  # parado: há espaço
    assert used[second]  # o clipe todo parado continua na montagem
    assert plan.dark_avoided == 1 and plan.still_avoided == 1
    # sem a opção marcada, os mapas não mudam nada
    unchanged = plan_montage(target, request, maps, footage=footage)
    assert unchanged.command.shots == plain.command.shots
