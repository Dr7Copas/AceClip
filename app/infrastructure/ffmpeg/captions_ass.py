"""Legendas do plano como arquivo ASS, para o filtro ``ass`` (libass) gravar na imagem.

O estilo vem do projeto (``CaptionStyle``, Etapa 6.5). O padrão é o da Fase 4: fonte Anton
(OFL, empacotada), branca com contorno preto, e a palavra que está sendo dita em laranja
dourado. Tamanho e margens seguem a resolução, então o mesmo arquivo serve para vídeo
deitado e em pé.
"""

import itertools
import re
from fractions import Fraction

from app.domain.captions import CaptionBackground, CaptionPosition, CaptionSize, CaptionStyle
from app.domain.export.plan import CaptionCue, OverlayCue, RenderPlan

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
BOX_COLOR = "&H40000000"  # caixa preta com 25% de transparência
SHADOW_COLOR = "&H80000000"
ALIGNMENT = {CaptionPosition.BOTTOM: 2, CaptionPosition.MIDDLE: 5, CaptionPosition.TOP: 8}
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


def _style_line(plan: RenderPlan, style: CaptionStyle) -> str:
    width, height = plan.width, plan.height
    size = max(8, round(min(width, height) * SIZE_RATIOS[style.size]))
    outline = max(1, round(size * OUTLINE_RATIO))
    side = round(width * SIDE_MARGIN_RATIO)
    if style.position is CaptionPosition.TOP:
        vertical = round(height * (TOP_MARGIN_TALL if height > width else TOP_MARGIN))
    else:  # no meio a margem não conta
        vertical = round(height * (BOTTOM_MARGIN_TALL if height > width else BOTTOM_MARGIN))
    text = WHITE if style.text_color == "#FFFFFF" else ass_color(style.text_color)
    edge, back, border, shadow = BLACK, BLACK, 1, 0
    if style.background is CaptionBackground.BOX:
        edge, back, border, outline = BOX_COLOR, BOX_COLOR, 3, max(2, size // 6)
    elif style.background is CaptionBackground.NONE:
        back, outline, shadow = SHADOW_COLOR, 0, max(1, size // 20)
    return (
        f"Style: Default,{style.font},{size},{text},{text},{edge},{back},0,0,0,0,100,100,"
        f"0,0,{border},{outline},{shadow},{ALIGNMENT[style.position]},{side},{side},{vertical},1"
    )


def ass_document(plan: RenderPlan) -> str:
    style = plan.caption_style
    width, height = plan.width, plan.height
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
        _style_line(plan, style),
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
    for cue in plan.captions:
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


def ass_time(frame: int, rate: Fraction) -> str:
    """Centésimos para baixo: com até 99 quadros/s, a legenda cobre exatamente os quadros
    [início, fim) (o quadro n é mostrado no instante n/taxa, e a perda é menor que 10 ms)."""
    total = frame * 100 * rate.denominator // rate.numerator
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
    words = cue.words if len(cue.words) == len(tokens) else ()
    highlight = None if style.highlight is None else _inline(style.highlight)
    if not words or highlight is None:
        return [(cue.start, cue.end, _render(pieces, None, highlight))]
    edges = sorted({cue.start, cue.end} | {w.start for w in words} | {w.end for w in words})
    events: list[tuple[int, int, str]] = []
    for start, end in itertools.pairwise(edges):
        if not cue.start <= start < end <= cue.end:
            continue
        active = next((i for i, w in enumerate(words) if w.start <= start < w.end), None)
        rendered = _render(pieces, active, highlight)
        if events and events[-1][2] == rendered and events[-1][1] == start:
            events[-1] = (events[-1][0], end, rendered)
        else:
            events.append((start, end, rendered))
    return events


def _inline(hex_color: str) -> str:
    """Cor para ``\\c`` no texto: ``&HBBGGRR&`` (o dourado dá exatamente ``HIGHLIGHT``)."""
    return f"&H{ass_color(hex_color)[4:]}&"


def _render(pieces: list[str], active: int | None, highlight: str | None = HIGHLIGHT) -> str:
    out = []
    for index, piece in enumerate(pieces):
        if index % 2:  # separador
            out.append("\\N" if "\n" in piece else " ")
        elif index // 2 == active and highlight is not None:
            out.append(f"{{\\c{highlight}}}{escape(piece)}{{\\r}}")
        else:
            out.append(escape(piece))
    return "".join(out)


def escape(text: str) -> str:
    """Texto do usuário sempre literal: chaves não abrem comandos e ``\\N`` digitado não
    quebra a linha (conferido no libass do FFmpeg 9.1)."""
    text = text.replace("\\", "\\" + _WORD_JOINER)
    return text.replace("{", "\\{").replace("}", "\\}")
