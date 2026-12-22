"""Legendas com animação, brilho ou deslocamento no meio da tela, como eventos do ASS.

Cada quadro vira um evento, e quadros iguais seguidos viram um só. O estado sai do quadro
contado desde o início inteiro da legenda: um trecho que começa no meio dela continua o
movimento em vez de recomeçar.

A quebra de linha não pode mudar com o tamanho: a largura do texto e a das margens crescem
juntas (conferido no libass do FFmpeg 9.1). O deslocamento usa as margens do evento, menos
no meio da tela, onde o ASS ignora a margem vertical e a posição vai num ``\\pos``."""

import re
from collections.abc import Callable
from dataclasses import dataclass

from app.domain.captions import CaptionBackground, CaptionPosition, CaptionStyle
from app.domain.captions.motion import CaptionPose, caption_pose, spread_words
from app.domain.export.plan import CaptionCue

HIDDEN = 255
Escape = Callable[[str], str]


@dataclass(frozen=True)
class CaptionBox:
    """Medidas do estilo no tamanho do vídeo, em pontos."""

    width: int
    height: int
    size: int
    outline: float
    shadow: float
    side: int
    vertical: int  # margem do estilo; no meio da tela, a altura do centro
    text_color: str  # &HBBGGRR&
    highlight: str | None
    glow: str | None


def animated_events(
    cue: CaptionCue, style: CaptionStyle, box: CaptionBox, fps: float, escape: Escape
) -> list[tuple[int, int, int, str, str, str]]:
    """(camada, primeiro quadro, fim, estilo, margens do evento, texto ASS)."""
    whole = cue.full or cue
    text = cue.text.upper() if style.uppercase else cue.text
    pieces = re.split(r"(\s+)", text)
    tokens = pieces[0::2]
    timed = whole.words if len(whole.words) == len(tokens) else ()
    length = whole.end - whole.start
    starts = tuple(w.start - whole.start for w in timed) or spread_words(tokens, length)
    letters = sum(len(t) for t in tokens)
    events: list[tuple[int, int, tuple]] = []
    for frame in range(cue.start, cue.end):
        pose = caption_pose(style, frame - whole.start, length, fps, starts, letters)
        active = None
        if box.highlight is not None:
            active = next((i for i, w in enumerate(timed) if w.start <= frame < w.end), None)
        state = (pose, active)
        if events and events[-1][2] == state:
            events[-1] = (events[-1][0], frame + 1, state)
        else:
            events.append((frame, frame + 1, state))
    lines: list[tuple[int, int, int, str, str, str]] = []
    for start, end, (pose, active) in events:
        margins, place = _placement(pose, style, box)
        if box.glow is not None:
            body = place + _glow(pose, box) + _body(pieces, None, pose, style, box, escape, True)
            lines.append((0, start, end, "Brilho", margins, body))
        body = place + _size(pose, box) + _body(pieces, active, pose, style, box, escape, False)
        layer = 0 if box.glow is None else 1
        lines.append((layer, start, end, "Default", margins, body))
    return lines


def _placement(pose: CaptionPose, style: CaptionStyle, box: CaptionBox) -> tuple[str, str]:
    x, y = round(pose.x * box.size), round(pose.y * box.size)
    side = (box.width - (box.width - 2 * box.side) * pose.scale) / 2
    # margem 0 no evento quer dizer "a do estilo"
    left, right = round(side + x) or 1, round(side - x) or 1
    if style.position is CaptionPosition.MIDDLE:
        return f"{left},{right},0", f"{{\\pos({box.width // 2 + x},{box.vertical + y})}}"
    vertical = box.vertical + (y if style.position is CaptionPosition.TOP else -y)
    return f"{left},{right},{vertical or 1}", ""


def _size(pose: CaptionPose, box: CaptionBox) -> str:
    if pose.scale == 1:
        return ""
    percent = f"{pose.scale * 100:g}"
    return (
        f"{{\\fscx{percent}\\fscy{percent}\\bord{box.outline * pose.scale:.2f}"
        f"\\shad{box.shadow * pose.scale:.2f}}}"
    )


def _glow(pose: CaptionPose, box: CaptionBox) -> str:
    """Só o contorno, largo e desfocado, atrás das letras."""
    percent = f"{pose.scale * 100:g}"
    border = (box.outline + box.size * 0.10) * pose.scale
    blur = max(1.0, box.size * 0.13 * pose.scale)
    return f"{{\\fscx{percent}\\fscy{percent}\\bord{border:.2f}\\blur{blur:.2f}\\1a&HFF&}}"


def _body(
    pieces: list[str],
    active: int | None,
    pose: CaptionPose,
    style: CaptionStyle,
    box: CaptionBox,
    escape: Escape,
    glowing: bool,
) -> str:
    out = []
    left = pose.letters
    for index, piece in enumerate(pieces):
        if index % 2:
            out.append("\\N" if "\n" in piece else " ")
            continue
        word = index // 2
        shown, rest = piece, ""
        if left is not None:
            shown, rest = piece[: max(0, left)], piece[max(0, left) :]
            left -= len(piece)
        if pose.words is not None and pose.words[word] < 1:
            # as palavras à mostra vêm sempre antes: nada volta a aparecer depois desta
            out.append(_hide(HIDDEN - round(HIDDEN * pose.words[word]), style, glowing))
        colored = word == active and shown
        if colored:
            out.append(f"{{\\c{box.highlight}}}")
        out.append(escape(shown))
        if colored:  # um \r apagaria também o tamanho e as letras escondidas
            out.append(f"{{\\c{box.text_color}}}")
        if rest:
            out.append(_hide(HIDDEN, style, glowing) + escape(rest))
    return "".join(out)


def _hide(alpha: int, style: CaptionStyle, glowing: bool) -> str:
    """Esconde daqui em diante. A caixa fica inteira (só as letras somem), para não crescer
    aos pedaços; no brilho, as letras já são invisíveis."""
    value = f"&H{alpha:02X}&"
    if glowing:
        return f"{{\\3a{value}}}"
    if style.background is CaptionBackground.BOX:
        return f"{{\\1a{value}}}"
    if style.shadow is not None or style.background is CaptionBackground.NONE:
        return f"{{\\1a{value}\\3a{value}\\4a&H{max(alpha, 0x80):02X}&}}"
    return f"{{\\1a{value}\\3a{value}\\4a{value}}}"
