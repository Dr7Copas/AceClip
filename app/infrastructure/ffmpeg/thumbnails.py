"""Miniaturas (um quadro do meio do vídeo) geradas pelo ``ffmpeg`` e guardadas em cache.

A chave do cache é o caminho, o tamanho, a data do arquivo e o instante: arquivo trocado
gera miniatura nova. A rotação é aplicada pelo próprio ffmpeg (autorotate). A limpeza do
cache ainda não existe.
"""

import contextlib
import hashlib
import logging
import os
import uuid
from fractions import Fraction
from pathlib import Path

from app.domain.media import MediaSource, ThumbnailError
from app.domain.preferences import path_key
from app.infrastructure.ffmpeg.photos import photo_input
from app.infrastructure.ffmpeg.process import (
    CancelCheck,
    CommandError,
    CommandRunner,
    run_command,
)

MAX_WIDTH = 320
MAX_HEIGHT = 180
STRIP_WIDTH = 160
STRIP_HEIGHT = 90
PICTURE_SIDE = 1280
THUMBNAIL_TIMEOUT_SECONDS = 30.0
_CACHE_VERSION = 1  # mudar se os argumentos de geração mudarem

_logger = logging.getLogger(__name__)


class FFmpegThumbnailer:
    def __init__(
        self,
        ffmpeg: Path,
        cache_dir: Path,
        runner: CommandRunner = run_command,
        timeout: float = THUMBNAIL_TIMEOUT_SECONDS,
    ) -> None:
        self._ffmpeg = ffmpeg
        self._folder = cache_dir / "thumbnails"
        self._runner = runner
        self._timeout = timeout

    def frame_at(
        self, source: MediaSource, seconds: Fraction, check_cancelled: CancelCheck | None = None
    ) -> Path | None:
        """Um quadro pequeno no instante ``seconds`` (tira de miniaturas no clipe)."""
        size = (STRIP_WIDTH, STRIP_HEIGHT)
        return self._at(source, seconds, "tira", size, check_cancelled)

    def picture(
        self, source: MediaSource, seconds: Fraction, check_cancelled: CancelCheck | None = None
    ) -> Path | None:
        """Um quadro grande no instante ``seconds`` (tela de enquadramento)."""
        return self._at(source, seconds, "grande", (PICTURE_SIDE, PICTURE_SIDE), check_cancelled)

    def _at(
        self,
        source: MediaSource,
        seconds: Fraction,
        kind: str,
        size: tuple[int, int],
        check_cancelled: CancelCheck | None,
    ) -> Path | None:
        if source.info.video is None:
            return None
        try:
            stat = source.path.stat()
        except OSError:
            return None
        seconds = Fraction(0) if source.info.is_photo else seconds  # um quadro só
        target = self._folder / f"{_cache_key(source.path, stat, seconds, kind)}.jpg"
        if _is_ready(target):
            return target
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise ThumbnailError(f"Cache indisponível: {error.strerror or error}") from error
        if self._extract(source, seconds, target, check_cancelled, *size):
            return target
        raise ThumbnailError(f"Sem quadro em {float(seconds):.1f}s de {source.display_name}")

    def thumbnail(
        self, source: MediaSource, check_cancelled: CancelCheck | None = None
    ) -> Path | None:
        if source.info.video is None:
            return None
        try:
            # Estado atual do arquivo (não o da importação): arquivo regravado gera outra chave.
            stat = source.path.stat()
        except OSError:
            return None
        if not source.path.is_file():
            return None
        middle = Fraction(0) if source.info.is_photo else source.info.duration / 2
        target = self._folder / f"{_cache_key(source.path, stat, middle)}.jpg"
        if _is_ready(target):
            return target
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise ThumbnailError(f"Cache indisponível: {error.strerror or error}") from error
        # Se o meio não render quadro (ex.: áudio mais longo que o vídeo), tenta o início.
        for seconds in (middle, Fraction(0)):
            if self._extract(source, seconds, target, check_cancelled):
                return target
        raise ThumbnailError(f"Não foi possível gerar a miniatura de {source.display_name}")

    def _extract(
        self,
        source: MediaSource,
        seconds: Fraction,
        target: Path,
        check_cancelled: CancelCheck | None,
        width: int = MAX_WIDTH,
        height: int = MAX_HEIGHT,
    ) -> bool:
        # Grava num temporário e renomeia: nunca deixa miniatura pela metade no cache.
        temporary = target.with_name(f".{target.stem}.{uuid.uuid4().hex}.tmp.jpg")
        scale = (
            f"scale=w={width}:h={height}:force_original_aspect_ratio=decrease:force_divisible_by=2"
        )
        video = source.info.video
        opening = (
            photo_input(source.path, video.codec_name)
            if video.still
            else ["-protocol_whitelist", "file", "-ss", f"{float(seconds):.3f}",
                  "-i", str(source.path)]
        )  # fmt: skip
        args = [
            str(self._ffmpeg),
            "-v", "error",
            "-nostdin",
            "-y",
            *opening,
            "-map", f"0:{source.info.video.index}",
            "-frames:v", "1",
            "-vf", scale,
            "-q:v", "4",
            "-f", "image2",
            "-update", "1",
            str(temporary),
        ]  # fmt: skip
        try:
            result = self._runner(args, self._timeout, check_cancelled)
            if result.returncode != 0 or not _is_ready(temporary):
                _logger.warning(
                    "Miniatura de %s falhou em %ss: %s",
                    source.path,
                    float(seconds),
                    result.stderr.strip()[-300:],
                )
                return False
            os.replace(temporary, target)
            return True
        except (CommandError, OSError) as error:
            raise ThumbnailError(str(error)) from error
        finally:
            with contextlib.suppress(OSError):
                temporary.unlink(missing_ok=True)


def _cache_key(path: Path, stat: os.stat_result, seconds: Fraction, kind: str = "") -> str:
    identity = "|".join(
        [
            str(_CACHE_VERSION),
            path_key(path),
            str(stat.st_size),
            str(stat.st_mtime_ns),
            str(seconds),
            kind,
        ]
    )
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()[:32]


def _is_ready(path: Path) -> bool:
    try:
        return path.stat().st_size > 0
    except OSError:
        return False
