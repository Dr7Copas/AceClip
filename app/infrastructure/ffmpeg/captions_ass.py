"""Legendas do plano como arquivo ASS, para o filtro ``ass`` (libass) gravar na imagem.

Estilo único do AceClip: fonte Anton (OFL, empacotada), branca com contorno preto, e a
palavra que está sendo dita em laranja dourado. Tamanho e margens seguem a resolução, então
o mesmo arquivo serve para vídeo deitado e em pé.
"""

import itertools
import re
from fractions import Fraction

from app.domain.export.plan import CaptionCue, RenderPlan

FONT_NAME = "Anton"
FONT_FILE = "Anton-Regular.ttf"
SIZE_RATIO = Fraction(3, 40)  # 7,5% do lado menor
OUTLINE_RATIO = Fraction(1, 11)  # do tamanho da letra
SIDE_MARGIN_RATIO = Fraction(6, 100)  # da largura
BOTTOM_MARGIN = Fraction(8, 100)  # da altura, vídeo deitado
BOTTOM_MARGIN_TALL = Fraction(22, 100)  # em pé: acima da área dos botões das redes
WHITE = "&H00FFFFFF"
BLACK = "&H00000000"
HIGHLIGHT = "&H1DA8F2&"  # #f2a81d em BGR
_WORD_JOINER = "\u2060"  # invisível: separa a barra de uma letra que formaria um comando


def ass_document(plan: RenderPlan) -> str:
    width, height = plan.width, plan.height
    size = max(8, round(min(width, height) * SIZE_RATIO))
    outline = max(1, round(size * OUTLINE_RATIO))
    side = round(width * SIDE_MARGIN_RATIO)
    bottom = round(height * (BOTTOM_MARGIN_TALL if height > width else BOTTOM_MARGIN))
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "YCbCr Matrix: None",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,{FONT_NAME},{size},{WHITE},{WHITE},{BLACK},{BLACK},0,0,0,0,100,100,"
        f"0,0,1,{outline},0,2,{side},{side},{bottom},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    rate = plan.frame_rate.as_fraction()
    for cue in plan.captions:
        for start, end, text in cue_events(cue):
            lines.append(
                f"Dialogue: 0,{ass_time(start, rate)},{ass_time(end, rate)},Default,,0,0,0,,{text}"
            )
    return "\n".join(lines) + "\n"


def ass_time(frame: int, rate: Fraction) -> str:
    """Centésimos para baixo: com até 99 quadros/s, a legenda cobre exatamente os quadros
    [início, fim) (o quadro n é mostrado no instante n/taxa, e a perda é menor que 10 ms)."""
    total = frame * 100 * rate.denominator // rate.numerator
    hours, rest = divmod(total, 360_000)
    minutes, rest = divmod(rest, 6000)
    seconds, hundredths = divmod(rest, 100)
    return f"{hours}:{minutes:02d}:{seconds:02d}.{hundredths:02d}"


def cue_events(cue: CaptionCue) -> list[tuple[int, int, str]]:
    """(início, fim, texto ASS): um evento por trecho em que a palavra destacada muda."""
    pieces = re.split(r"(\s+)", cue.text)
    tokens = pieces[0::2]
    words = cue.words if len(cue.words) == len(tokens) else ()
    if not words:
        return [(cue.start, cue.end, _render(pieces, None))]
    edges = sorted({cue.start, cue.end} | {w.start for w in words} | {w.end for w in words})
    events: list[tuple[int, int, str]] = []
    for start, end in itertools.pairwise(edges):
        if not cue.start <= start < end <= cue.end:
            continue
        active = next((i for i, w in enumerate(words) if w.start <= start < w.end), None)
        text = _render(pieces, active)
        if events and events[-1][2] == text and events[-1][1] == start:
            events[-1] = (events[-1][0], end, text)
        else:
            events.append((start, end, text))
    return events


def _render(pieces: list[str], active: int | None) -> str:
    out = []
    for index, piece in enumerate(pieces):
        if index % 2:  # separador
            out.append("\\N" if "\n" in piece else " ")
        elif index // 2 == active:
            out.append(f"{{\\c{HIGHLIGHT}}}{escape(piece)}{{\\r}}")
        else:
            out.append(escape(piece))
    return "".join(out)


def escape(text: str) -> str:
    """Texto do usuário sempre literal: chaves não abrem comandos e ``\\N`` digitado não
    quebra a linha (conferido no libass do FFmpeg 9.1)."""
    text = text.replace("\\", "\\" + _WORD_JOINER)
    return text.replace("{", "\\{").replace("}", "\\}")
