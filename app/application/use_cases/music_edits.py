"""Fluxo Music Edits: uma música e os clipes do usuário viram um edit nas batidas.

As etapas são as do editor (projeto, importação, análise, montagem); aqui ficam as regras
do fluxo, e a interface só as encadeia. Para um Short, o usuário escolhe o trecho da música
no próprio diálogo: o fluxo põe esse trecho no começo da timeline e monta em cima dele.
"""

import math
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from app.application.commands.timeline import AddAudioAtCursor
from app.domain.media import MediaSource
from app.domain.music import MusicMap
from app.domain.preferences import path_key
from app.domain.project import MAX_NAME_LENGTH, AceClipProject, FrameRate, Resolution

VERTICAL = Resolution.VERTICAL_FULL_HD  # Shorts, Reels e TikTok
HORIZONTAL = Resolution.FULL_HD
MIN_EXCERPT_MS = 2000
EDIT_SUFFIX = " - edit"

NEEDS_SONG_AND_CLIPS = "O edit precisa da música e de ao menos um clipe com vídeo."
SONG_WITHOUT_SOUND = "A música escolhida não tem som."
NO_BEATS_FOUND = (
    'A análise não achou batidas nessa música. Ajuste um andamento fixo em "Ajustar '
    'batidas…" e depois use "Montar nas batidas…" (menu da música na lista).'
)


def project_name_for(song: Path) -> str:
    name = " ".join(song.stem.split()) or "Music Edit"
    name = name[: MAX_NAME_LENGTH - len(EDIT_SUFFIX)].rstrip() or "Music Edit"
    return name + EDIT_SUFFIX


def media_at(project: AceClipProject, path: Path) -> MediaSource | None:
    """A mídia importada desse arquivo (com outra grafia de caminho inclusive)."""
    wanted = path_key(path)
    return next((s for s in project.media if path_key(s.path) == wanted), None)


def unavailable_reason(*reasons: str | None) -> str | None:
    """O primeiro motivo (importação, análise de música ou exportação) que impede o fluxo."""
    return next((reason for reason in reasons if reason), None)


@dataclass(frozen=True)
class Excerpt:
    """Trecho da música em ms do arquivo; ``[start_ms, end_ms)``."""

    start_ms: int
    end_ms: int


def snap_excerpt(wanted: Excerpt, music: MusicMap, duration_ms: int) -> Excerpt:
    """Encaixa o começo e o fim nas batidas mais próximas (o primeiro corte cai no início do
    edit), mantendo ao menos ``MIN_EXCERPT_MS``. Sem batidas, fica como pedido."""
    start = max(0, min(wanted.start_ms, duration_ms))
    end = max(0, min(wanted.end_ms, duration_ms))
    beats = music.beats_ms

    def nearest(moment: int) -> int:
        return min(beats, key=lambda beat: abs(beat - moment)) if beats else moment

    if start > 0:
        start = nearest(start)
    if end < duration_ms:
        end = nearest(end)
    if end - start < MIN_EXCERPT_MS:
        end = min(duration_ms, start + MIN_EXCERPT_MS)
        start = max(0, min(start, end - MIN_EXCERPT_MS))  # perto do fim: o começo recua
    return Excerpt(start, end)


def place_song(source: MediaSource, excerpt: Excerpt, frame_rate: FrameRate) -> AddAudioAtCursor:
    """O trecho da música no começo da timeline, só o som (uma música em .mp4 também)."""
    source_in = Fraction(excerpt.start_ms, 1000)
    length = Fraction(excerpt.end_ms - excerpt.start_ms, 1000)
    frames = max(1, math.floor(length * frame_rate.as_fraction()))
    return AddAudioAtCursor(
        source.media_id, 0, source_in=source_in, duration=frames, sound_only=True
    )
