"""Imagens por cima do vídeo (Etapa 6.6): uma entrada por imagem, repetida como quadros,
colocada pelo filtro ``overlay`` só nos quadros [início, fim) (por número de quadro, sem
contas em segundos). Os textos por cima vão no ASS, com as legendas."""

from collections.abc import Callable
from fractions import Fraction
from pathlib import Path

from app.domain.export.plan import OverlayCue, RenderPlan
from app.domain.overlays import Overlay

MARGIN_RATIO = Fraction(4, 100)  # do lado menor da tela


def image_input(path: Path, rate: str, seconds: str) -> list[str]:
    # pattern_type none: um "%" no nome do arquivo não vira sequência de imagens
    return [
        "-protocol_whitelist", "file", "-f", "image2", "-pattern_type", "none",
        "-loop", "1", "-framerate", rate, "-t", seconds, "-i", str(path),
    ]  # fmt: skip


def overlay_size(plan: RenderPlan, overlay: Overlay) -> int:
    """Altura da imagem (ou da letra) em pixels."""
    return max(2, round(min(plan.width, plan.height) * overlay.size / 100))


def margin(plan: RenderPlan) -> int:
    return round(min(plan.width, plan.height) * MARGIN_RATIO)


def overlay_chains(
    plan: RenderPlan, source: str, add_image: Callable[[Path], int], last: str
) -> tuple[list[str], str]:
    """Cadeias que põem as imagens sobre ``source``; a última sai em ``last``."""
    chains: list[str] = []
    current = source
    cues = plan.image_overlays
    m = margin(plan)
    for number, cue in enumerate(cues):
        overlay = cue.overlay
        assert overlay.image is not None
        index = add_image(overlay.image)
        image = f"[{index}:v]format=rgba,scale=-1:{overlay_size(plan, overlay)}"
        if overlay.opacity < 100:
            image += f",colorchannelmixer=aa={overlay.opacity / 100:.2f}"
        chains.append(f"{image}[i{number}]")
        out = last if number == len(cues) - 1 else f"[o{number}]"
        x = (str(m), "(W-w)/2", f"W-w-{m}")[overlay.position.column]
        y = (str(m), "(H-h)/2", f"H-h-{m}")[overlay.position.row]
        chains.append(f"{current}[i{number}]overlay=x={x}:y={y}:{_enable(cue)}{out}")
        current = out
    return chains, current


def _enable(cue: OverlayCue) -> str:
    return f"enable=between(n\\,{cue.start}\\,{cue.end - 1})"
