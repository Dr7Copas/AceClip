"""Plano de render: o que a exportação precisa fazer, já resolvido da timeline.

Só dados imutáveis: depois de montado, editar o projeto não afeta a exportação em curso.
"""

from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from app.domain.captions import DEFAULT_CAPTION_STYLE, CaptionStyle
from app.domain.frame_rate import FrameRate
from app.domain.media import MediaSource
from app.domain.overlays import Overlay, OverlayKind
from app.domain.timeline.adjustments import Keyframe
from app.domain.timeline.effects import ClipEffect
from app.domain.timeline.layout import Stack
from app.domain.timeline.speed import Ramp, source_after


class RenderError(Exception):
    """Não foi possível exportar (mensagem pronta para o usuário)."""


@dataclass(frozen=True)
class VideoSegment:
    """``frames`` quadros de um trecho de arquivo, ou tela preta se ``media`` for None."""

    frames: int
    media: MediaSource | None = None
    source_start: Fraction = Fraction(0)
    # Fades do clipe inteiro, em quadros; ``offset`` é onde este trecho começa dentro dele.
    offset: int = 0
    clip_frames: int = 0
    fade_in: int = 0
    fade_out: int = 0
    speed: Fraction = Fraction(1)  # ``source_start`` é do arquivo; ``frames`` é da timeline
    ramp: Ramp = ()  # se houver, vale no lugar de ``speed``
    brightness: int = 0  # -100 a 100
    contrast: int = 0
    saturation: int = 0
    # keyframes (tempo no arquivo de origem); vazios = valor fixo acima
    brightness_keys: tuple[Keyframe, ...] = ()
    contrast_keys: tuple[Keyframe, ...] = ()
    saturation_keys: tuple[Keyframe, ...] = ()
    # enquadramento: zoom em % sobre o encaixe; foco (0–1000) é o ponto da imagem no centro
    zoom: int = 100
    focus_x: int = 500
    focus_y: int = 500
    zoom_keys: tuple[Keyframe, ...] = ()
    focus_x_keys: tuple[Keyframe, ...] = ()
    focus_y_keys: tuple[Keyframe, ...] = ()
    effects: tuple[ClipEffect, ...] = ()  # só os que mudam a imagem, em ordem
    stack: Stack | None = None  # dois recortes empilhados, montados antes do zoom e do foco
    blur_background: bool = False  # a imagem borrada atrás, no lugar do preto

    def source_after(self, seconds: Fraction) -> Fraction:
        """O instante do arquivo ``seconds`` de tela depois do começo do trecho."""
        return source_after(self.source_start, seconds, self.speed, self.ramp)

    @property
    def framed(self) -> bool:
        """Fora do encaixe centralizado padrão (precisa do caminho com zoom/posição)."""
        return (self.zoom, self.focus_x, self.focus_y) != (100, 500, 500) or bool(
            self.zoom_keys or self.focus_x_keys or self.focus_y_keys
        )


@dataclass(frozen=True)
class TransitionSegment:
    """Janela de um corte: ``left`` passa do seu fim e ``right`` começa antes do seu início
    (ambos com ``frames`` quadros); a mistura vai do primeiro para o segundo."""

    frames: int
    left: VideoSegment
    right: VideoSegment
    kind: str  # valor de ``TransitionKind`` ("fade", "wipe", "slide", "flash"...)
    direction: str  # "left", "right", "up" ou "down" (ignorada no fade)


@dataclass(frozen=True)
class AudioPiece:
    media: MediaSource
    stream_index: int
    source_start: Fraction
    timeline_start: Fraction  # segundos
    duration: Fraction  # na timeline; o trecho do arquivo é ``source_length``
    volume: int = 100  # %
    volume_keys: tuple[Keyframe, ...] = ()
    fade_in: Fraction = Fraction(0)  # segundos
    fade_out: Fraction = Fraction(0)
    speed: Fraction = Fraction(1)
    ramp: Ramp = ()

    @property
    def source_length(self) -> Fraction:
        end = source_after(self.source_start, self.duration, self.speed, self.ramp)
        return end - self.source_start


@dataclass(frozen=True)
class CueWord:
    start: int  # quadros do plano
    end: int
    text: str


@dataclass(frozen=True)
class CaptionCue:
    """Legenda na tela nos quadros [start, end) do plano; ``words`` (pode ser vazio) dá o
    tempo de cada palavra, na ordem do texto, para destacar a que está sendo dita."""

    start: int
    end: int
    text: str
    words: tuple[CueWord, ...] = ()
    # a legenda inteira, nos quadros deste plano (pode começar antes de 0): só quando um corte
    # tirou um pedaço dela. A animação conta daqui
    full: "CaptionCue | None" = None
    emphasis: tuple[int, ...] = ()  # posições das palavras em destaque no texto

    def moved(self, frames: int) -> "CaptionCue":
        words = tuple(CueWord(w.start + frames, w.end + frames, w.text) for w in self.words)
        return CaptionCue(self.start + frames, self.end + frames, self.text, words,
                          emphasis=self.emphasis)  # fmt: skip

    def shifted(self, origin: int, frames: int) -> "CaptionCue | None":
        """A mesma legenda num plano que começa no quadro ``origin`` e tem ``frames`` quadros."""
        start, end = max(0, self.start - origin), min(frames, self.end - origin)
        if end <= start:
            return None
        words = []
        for word in self.words:
            first = min(end, max(start, word.start - origin))
            words.append(CueWord(first, max(first, min(end, word.end - origin)), word.text))
        full = self.full
        if full is None and (start, end) != (self.start - origin, self.end - origin):
            full = self
        full = None if full is None else full.moved(-origin)
        return CaptionCue(start, end, self.text, tuple(words), full, self.emphasis)


@dataclass(frozen=True)
class OverlayCue:
    """Sobreposição na tela nos quadros [start, end) do plano."""

    start: int
    end: int
    overlay: Overlay
    # só vídeo: o arquivo, e quantos quadros dele já passaram antes deste plano
    media: MediaSource | None = None
    skipped: int = 0

    def shifted(self, origin: int, frames: int) -> "OverlayCue | None":
        start, end = max(0, self.start - origin), min(frames, self.end - origin)
        if start >= end:
            return None
        passed = max(0, origin - self.start) if self.media is not None else 0
        return OverlayCue(start, end, self.overlay, self.media, self.skipped + passed)


@dataclass(frozen=True)
class RenderPlan:
    frame_rate: FrameRate
    width: int
    height: int
    total_frames: int
    video: tuple[VideoSegment | TransitionSegment, ...]
    audio: tuple[AudioPiece, ...]
    still_index: int = 0  # quadro escolhido num plano de imagem parada
    captions: tuple[CaptionCue, ...] = ()  # gravadas sobre a imagem, por cima de tudo
    caption_style: CaptionStyle = DEFAULT_CAPTION_STYLE
    overlays: tuple[OverlayCue, ...] = ()  # na ordem de empilhamento, abaixo das legendas

    @property
    def picture_overlays(self) -> tuple[OverlayCue, ...]:
        """Imagens e vídeos por cima, na ordem de empilhamento."""
        return tuple(c for c in self.overlays if c.overlay.kind is not OverlayKind.TEXT)

    @property
    def image_overlays(self) -> tuple[OverlayCue, ...]:
        return tuple(c for c in self.overlays if c.overlay.kind is OverlayKind.IMAGE)

    @property
    def text_overlays(self) -> tuple[OverlayCue, ...]:
        return tuple(c for c in self.overlays if c.overlay.kind is OverlayKind.TEXT)

    @property
    def burns_text(self) -> bool:
        """Precisa do filtro ``ass`` (legendas ou textos por cima)."""
        return bool(self.captions or self.text_overlays)

    def user_files(self) -> tuple[Path, ...]:
        """Imagens e fontes do usuário que o plano usa (precisam existir; entram no cache)."""
        files = [c.overlay.image for c in self.image_overlays]
        files += [c.overlay.font_path for c in self.text_overlays]
        if self.captions:
            files.append(self.caption_style.font_path)
        files += self.luts
        return tuple(dict.fromkeys(path for path in files if path is not None))

    @property
    def video_pieces(self) -> tuple[VideoSegment, ...]:
        pieces: list[VideoSegment] = []
        for segment in self.video:
            if isinstance(segment, TransitionSegment):
                pieces += [segment.left, segment.right]
            else:
                pieces.append(segment)
        return tuple(pieces)

    @property
    def luts(self) -> tuple[Path, ...]:
        """Tabelas de cores usadas, sem repetição."""
        files = (effect.file for piece in self.video_pieces for effect in piece.effects)
        return tuple(dict.fromkeys(path for path in files if path is not None))

    def media_sources(self) -> tuple[MediaSource, ...]:
        """Arquivos usados, sem repetição."""
        pieces = self.video_pieces
        used = [piece.media for piece in pieces if piece.media is not None]
        used += [piece.media for piece in self.audio]
        used += [cue.media for cue in self.overlays if cue.media is not None]
        return tuple({source.media_id: source for source in used}.values())
