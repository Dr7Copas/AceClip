"""Exportação em partes com o FFmpeg real: o resultado é o mesmo de uma parte só.

Cores, tom e legenda gerados no teste (texto inventado); tudo na pasta temporária do pytest.
"""

import array
import subprocess
from fractions import Fraction

import pytest
from tests.integration.test_render_real import binaries, make

from app.core.bootstrap import fonts_folder
from app.domain.export.plan import (
    AudioPiece,
    CaptionCue,
    RenderPlan,
    TransitionSegment,
    VideoSegment,
)
from app.domain.project import FrameRate
from app.infrastructure.ffmpeg import FFmpegRenderer, FFprobeMediaProber
from app.infrastructure.ffmpeg.render_parts import audio_windows, split_video

__all__ = ["binaries", "make"]

pytestmark = pytest.mark.integration
NTSC = FrameRate.NTSC_29_97
TONE_FRAME = 70  # o tom começa neste quadro, na última parte


def sources(binaries, make):
    probe = FFprobeMediaProber(binaries.ffprobe).probe
    white = make("branco.mp4", "-f", "lavfi", "-i", "color=white:s=160x120:d=4:r=30",
                 "-f", "lavfi", "-i", "sine=f=440:d=4", "-c:v", "libx264", "-pix_fmt",
                 "yuv420p", "-c:a", "aac")  # fmt: skip
    black = make("preto.mp4", "-f", "lavfi", "-i", "color=black:s=160x120:d=4:r=30",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p")  # fmt: skip
    tone = make("tom.wav", "-f", "lavfi", "-i", "sine=f=1000:d=2")
    return probe(white), probe(black), probe(tone)


def montage(white, black, tone):
    """10 trechos de 9 quadros alternando branco e preto, uma transição, um fade, uma
    legenda passando por junções e dois sons (um atravessa a primeira junção)."""
    video = []
    for k in range(10):
        source = white if k % 2 == 0 else black
        video.append(VideoSegment(9, source, Fraction(k, 10), clip_frames=9))
    video[2] = VideoSegment(9, white, Fraction(1, 5), clip_frames=9, fade_out=4)
    video[5] = TransitionSegment(
        9, VideoSegment(9, black, Fraction(1)), VideoSegment(9, white, Fraction(2)), "fade", "left"
    )
    rate = NTSC.as_fraction()
    audio = (
        AudioPiece(white, white.info.audio[0].index, Fraction(0), Fraction(1, 10), Fraction(2)),
        AudioPiece(tone, tone.info.audio[0].index, Fraction(0), TONE_FRAME / rate, Fraction(1, 2)),
    )
    cue = CaptionCue(14, 50, "Que jogada")
    return RenderPlan(NTSC, 320, 240, 90, tuple(video), audio, captions=(cue,))


def gray_means(binaries, path):
    raw = subprocess.run(
        [str(binaries.ffmpeg), "-v", "error", "-i", str(path), "-vf", "scale=32:24",
         "-f", "rawvideo", "-pix_fmt", "gray", "-"],
        check=True, capture_output=True, timeout=120,
    ).stdout  # fmt: skip
    size = 32 * 24
    return [sum(raw[i : i + size]) / size for i in range(0, len(raw), size)]


def samples(binaries, path):
    raw = subprocess.run(
        [str(binaries.ffmpeg), "-v", "error", "-i", str(path), "-vn", "-ac", "1",
         "-ar", "48000", "-f", "s16le", "-"],
        check=True, capture_output=True, timeout=120,
    ).stdout  # fmt: skip
    return array.array("h", raw)


def test_parts_give_the_same_video_and_sound_as_one_part(binaries, make, tmp_path):
    white, black, tone = sources(binaries, make)
    plan = montage(white, black, tone)
    assert len(split_video(plan, 3)) >= 4
    assert len(audio_windows(plan, 0, 90, 1)) > 1
    fonts = fonts_folder()
    whole, parts = tmp_path / "inteiro.mp4", tmp_path / "partes.mp4"
    FFmpegRenderer(binaries.ffmpeg, fonts=fonts).render(plan, whole, lambda f: None, lambda: None)
    progress = []
    FFmpegRenderer(binaries.ffmpeg, fonts=fonts, max_inputs=1).render(
        plan, parts, progress.append, lambda: None
    )
    assert progress == sorted(progress) and progress[-1] == 90

    one, many = gray_means(binaries, whole), gray_means(binaries, parts)
    assert len(one) == len(many) == 90  # nenhum quadro a mais ou a menos nas junções
    assert max(abs(a - b) for a, b in zip(one, many, strict=True)) < 3, (one, many)
    assert many[0] > 200 and many[9] < 40 and many[89] < 40  # branco, preto, preto

    sound_one, sound_many = samples(binaries, whole), samples(binaries, parts)
    assert len(sound_one) == len(sound_many)
    assert abs(len(sound_many) - 144144) <= 1024  # 90 quadros NTSC (+ sobra do AAC)
    # o tom de 1 kHz (mais alto que o de 440 Hz, que acaba antes) começa no quadro certo
    start = round(TONE_FRAME / NTSC.as_fraction() * 48000)
    before = max(abs(v) for v in sound_many[start - 2400 : start - 480])
    after = max(abs(v) for v in sound_many[start + 480 : start + 2400])
    assert before < 300 < after, (before, after)
    difference = max(abs(a - b) for a, b in zip(sound_one, sound_many, strict=True))
    assert difference < 600, difference  # mesmo áudio (AAC de dois lugares iguais)


def test_three_hundred_cuts_export_with_bounded_processes(binaries, make, tmp_path):
    """Antes da 5.5, isto era recusado (linha de comando) ou pesaria gigabytes de memória."""
    white, black, _ = sources(binaries, make)
    video, audio = [], []
    rate = NTSC.as_fraction()
    for k in range(300):
        source = white if k % 2 == 0 else black
        video.append(VideoSegment(2, source, Fraction(k % 30, 10), clip_frames=2))
        audio.append(AudioPiece(white, 1, Fraction(k % 30, 10), Fraction(2 * k) / rate, 2 / rate))
    plan = RenderPlan(NTSC, 320, 240, 600, tuple(video), tuple(audio))
    output = tmp_path / "montagem.mp4"
    FFmpegRenderer(binaries.ffmpeg).render(plan, output, lambda f: None, lambda: None)
    means = gray_means(binaries, output)
    assert len(means) == 600
    assert (
        means[0] > 200
        and means[2] < 40
        and means[596] > 200
        and means[598] < 40
        and means[599] < 40
    )


def test_cancel_in_the_second_part_leaves_nothing(binaries, make, tmp_path):
    import tempfile
    from pathlib import Path

    white, black, tone = sources(binaries, make)
    plan = montage(white, black, tone)
    folder = tmp_path / "saida"
    folder.mkdir()
    before = set(Path(tempfile.gettempdir()).glob("aceclip-render-*"))
    first_part = sum(s.frames for s in split_video(plan, 1)[0][1])
    seen = []

    class Stop(Exception):
        pass

    def check():
        if seen and seen[-1] > first_part:
            raise Stop

    with pytest.raises(Stop):
        FFmpegRenderer(binaries.ffmpeg, fonts=fonts_folder(), max_inputs=1).render(
            plan, folder / "x.mp4", seen.append, check
        )
    assert seen[-1] > first_part  # já estava na segunda parte ou depois
    assert list(folder.iterdir()) == []
    assert set(Path(tempfile.gettempdir()).glob("aceclip-render-*")) == before
