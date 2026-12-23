"""Legendas presas ao tempo da gravação (não à timeline).

Cada legenda pertence a uma mídia e guarda início e fim em milissegundos do arquivo de
origem, como os keyframes. Aparece onde esse trecho estiver na timeline: cortar, mover,
dividir ou acelerar o clipe não a desalinha. Milissegundos inteiros mantêm a comparação
exata (desfazer, "alterações não salvas") e o JSON sem arredondamento.
"""

import unicodedata
import uuid
from dataclasses import dataclass
from itertools import pairwise

from app.domain.errors import DomainValidationError

MAX_TEXT_LENGTH = 200


@dataclass(frozen=True)
class CaptionWord:
    start_ms: int
    end_ms: int
    text: str

    def __post_init__(self) -> None:
        _check_span(self.start_ms, self.end_ms, "palavra")
        if not isinstance(self.text, str) or not self.text.strip():
            raise DomainValidationError("Palavra de legenda vazia")
        object.__setattr__(self, "text", unicodedata.normalize("NFC", self.text).strip())


@dataclass(frozen=True)
class Caption:
    caption_id: str
    media_id: str
    start_ms: int
    end_ms: int
    text: str
    words: tuple[CaptionWord, ...] = ()  # vazio depois de editar o texto
    emphasis: tuple[int, ...] = ()  # posições (no texto) das palavras em destaque

    def __post_init__(self) -> None:
        for name in ("caption_id", "media_id"):
            value = getattr(self, name)
            try:
                object.__setattr__(self, name, str(uuid.UUID(value)))
            except (AttributeError, TypeError, ValueError) as error:
                raise DomainValidationError(f"Legenda sem {name} válido: {value!r}") from error
        _check_span(self.start_ms, self.end_ms, "legenda")
        if self.end_ms == self.start_ms:
            raise DomainValidationError("A legenda precisa durar mais que zero")
        object.__setattr__(self, "text", validate_caption_text(self.text))
        words = tuple(self.words)
        if any(not isinstance(w, CaptionWord) for w in words):
            raise DomainValidationError("Palavras de legenda inválidas")
        if any(w.start_ms < self.start_ms or w.end_ms > self.end_ms for w in words):
            raise DomainValidationError("Palavra fora do tempo da legenda")
        if any(b.start_ms < a.start_ms for a, b in pairwise(words)):
            raise DomainValidationError("Palavras da legenda fora de ordem")
        object.__setattr__(self, "words", words)
        marked = tuple(self.emphasis)
        if any(isinstance(i, bool) or not isinstance(i, int) for i in marked):
            raise DomainValidationError("Palavra em destaque inválida")
        if any(not 0 <= i < len(self.text.split()) for i in marked):
            raise DomainValidationError("Palavra em destaque fora do texto da legenda")
        object.__setattr__(self, "emphasis", tuple(sorted(set(marked))))


def validate_caption_text(value: object) -> str:
    if not isinstance(value, str):
        raise DomainValidationError("O texto da legenda precisa ser texto")
    lines = [" ".join(line.split()) for line in unicodedata.normalize("NFC", value).split("\n")]
    text = "\n".join(line for line in lines if line)
    if not text:
        raise DomainValidationError("A legenda não pode ficar vazia")
    if len(text) > MAX_TEXT_LENGTH:
        raise DomainValidationError(f"A legenda passa de {MAX_TEXT_LENGTH} caracteres")
    if any(unicodedata.category(c) == "Cc" and c != "\n" for c in text):
        raise DomainValidationError("A legenda contém caracteres de controle")
    return text


def new_caption_id() -> str:
    return str(uuid.uuid4())


def sorted_captions(captions: tuple[Caption, ...]) -> tuple[Caption, ...]:
    """Ordena por mídia e tempo; recusa ids repetidos e legendas sobrepostas na mesma mídia."""
    if len({c.caption_id for c in captions}) != len(captions):
        raise DomainValidationError("Legendas repetidas")
    ordered = tuple(sorted(captions, key=lambda c: (c.media_id, c.start_ms, c.caption_id)))
    for a, b in pairwise(ordered):
        if a.media_id == b.media_id and b.start_ms < a.end_ms:
            raise DomainValidationError("Duas legendas ao mesmo tempo na mesma gravação")
    return ordered


def _check_span(start: object, end: object, what: str) -> None:
    for value in (start, end):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise DomainValidationError(f"Tempo de {what} inválido: {value!r}")
    if end < start:  # type: ignore[operator]
        raise DomainValidationError(f"O fim da {what} vem antes do início")
