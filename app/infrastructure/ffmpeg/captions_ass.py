"""Legendas do plano como arquivo ASS, para o filtro ``ass`` (libass) gravar na imagem.

O estilo vem do projeto (``CaptionStyle``, Etapa 6.5). O padrão é o da Fase 4: fonte Anton
(OFL, empacotada), branca com contorno preto, e a palavra que está sendo dita em laranja
dourado. Tamanho e margens seguem a resolução, então o mesmo arquivo serve para vídeo
deitado e em pé.
"""

import itertools
import re
from collections.abc import Mapping
from fractions import Fraction
from math import floor
from types import MappingProxyType

from app.domain.captions import (
    CaptionAnimation,
    CaptionBackground,
    CaptionPosition,
    CaptionSize,
    CaptionStyle,
)
from app.domain.captions.motion import BEAT_SIDE_MARGIN
from app.domain.export.plan import CaptionCue, OverlayCue, RenderPlan
from app.infrastructure.ffmpeg.captions_motion import CaptionBox, animated_events, shared_frames

FONT_NAME = "Anton"
FONT_FILE = "Anton-Regular.ttf"
SIZE_RATIO = Fraction(3, 40)  # 7,5% do lado menor (tamanho médio)
SIZE_RATIOS = {
    CaptionSize.SMALL: Fraction(3, 50),  # 6%
    CaptionSize.MEDIUM: SIZE_RATIO,
    CaptionSize.LARGE: Fraction(19, 200),  # 9,5%
}
TOP_MARGIN = Fraction(8, 100)  # da altura, legenda em cima, vídeo deitado
TOP_MARGIN_TALL = Fraction(15, 100)  # em pé: abaixo da barra do topo das redes
# Centésimos: a junção dos clipes arredonda os tempos, e um quadro pode chegar alguns
# milésimos de milissegundo antes do instante exato; sem a folga, ele mostraria o evento
# anterior (medido no FFmpeg 9.1). Bem menor que um quadro, mesmo a 60 por segundo.
EARLY = Fraction(4, 10)
BOX_COLOR = "&H40000000"  # caixa preta com 25% de transparência
SHADOW_COLOR = "&H80000000"
ALIGNMENT = {CaptionPosition.BOTTOM: 2, CaptionPosition.MIDDLE: 5, CaptionPosition.TOP: 8}
SHADOW_REACH = 0.12  # do tamanho da letra, com a sombra no máximo
MIDDLE_LIMIT = Fraction(10, 100)  # da altura: o centro da legenda não passa disto
OUTLINE_RATIO = Fraction(1, 11)  # do tamanho da letra
SIDE_MARGIN_RATIO = Fraction(6, 100)  # da largura
BOTTOM_MARGIN = Fraction(8, 100)  # da altura, vídeo deitado
BOTTOM_MARGIN_TALL = Fraction(22, 100)  # em pé: acima da área dos botões das redes
WHITE = "&H00FFFFFF"
BLACK = "&H00000000"
HIGHLIGHT = "&H1DA8F2&"  # #f2a81d em BGR
_WORD_JOINER = "\u2060"  # invisível: separa a barra de uma letra que formaria um comando


def ass_color(hex_color: str) -> str:
    """``#RRGGBB`` → ``&H00BBGGRR`` (o ASS guarda azul, verde, vermelho)."""
    red, green, blue = hex_color[1:3], hex_color[3:5], hex_color[5:7]
    return f"&H00{blue}{green}{red}"


def caption_box(plan: RenderPlan, style: CaptionStyle) -> CaptionBox:
    """As medidas do estilo neste tamanho de vídeo."""
    width, height = plan.width, plan.height
    size = max(8, round(min(width, height) * SIZE_RATIOS[style.size] * style.scale / 100))
    outline: float = max(1, round(size * OUTLINE_RATIO))
    shadow: float = 0
    if style.background is CaptionBackground.BOX:
        outline = max(2, size // 6)
    elif style.background is CaptionBackground.NONE:
        outline, shadow = 0, max(1, size // 20)
    if style.shadow is not None:
        shadow = round(size * SHADOW_REACH * style.shadow / 100, 1)
    side = SIDE_MARGIN_RATIO
    if style.animation is CaptionAnimation.BEAT:
        side = Fraction(BEAT_SIDE_MARGIN).limit_denominator(100)
    tall = height > width
    offset = Fraction(style.offset_y, 100)  # positivo desce
    edge = Fraction(2, 100)
    if style.position is CaptionPosition.TOP:
        place = max(edge, (TOP_MARGIN_TALL if tall else TOP_MARGIN) + offset)
    elif style.position is CaptionPosition.BOTTOM:
        place = max(edge, (BOTTOM_MARGIN_TALL if tall else BOTTOM_MARGIN) - offset)
    else:
        place = min(1 - MIDDLE_LIMIT, max(MIDDLE_LIMIT, Fraction(1, 2) + offset))
    return CaptionBox(
        width,
        height,
        size,
        outline,
        shadow,
        round(width * side),
        round(height * place),
        _inline(style.text_color),
        None if style.highlight is None else _inline(style.highlight),
        None if style.glow is None else _inline(style.glow),
        _inline(style.emphasis),
    )


def _style_lines(plan: RenderPlan, style: CaptionStyle, box: CaptionBox) -> list[str]:
    text = WHITE if style.text_color == "#FFFFFF" else ass_color(style.text_color)
    edge, back, border = BLACK, BLACK, 1
    if style.background is CaptionBackground.BOX:
        edge, back, border = BOX_COLOR, BOX_COLOR, 3
    elif style.background is CaptionBackground.NONE:
        back = SHADOW_COLOR
    if style.shadow is not None:
        back = SHADOW_COLOR
    vertical = box.vertical
    if style.position is CaptionPosition.MIDDLE:  # ali a margem não conta
        tall = plan.height > plan.width
        vertical = round(plan.height * (BOTTOM_MARGIN_TALL if tall else BOTTOM_MARGIN))
    spacing = f"{box.size * style.spacing / 100:g}"
    places = f"{ALIGNMENT[style.position]},{box.side},{box.side},{vertical},1"
    lines = [
        f"Style: Default,{style.font},{box.size},{text},{text},{edge},{back},0,0,0,0,100,100,"
        f"{spacing},0,{border},{box.outline},{box.shadow},{places}"
    ]
    if style.background is CaptionBackground.BOX and _by_frame(plan):
        lines.append(
            f"Style: Letras,{style.font},{box.size},{text},{text},{BLACK},{BLACK},0,0,0,0,"
            f"100,100,{spacing},0,1,0,0,{places}"
        )
    elif style.glow is not None:  # estilo próprio: com a caixa, o desfoque pegaria a caixa
        color = ass_color(style.glow)
        lines.append(
            f"Style: Brilho,{style.font},{box.size},{color},{color},{color},{color},0,0,0,0,"
            f"100,100,{spacing},0,1,{box.outline},0,{places}"
        )
    return lines


def _moves(style: CaptionStyle) -> bool:
    """Precisa dos eventos de ``captions_motion`` (senão, os da Fase 4)."""
    return (
        style.animation is not CaptionAnimation.NONE
        or style.glow is not None
        or (style.position is CaptionPosition.MIDDLE and style.offset_y != 0)
    )


def _by_frame(plan: RenderPlan) -> bool:
    """Com a caixa, uma cor fixa no meio do texto dividiria a caixa em faixas: ali a caixa e
    as letras vão em eventos separados."""
    style = plan.caption_style
    boxed = style.background is CaptionBackground.BOX
    return _moves(style) or (boxed and any(cue.emphasis for cue in plan.captions))


def ass_document(plan: RenderPlan) -> str:
    style = plan.caption_style
    width, height = plan.width, plan.height
    box = caption_box(plan, style)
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
        *_style_lines(plan, style, box),
        *(_overlay_style(plan, n, cue) for n, cue in enumerate(plan.text_overlays)),
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    rate = plan.frame_rate.as_fraction()
    for number, cue in enumerate(plan.text_overlays):  # por baixo das legendas
        text = "\\N".join(escape(line) for line in cue.overlay.text.split("\n"))
        lines.append(
            f"Dialogue: 0,{ass_time(cue.start, rate)},{ass_time(cue.end, rate)},"
            f"Sobre{number},,0,0,0,,{_anchor(plan, cue)}{text}"
        )
    moving = plan.captions if _by_frame(plan) else ()
    for cue, shared in zip(moving, shared_frames(moving), strict=True):
        for layer, start, end, name, margins, text in animated_events(
            cue, style, box, float(rate), escape, shared
        ):
            lines.append(
                f"Dialogue: {layer},{ass_time(start, rate, EARLY)},{ass_time(end, rate, EARLY)},"
                f"{name},,"
                f"{margins},,{text}"
            )
    for cue in () if _by_frame(plan) else plan.captions:
        for start, end, text in cue_events(cue, style):
            lines.append(
                f"Dialogue: 0,{ass_time(start, rate)},{ass_time(end, rate)},Default,,0,0,0,,{text}"
            )
    return "\n".join(lines) + "\n"


def _overlay_style(plan: RenderPlan, number: int, cue: OverlayCue) -> str:
    """Texto por cima: contorno preto, num dos 9 pontos, com a margem das imagens."""
    overlay = cue.overlay
    shorter = min(plan.width, plan.height)
    size = max(8, round(shorter * overlay.size / 100))
    edge = round(shorter * Fraction(4, 100))
    alpha = f"{round(255 * (100 - overlay.opacity) / 100):02X}"
    text = f"&H{alpha}{ass_color(overlay.color)[4:]}"
    outline = f"&H{alpha}000000"
    # numeração do teclado: 7 8 9 em cima, 4 5 6 no meio, 1 2 3 embaixo
    alignment = (2 - overlay.position.row) * 3 + overlay.position.column + 1
    return (
        f"Style: Sobre{number},{overlay.font},{size},{text},{text},{outline},{outline},0,0,0,0,"
        f"100,100,0,0,1,{max(1, round(size * OUTLINE_RATIO))},0,{alignment},{edge},{edge},"
        f"{edge},1"
    )


def _anchor(plan: RenderPlan, cue: OverlayCue) -> str:
    """Ponto fixo (``\\pos``): fora da regra do libass que afasta eventos que se cruzam,
    então um texto por cima nunca empurra a legenda do lugar (conferido em exportação)."""
    edge = round(min(plan.width, plan.height) * Fraction(4, 100))
    position = cue.overlay.position
    x = (edge, plan.width // 2, plan.width - edge)[position.column]
    y = (edge, plan.height // 2, plan.height - edge)[position.row]
    return f"{{\\pos({x},{y})}}"


def ass_time(frame: int, rate: Fraction, early: Fraction = Fraction(0)) -> str:
    """Centésimos para baixo: com até 99 quadros/s, a legenda cobre exatamente os quadros
    [início, fim) (o quadro n é mostrado no instante n/taxa, e a perda é menor que 10 ms)."""
    total = max(0, floor(frame * 100 / rate - early))
    hours, rest = divmod(total, 360_000)
    minutes, rest = divmod(rest, 6000)
    seconds, hundredths = divmod(rest, 100)
    return f"{hours}:{minutes:02d}:{seconds:02d}.{hundredths:02d}"


def cue_events(cue: CaptionCue, style: CaptionStyle | None = None) -> list[tuple[int, int, str]]:
    """(início, fim, texto ASS): um evento por trecho em que a palavra destacada muda."""
    style = style or CaptionStyle()
    text = cue.text.upper() if style.uppercase else cue.text
    pieces = re.split(r"(\s+)", text)
    tokens = pieces[0::2]
    timed = (cue.full or cue).words  # cortada, a legenda continua sabendo o tempo de todas
    words = timed if len(timed) == len(tokens) else ()
    highlight = None if style.highlight is None else _inline(style.highlight)
    marks = dict.fromkeys(cue.emphasis, _inline(style.emphasis))
    if not words or highlight is None:
        return [(cue.start, cue.end, _render(pieces, None, highlight, marks))]
    edges = sorted({cue.start, cue.end} | {w.start for w in words} | {w.end for w in words})
    events: list[tuple[int, int, str]] = []
    for start, end in itertools.pairwise(edges):
        if not cue.start <= start < end <= cue.end:
            continue
        active = next((i for i, w in enumerate(words) if w.start <= start < w.end), None)
        rendered = _render(pieces, active, highlight, marks)
        if events and events[-1][2] == rendered and events[-1][1] == start:
            events[-1] = (events[-1][0], end, rendered)
        else:
            events.append((start, end, rendered))
    return events


def _inline(hex_color: str) -> str:
    """Cor para ``\\c`` no texto: ``&HBBGGRR&`` (o dourado dá exatamente ``HIGHLIGHT``)."""
    return f"&H{ass_color(hex_color)[4:]}&"


def _render(
    pieces: list[str],
    active: int | None,
    highlight: str | None = HIGHLIGHT,
    marks: Mapping[int, str] = MappingProxyType({}),
) -> str:
    """``marks``: cor das palavras em destaque; a que está sendo dita fica com a cor dela."""
    out = []
    for index, piece in enumerate(pieces):
        if index % 2:  # separador
            out.append("\\N" if "\n" in piece else " ")
            continue
        color = highlight if index // 2 == active and highlight else marks.get(index // 2)
        if color is not None:
            out.append(f"{{\\c{color}}}{escape(piece)}{{\\r}}")
        else:
            out.append(escape(piece))
    return "".join(out)


def escape(text: str) -> str:
    """Texto do usuário sempre literal: chaves não abrem comandos e ``\\N`` digitado não
    quebra a linha (conferido no libass do FFmpeg 9.1)."""
    text = text.replace("\\", "\\" + _WORD_JOINER)
    return text.replace("{", "\\{").replace("}", "\\}")
