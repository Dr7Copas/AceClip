"""Palavras de destaque: guardadas pela posição no texto da legenda, e sugeridas por regras
simples (número, exclamação, palavra de uma lista curta, fala mais alta). Não há entendimento do
sentido: é uma sugestão para o usuário conferir."""

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from enum import StrEnum
from statistics import median

from app.domain.captions.model import Caption

ENOUGH = 2  # pontos para sugerir
LOUD_DB = 4  # quanto acima das outras palavras da legenda conta como fala mais alta
_NUMBER = re.compile(r"\d")
_COMMON_WORDS = """
a agora ai ali and antes aquela aquele aqui as ate bem cara com como da das de depois do dos e
ela elas ele eles em entao era essa essas esse esses esta estar este estou eu foi gente in ir is
isso isto it ja la lhe mais mano mas me menos meu minha muita muito na nao nas ne no nos o of
olha onde os ou para pela pelas pelo pelos por porque pra pro qual quando que quem se sem ser
seu sim so sua ta tambem tava te tem ter the tinha tipo to tu um uma umas uns vai vamos voce
voces vou you
"""
_COMMON = frozenset(_COMMON_WORDS.split())
_STRONG_WORDS = """
absurda absurdo acabou bilhao bilhoes campeao cem corre cuidado derrota epica epico explodiu
finalmente ganhamos ganhei ganhou gratis impossivel incrivel insana insano lendaria lendario
maior matei matou melhor menor mil milhao milhoes morreu morri nada ninguem nunca perdemos
perdeu perdi perfeita perfeito perigo pior primeira primeiro rara raro recorde ridiculo segredo
sempre socorro tudo ultima ultimo unica unico vencemos venceu venci vitoria zero
"""
_STRONG = frozenset(_STRONG_WORDS.split())


class EmphasisReason(StrEnum):
    NUMBER = "number"
    SHOUT = "shout"
    STRONG = "strong"
    LOUD = "loud"


@dataclass(frozen=True)
class EmphasisSuggestion:
    index: int  # posição da palavra no texto
    word: str
    reason: EmphasisReason


def suggest_emphasis(
    caption: Caption, loudness: Sequence[float] | None = None
) -> EmphasisSuggestion | None:
    """No máximo uma palavra por legenda. ``loudness``: dB de cada palavra do texto."""
    tokens = caption.text.split()
    normal = median(loudness) if loudness and len(loudness) == len(tokens) > 2 else None
    best: tuple[int, int] | None = None
    reasons: dict[int, EmphasisReason] = {}
    for index, token in enumerate(tokens):
        plain = _plain(token)
        if not plain or plain in _COMMON:
            continue
        points = 0
        for matches, value, reason in (
            (_NUMBER.search(token), 3, EmphasisReason.NUMBER),
            (plain in _STRONG, 3, EmphasisReason.STRONG),
            (token.rstrip("\"'”’)").endswith("!"), 2, EmphasisReason.SHOUT),
            (normal is not None and loudness[index] >= normal + LOUD_DB, 2, EmphasisReason.LOUD),
        ):
            if matches:
                points += value
                reasons.setdefault(index, reason)
        if points >= ENOUGH and (best is None or points > best[0]):
            best = (points, index)
    if best is None:
        return None
    index = best[1]
    return EmphasisSuggestion(index, tokens[index].strip(".,;:!?…\"'“”‘’()"), reasons[index])


def carried(old: str, new: str, marked: Sequence[int]) -> tuple[int, ...]:
    """As palavras marcadas de ``old`` nas posições de ``new``; a que sumiu perde a marca."""
    before, after = ([_plain(t) for t in text.split()] for text in (old, new))
    places = {
        block.a + n: block.b + n
        for block in SequenceMatcher(None, before, after, autojunk=False).get_matching_blocks()
        for n in range(block.size)
    }
    return tuple(places[i] for i in marked if i in places)


def _plain(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in decomposed if c.isalnum())
