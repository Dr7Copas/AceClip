"""O grafo do FFmpeg de planos sem sobreposições não pode mudar (Etapa 6.6): exportações
de projetos antigos continuam idênticas."""

from fractions import Fraction
from pathlib import Path

import pytest

from app.domain.export.plan import (
    AudioPiece,
    CaptionCue,
    RenderPlan,
    TransitionSegment,
    VideoSegment,
)
from app.domain.media import (
    AudioStreamInfo,
    MediaFingerprint,
    MediaInfo,
    MediaSource,
    VideoStreamInfo,
)
from app.domain.project import FrameRate
from app.infrastructure.ffmpeg.render_graph import build_graph
from app.infrastructure.ffmpeg.render_parts import part_plan, split_video

FIXTURES = Path(__file__).parents[2] / "fixtures" / "graphs"


def source(name, media_id):
    info = MediaInfo(
        Fraction(60), VideoStreamInfo(0, "h264", 1920, 1080), (AudioStreamInfo(1, "aac", 48000, 2),)
    )
    return MediaSource(media_id, Path(rf"C:\m\{name}"), MediaFingerprint(1, 1), info)


A, B = (
    source("a.mp4", "aaaaaaaa-0000-4000-8000-000000000001"),
    source("b.mp4", "bbbbbbbb-0000-4000-8000-000000000002"),
)


def plans():
    clip_a = VideoSegment(60, A, Fraction(1), clip_frames=60, fade_in=5)
    clip_b = VideoSegment(90, B, Fraction(2), clip_frames=90, brightness=20, zoom=150)
    audio = (AudioPiece(A, 1, Fraction(1), Fraction(0), Fraction(2), volume=120),)
    rate = FrameRate.FPS_30
    cut = TransitionSegment(10, clip_a, clip_b, "flash", "left")
    words = CaptionCue(0, 40, "Oi pessoal")
    many = tuple(VideoSegment(20, A if i % 2 else B, Fraction(i)) for i in range(30))
    return {
        "simples": RenderPlan(rate, 1920, 1080, 150, (clip_a, clip_b), audio),
        "transicao": RenderPlan(rate, 1920, 1080, 160, (clip_a, cut, clip_b), audio),
        "legendas": RenderPlan(rate, 1080, 1920, 150, (clip_a, clip_b), audio, captions=(words,)),
        "partes": RenderPlan(rate, 1920, 1080, 600, many, ()),
    }


def graphs(name, plan):
    if name != "partes":
        inputs, filters, _ = build_graph(plan)
        return f"{inputs!r}\n{filters}\n"
    out = []
    for origin, segments in split_video(plan, 8):
        inputs, filters, _ = build_graph(part_plan(plan, origin, segments))
        out.append(f"# parte {origin}\n{inputs!r}\n{filters}\n")
    return "".join(out)


@pytest.mark.parametrize("name", ["simples", "transicao", "legendas", "partes"])
def test_graph_without_overlays_is_unchanged(name):
    expected = (FIXTURES / f"{name}.txt").read_text(encoding="utf-8")
    assert graphs(name, plans()[name]) == expected


def video_args(plan, **options):
    from app.infrastructure.ffmpeg.render_graph import build_args

    inputs, _, _ = build_graph(plan)
    args = build_args(
        Path("ffmpeg.exe"), plan, inputs, Path("g.txt"), False, Path("o.mp4"), **options
    )
    return "\n".join(args) + "\n"


def test_processor_arguments_are_unchanged():
    """Etapa 7.2: com a placa de vídeo como opção, os argumentos do processador ficam
    idênticos byte a byte (exportações pelo processador não mudam)."""
    expected = (FIXTURES / "args_processador.txt").read_text(encoding="utf-8")
    assert video_args(plans()["simples"]) == expected


def test_card_arguments_only_swap_the_encoder():
    from app.infrastructure.ffmpeg.encoders import NVENC, PROCESSOR

    processor = video_args(plans()["simples"]).split("\n")
    card = video_args(plans()["simples"], encoder=NVENC).split("\n")
    start = processor.index("libx264")
    after_cpu, after_card = start + 1 + len(PROCESSOR.options), start + 1 + len(NVENC.options)
    assert card[:start] == processor[:start]
    assert card[start:after_card] == ["h264_nvenc", *NVENC.options]
    assert card[after_card:] == processor[after_cpu:]
