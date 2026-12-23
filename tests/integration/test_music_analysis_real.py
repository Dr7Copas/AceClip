"""Análise musical com o FFmpeg real, sobre batidas sintéticas geradas no teste."""

import math
import os
import random
import struct
import wave
from dataclasses import replace
from fractions import Fraction

import pytest
from tests.integration.test_auto_motion_real import BOX, picture, white_widths
from tests.integration.test_cut_sounds_real import WINDOW, put, silent_project
from tests.integration.test_library_real import RATE as PCM_RATE
from tests.integration.test_library_real import envelope, pcm
from tests.integration.test_render_real import binaries, export, make, project_with
from tests.integration.test_silence_cut_real import raw

from app.application.commands.timeline import (
    AddAudioAtCursor,
    SetSpeed,
    SplitClip,
    TrimClipStart,
    execute,
)
from app.application.use_cases import LibraryUseCases
from app.application.use_cases.auto_motion import MotionPlan, plan_auto_motion
from app.application.use_cases.beat_cuts import plan_beat_cuts
from app.application.use_cases.beats import SongBeats, all_beats, clip_beats
from app.application.use_cases.cut_sounds import CutRule
from app.core.bootstrap import bootstrap_runtime, library_folder
from app.domain.motion import MotionSettings
from app.domain.music import MusicAnalysisError, corrected_beats, scaled_tempo
from app.domain.project import AceClipProject, FrameRate, Resolution
from app.domain.timeline import TrackKind
from app.infrastructure.ffmpeg import FFmpegMusicAnalyzer, FFprobeMediaProber
from app.infrastructure.filesystem import APP_HOME_ENV
from app.infrastructure.library import JsonLibraryStore, ManifestPacks

__all__ = ["binaries", "make"]  # fixtures reaproveitadas
pytestmark = pytest.mark.integration
RATE = 44100


def kicks(path, bpm=128, seconds=20.0):
    """Bumbo em cada batida, chimbal no contratempo e ruído por baixo (estéreo, 44,1 kHz)."""
    rnd = random.Random(5)
    n = int(seconds * RATE)
    samples = [rnd.uniform(-0.02, 0.02) for _ in range(n)]
    beats, t, period = [], 0.5, 60 / bpm
    while t < seconds - 0.3:
        beats.append(t)
        start, phase = int(t * RATE), 0.0
        for i in range(int(0.2 * RATE)):
            phase += 2 * math.pi * (50 + 100 * math.exp(-i / RATE * 30)) / RATE
            samples[start + i] += 0.8 * math.sin(phase) * math.exp(-i / RATE * 12)
        hat = int((t + period / 2) * RATE)
        for i in range(int(0.04 * RATE)):
            if hat + i < n:
                samples[hat + i] += rnd.uniform(-0.2, 0.2) * math.exp(-i / RATE * 80)
        t += period
    with wave.open(str(path), "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(RATE)
        frames = (
            struct.pack("<hh", v, v) for v in (int(max(-1, min(1, s)) * 32767) for s in samples)
        )
        out.writeframes(b"".join(frames))
    return beats


def test_finds_tempo_and_beats_and_caches(binaries, tmp_path):
    path = tmp_path / "Música de teste.wav"
    truth = kicks(path)
    source = FFprobeMediaProber(binaries.ffprobe).probe(path)
    analyzer = FFmpegMusicAnalyzer(binaries.ffmpeg, tmp_path / "cache")
    stream = source.info.audio[0].index
    music = analyzer.analyze(source, stream)
    assert music.bpm == pytest.approx(128, rel=0.02)
    found = [ms / 1000 for ms in music.beats_ms]
    hits = sum(any(abs(f - b) <= 0.07 for f in found) for b in truth)
    assert hits / len(truth) >= 0.95 and len(found) <= len(truth) + 1
    offsets = sorted(min(found, key=lambda f, b=b: abs(f - b)) - b for b in truth)
    assert abs(offsets[len(offsets) // 2]) < 0.02
    assert analyzer.analyze(source, stream) == music  # do cache


def test_cancel_stops_ffmpeg(binaries, tmp_path):
    path = tmp_path / "musica.wav"
    kicks(path, seconds=10)
    source = FFprobeMediaProber(binaries.ffprobe).probe(path)

    class Stop(Exception):
        pass

    def cancel():
        raise Stop

    with pytest.raises((Stop, MusicAnalysisError)):
        FFmpegMusicAnalyzer(binaries.ffmpeg, tmp_path / "cache").analyze(
            source, 0, check_cancelled=cancel
        )
    assert not list((tmp_path / "cache").glob("music/*.json"))


def test_app_services_analyze_into_the_app_cache(binaries, tmp_path, isolated_logging):
    path = tmp_path / "musica.wav"
    kicks(path, seconds=10)
    context = bootstrap_runtime({**os.environ, APP_HOME_ENV: str(tmp_path / "home")})
    managers = (context.tasks, context.thumbnail_tasks, context.visual_tasks,
                context.analysis_tasks, context.export_tasks, context.model_tasks)  # fmt: skip
    try:
        source = context.media_import.read([path]).sources[0]
        music = context.music.analyze(source, source.info.audio[0].index)
        assert music.bpm == pytest.approx(128, rel=0.02)
        assert len(list((tmp_path / "home").rglob("music/*.json"))) == 1
    finally:
        for manager in managers:
            manager.shutdown(wait=True, timeout=10)


def heard(binaries, tmp_path, path):
    source = FFprobeMediaProber(binaries.ffprobe).probe(path)
    stream = source.info.audio[0].index
    music = FFmpegMusicAnalyzer(binaries.ffmpeg, tmp_path / "cache").analyze(source, stream)
    return source, SongBeats(stream, music)


def test_real_beats_follow_trim_and_speed_on_the_timeline(binaries, tmp_path):
    path = tmp_path / "clique.wav"
    truth = kicks(path, bpm=120)  # 0,5 s, 1,0 s, 1,5 s…
    source, song = heard(binaries, tmp_path, path)
    project = AceClipProject.create("P", frame_rate=FrameRate.FPS_30)
    project.add_media(source)
    execute(project, AddAudioAtCursor(source.media_id, 0))
    clip = next(project.timeline.clips())
    execute(project, SetSpeed(clip.clip_id, Fraction(3, 2)))
    execute(project, TrimClipStart(clip.clip_id, 25))  # 25 quadros = 1,25 s, entre batidas
    clip = next(project.timeline.clips())
    assert clip.source_in == Fraction(5, 4)
    want = [
        clip.start + round((t - 1.25) * 30 / 1.5)
        for t in truth
        if 1.25 <= t < 1.25 + float(clip.duration) * 1.5 / 30
    ]
    found = clip_beats(project, {source.media_id: song})[clip.clip_id]
    assert len(found) == len(want)
    assert all(abs(a - b) <= 1 for a, b in zip(found, want, strict=True)), (found, want)


def test_exported_cuts_and_zoom_fall_on_the_true_beats(binaries, make, tmp_path):
    """Do som ao arquivo final: a imagem troca e cresce onde a batida toca de verdade."""
    path = tmp_path / "musica.wav"
    truth = [round(t * 30) for t in kicks(path, bpm=100, seconds=12)]
    source, song = heard(binaries, tmp_path, path)
    # o quadrado branco sobre fundo que troca do preto para o cinza em cada pedaço do arquivo
    grey = "drawbox=c=0x606060:t=fill:enable='gte(t,20)'"
    clip = picture(make, BOX.replace("color=c=black:s=640x360:r=30,", "{}").format(
        f"color=c=black:s=640x360:r=30,{grey},"), 40)  # fmt: skip
    project = project_with(
        binaries, [(clip, 300)], rate=FrameRate.FPS_30, resolution=Resolution.HD_720
    )
    project.add_media(source)
    execute(project, AddAudioAtCursor(source.media_id, 0))

    def track():
        return next(t for t in project.timeline.tracks if t.kind is TrackKind.VIDEO)

    # pedaços de pontos diferentes do arquivo: cortes que se veem
    for number, frame in enumerate((62, 121, 190, 236)):
        execute(project, SplitClip(track().clips[-1].clip_id, frame))
        clips = list(track().clips)
        clips[-1] = replace(clips[-1], source_in=Fraction(25 if number % 2 == 0 else 5))
        tracks = tuple(
            replace(t, clips=tuple(clips)) if t.track_id == track().track_id else t
            for t in project.timeline.tracks
        )
        project.set_timeline(replace(project.timeline, tracks=tracks))
    beats = all_beats(clip_beats(project, {source.media_id: song}))
    fit = plan_beat_cuts(project, beats, track().track_id, 1000)
    assert (fit.moved + fit.already, fit.stuck, fit.far) == (4, 0, 0)
    project.set_timeline(fit.timeline)
    plan = MotionPlan(track().track_id, False, on_beats=True, motion=MotionSettings(40, 0, 300))
    motion = plan_auto_motion(project, {}, plan, beats)
    project.set_timeline(motion.timeline)
    assert project.timeline.tracks[0].clips[-1].end == 300

    output = export(binaries, project, tmp_path / "saida.mp4")
    corner = raw(binaries, output, "-map", "0:v", "-vf", "crop=2:2:0:0,format=gray",
                 "-f", "rawvideo")[::4]  # fmt: skip
    frames = project.timeline.duration
    changes = [f for f in range(1, 300) if abs(corner[f] - corner[f - 1]) > 40]
    assert len(corner) == frames and len(changes) == 4
    assert all(min(abs(c - b) for b in truth) <= 1 for c in changes), (changes, truth)
    widths = white_widths(binaries, output, 1280, 720)
    peaks = [f for f in range(1, 299) if widths[f] > 0.34 and widths[f] >= widths[f - 1]
             and widths[f] > widths[f + 1]]  # fmt: skip
    inside = [b for b in truth if 5 < b < 290]
    assert len(peaks) == len(inside)
    assert all(abs(p - b) <= 1 for p, b in zip(peaks, inside, strict=True)), (peaks, inside)


@pytest.mark.parametrize("bpm", [120, 93.7])
def test_double_and_half_tempo_stay_with_a_long_song(binaries, tmp_path, bpm):
    path = tmp_path / "longa.wav"
    truth = [t * 1000 for t in kicks(path, bpm=bpm, seconds=180)]
    source, song = heard(binaries, tmp_path, path)
    late = [t for t in truth if 150_000 < t < 179_000]
    for factor in (Fraction(2), Fraction(1, 2)):
        fixed = scaled_tempo(None, source.media_id, song.music, factor)
        grid = corrected_beats(fixed, song.music, 180_000)
        off = sorted(min(abs(t - g) for g in grid) for t in late)
        kept = off if factor == 2 else off[: len(off) // 2]  # ÷2 fica com uma a cada duas
        assert max(kept) <= 34, (bpm, factor, max(kept))  # 1 quadro a 30 fps


def test_a_whole_song_with_zoom_and_sound_on_every_beat(binaries, make, tmp_path):
    path = tmp_path / "longa.wav"
    truth = kicks(path, bpm=120, seconds=180)
    source, song = heard(binaries, tmp_path, path)
    project = silent_project(binaries, make, 180, (), FrameRate.FPS_30)
    project.add_media(source)
    execute(project, AddAudioAtCursor(source.media_id, 0))
    beats = all_beats(clip_beats(project, {source.media_id: song}))
    track = project.timeline.tracks[0].track_id
    plan = MotionPlan(track, False, on_beats=True, motion=MotionSettings(20, 0, 300))
    motion = plan_auto_motion(project, {}, plan, beats)
    assert motion.beats >= 350
    project.set_timeline(motion.timeline)
    library = LibraryUseCases(
        JsonLibraryStore(tmp_path / "biblioteca"), packs=ManifestPacks(library_folder())
    )
    result = put(binaries, library, project, ["Estalo"], beats, cuts=CutRule.NONE, on_beats=True)
    assert result.placed >= 350
    # só os sons: a música muda
    tracks = tuple(
        replace(t, muted=any(c.media_id == source.media_id for c in t.clips))
        for t in project.timeline.tracks
    )
    project.set_timeline(replace(project.timeline, tracks=tracks))
    output = export(binaries, project, tmp_path / "saida.mp4")
    levels = envelope(pcm(binaries, output, "anull"), WINDOW)
    assert len(levels) * WINDOW / PCM_RATE == pytest.approx(180, abs=0.1)
    late = [t for t in truth if 170 < t < 179]
    for moment in late:
        first = round((moment - 0.2) * 200)
        part = levels[first : first + 80]
        peak = (first + part.index(max(part)) + 0.5) * WINDOW / PCM_RATE
        assert max(part) > 0 and peak == pytest.approx(moment, abs=0.045)
