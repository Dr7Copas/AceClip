"""Exportação em partes: cada processo do FFmpeg abre poucas entradas.

Cada trecho do plano é uma entrada com busca própria, e cada entrada aberta custa memória
(medido na Etapa 5.5: ~27 MB por corte de 1080p, 3 GB com 80 cortes). Por isso:

- o vídeo é feito em partes de no máximo ``MAX_PART_INPUTS`` entradas, cada uma já no H.264
  final, e as partes são juntadas sem recodificar (``-c copy``; conferido quadro a quadro);
- o áudio é feito em janelas de tempo, em WAV de ponto flutuante (somas acima de 0 dBFS não
  saturam), juntadas sem perda;
- o limitador e o AAC entram uma vez só, no fim, sobre o áudio inteiro.
"""

import logging
from collections.abc import Callable
from fractions import Fraction
from pathlib import Path

from app.domain.export.plan import AudioPiece, RenderError, RenderPlan, TransitionSegment
from app.infrastructure.ffmpeg.process import CancelCheck

MAX_PART_INPUTS = 24  # pico medido: 1,55 GB (sintético 1080p60) e 2,2 GB (gravação real)
INPUT_ARG_CHARS = 80  # "-protocol_whitelist file -ss … -t … -i" sem o caminho
IMAGE_ARG_CHARS = 160  # entrada de imagem ou vídeo por cima

_logger = logging.getLogger(__name__)


def segment_inputs(segment) -> tuple[Path, ...]:
    """Arquivos que o trecho abre (uma entrada cada; tela preta não abre nada)."""
    pieces = (segment.left, segment.right) if isinstance(segment, TransitionSegment) else (segment,)
    return tuple(piece.media.path for piece in pieces if piece.media is not None)


def split_video(
    plan: RenderPlan, max_inputs: int = MAX_PART_INPUTS, max_chars: int = 24_000
) -> list[tuple[int, tuple]]:
    """Partes seguidas do vídeo: (primeiro quadro, trechos). Uma transição nunca é dividida;
    um trecho sozinho sempre forma uma parte. As imagens e os vídeos por cima que aparecem na parte
    também contam como entradas."""
    parts: list[tuple[int, tuple]] = []
    current: list = []
    origin = frame = inputs = chars = 0
    images = plan.picture_overlays

    def pictures(start: int, end: int) -> tuple[int, int]:
        shown = [
            c.media.path if c.media else c.overlay.image
            for c in images
            if c.start < end and c.end > start
        ]
        return len(shown), sum(len(str(path)) + IMAGE_ARG_CHARS for path in shown)

    for segment in plan.video:
        paths = segment_inputs(segment)
        cost = sum(len(str(path)) + INPUT_ARG_CHARS for path in paths)
        extra, extra_chars = pictures(origin, frame + segment.frames) if images else (0, 0)
        if current and (
            inputs + len(paths) + extra > max_inputs or chars + cost + extra_chars > max_chars
        ):
            parts.append((origin, tuple(current)))
            current, origin, inputs, chars = [], frame, 0, 0
        current.append(segment)
        inputs += len(paths)
        chars += cost
        frame += segment.frames
    if current:
        parts.append((origin, tuple(current)))
    return parts


def part_plan(plan: RenderPlan, origin: int, segments: tuple) -> RenderPlan:
    """O plano de uma parte: só vídeo, com legendas e sobreposições no tempo da parte."""
    frames = sum(segment.frames for segment in segments)
    cues = (cue.shifted(origin, frames) for cue in plan.captions)
    overlays = (cue.shifted(origin, frames) for cue in plan.overlays)
    return RenderPlan(
        plan.frame_rate,
        plan.width,
        plan.height,
        frames,
        segments,
        (),
        captions=tuple(cue for cue in cues if cue is not None),
        caption_style=plan.caption_style,
        overlays=tuple(cue for cue in overlays if cue is not None),
    )


def overlapping(plan: RenderPlan, start: int, end: int) -> tuple[AudioPiece, ...]:
    """Pedaços de áudio que tocam nos quadros [start, end)."""
    rate = plan.frame_rate.as_fraction()
    begin, finish = start / rate, end / rate
    return tuple(
        piece
        for piece in plan.audio
        if piece.timeline_start < finish and piece.timeline_start + piece.duration > begin
    )


def audio_windows(
    plan: RenderPlan, start: int, end: int, max_inputs: int = MAX_PART_INPUTS
) -> list[tuple[int, int]]:
    """Janelas [início, fim) em quadros com no máximo ``max_inputs`` pedaços cada (divide
    ao meio até caber; uma janela de um quadro sempre fica)."""
    if end - start <= 1 or len(overlapping(plan, start, end)) <= max_inputs:
        return [(start, end)]
    middle = (start + end) // 2
    return audio_windows(plan, start, middle, max_inputs) + audio_windows(
        plan, middle, end, max_inputs
    )


def concat_list(names: list[str]) -> str:
    """Lista do ``concat`` com nomes relativos à pasta de trabalho (sem caminhos do Windows
    para escapar)."""
    return "".join(f"file '{name}'\n" for name in names)


class VideoStepError(RenderError):
    """Falhou uma parte do vídeo (onde o codificador trabalha): com a placa, dá para tentar
    de novo pelo processador."""


def run_step(
    streamer: Callable,
    args: list[str],
    on_line: Callable[[str], None],
    check_cancelled: CancelCheck,
    work: Path,
    what: str,
) -> None:
    check_cancelled()
    result = streamer(args, on_line, check_cancelled, cwd=work)
    if result.returncode != 0:
        _logger.error("Exportação falhou (%s): %s", what, result.stderr[-4000:])
        detail = result.stderr.strip().splitlines()[-1:] or ["sem detalhes"]
        error = VideoStepError if what == "vídeo" else RenderError
        raise error(f"O FFmpeg falhou ao exportar ({what}): {detail[0]}")


def seconds_of(frames: int, plan: RenderPlan) -> Fraction:
    return frames / plan.frame_rate.as_fraction()
