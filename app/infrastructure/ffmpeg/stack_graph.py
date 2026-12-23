"""Empilhado: dois recortes da mesma imagem, um em cima do outro, do tamanho da tela."""

from app.domain.timeline.layout import SCALE, Crop, Stack


def stack_chain(stack: Stack, size: tuple[int, int], label: str) -> str:
    """Continua uma cadeia aberta (vírgula no fim, antes e depois). Se a proporção do recorte
    não for a do lugar dele (o formato do projeto mudou), ele cobre o lugar e a sobra é cortada:
    nada é esticado."""
    width, height = size
    top, bottom = stack.heights(height)
    a, b, c, d = (f"[{label}{letter}]" for letter in "abcd")
    return (
        f"split{a}{b};\n"
        f"{a}{_part(stack.top, width, top)}{c};\n"
        f"{b}{_part(stack.bottom, width, bottom)}{d};\n"
        f"{c}{d}vstack=inputs=2,"
    )


def _part(crop: Crop, width: int, height: int) -> str:
    def side(name: str, value: int) -> str:
        return f"'max(2,trunc({name}*{value}/{2 * SCALE})*2)'"

    return (
        f"crop=w={side('iw', crop.width)}:h={side('ih', crop.height)}"
        f":x='iw*{crop.x}/{SCALE}':y='ih*{crop.y}/{SCALE}',"
        f"scale={width}:{height}:force_original_aspect_ratio=increase:out_range=tv,"
        f"crop={width}:{height},setsar=1"
    )
