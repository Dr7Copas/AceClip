"""Metadados de mídia via ``ffprobe`` (JSON).

Critérios (verificados com gravações reais e arquivos gerados):
- taxa variável: a taxa média difere da nominal em mais de 0,1%, ou não é informada;
- capa de álbum (``attached_pic``) não conta como vídeo;
- foto (JPG, PNG, WebP e BMP) é reconhecida pelo conteúdo; o giro da câmera (EXIF) só aparece
  no quadro, então ele é lido também. GIF e outras imagens são recusados;
- em MKV/WebM a duração só existe no nível do arquivo.
"""

import json
import logging
import os
from collections.abc import Mapping
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from typing import Any

from app.domain.errors import DomainValidationError
from app.domain.media import (
    PHOTO_DURATION,
    AudioStreamInfo,
    MediaFingerprint,
    MediaInfo,
    MediaProbeError,
    MediaSource,
    VideoStreamInfo,
    new_media_id,
)
from app.domain.project import FrameRate
from app.infrastructure.ffmpeg.alpha import has_alpha
from app.infrastructure.ffmpeg.photos import photo_reader
from app.infrastructure.ffmpeg.process import (
    CancelCheck,
    CommandError,
    CommandRunner,
    run_command,
)

PROBE_TIMEOUT_SECONDS = 30.0
VFR_TOLERANCE = Fraction(1, 1000)
_IMAGE_FORMATS = frozenset({"image2", "gif"})  # além de "*_pipe" (png_pipe, webp_pipe...)

_PHONE_IMAGES = frozenset({".heic", ".heif", ".avif"})

_IMAGE = "Este tipo de imagem não é aceito: converta para JPG ou PNG."
_INVALID = "Não é um vídeo ou áudio válido, ou o arquivo está corrompido."

_logger = logging.getLogger(__name__)


class FFprobeMediaProber:
    def __init__(
        self,
        ffprobe: Path,
        runner: CommandRunner = run_command,
        timeout: float = PROBE_TIMEOUT_SECONDS,
    ) -> None:
        self._ffprobe = ffprobe
        self._runner = runner
        self._timeout = timeout

    def probe(self, path: Path, check_cancelled: CancelCheck | None = None) -> MediaSource:
        return self._probe(path, check_cancelled)[0]

    def probe_asset(
        self, path: Path, check_cancelled: CancelCheck | None = None
    ) -> tuple[MediaSource, bool]:
        """Também diz se há canal de transparência, na mesma leitura."""
        source, document = self._probe(path, check_cancelled)
        return source, has_alpha(source, document)

    def _probe(
        self, path: Path, check_cancelled: CancelCheck | None
    ) -> tuple[MediaSource, Mapping[str, Any]]:
        path = Path(os.path.abspath(path))
        fingerprint = _fingerprint(path)
        try:
            reader = photo_reader(path)
        except OSError as error:
            raise MediaProbeError(
                f"Não foi possível ler o arquivo: {error.strerror or error}", path
            ) from error
        document = self._run(path, check_cancelled, reader)
        try:
            info = (parse_photo_info if reader else parse_media_info)(document, path)
            return MediaSource(new_media_id(), path, fingerprint, info), document
        except DomainValidationError as error:
            _logger.warning("Metadados inválidos em %s: %s", path, error)
            raise MediaProbeError(_INVALID, path) from error

    def _run(
        self, path: Path, check_cancelled: CancelCheck | None, reader: str | None
    ) -> Mapping[str, Any]:
        photo = ["-f", reader, "-show_frames", "-read_intervals", "%+#1"] if reader else []
        args = [
            str(self._ffprobe),
            "-v", "error",
            "-protocol_whitelist", "file",  # o caminho nunca é tratado como URL
            "-of", "json",
            "-show_format",
            "-show_streams",
            *photo,
            str(path),
        ]  # fmt: skip
        try:
            result = self._runner(args, self._timeout, check_cancelled)
        except CommandError as error:
            raise MediaProbeError(f"Não foi possível ler o arquivo: {error}", path) from error
        if result.returncode != 0:
            _logger.warning("ffprobe recusou %s: %s", path, result.stderr.strip()[-500:])
            raise MediaProbeError(_INVALID, path)
        try:
            document = json.loads(result.stdout)
        except json.JSONDecodeError as error:
            raise MediaProbeError(_INVALID, path) from error
        if not isinstance(document, dict):
            raise MediaProbeError(_INVALID, path)
        return document


def _fingerprint(path: Path) -> MediaFingerprint:
    try:
        if not path.is_file():
            raise MediaProbeError("Arquivo não encontrado.", path)
        stat = path.stat()
    except OSError as error:
        raise MediaProbeError(
            f"Não foi possível acessar o arquivo: {error.strerror or error}", path
        ) from error
    return MediaFingerprint(stat.st_size, max(0, stat.st_mtime_ns))


def parse_media_info(document: Mapping[str, Any], path: Path) -> MediaInfo:
    """Converte o JSON do ffprobe; levanta ``MediaProbeError`` para mídia não utilizável."""
    file_format = document.get("format") or {}
    names = str(file_format.get("format_name", "")).split(",")
    if any(name in _IMAGE_FORMATS or name.endswith("_pipe") for name in names):
        raise MediaProbeError(_IMAGE, path)
    if path.suffix.lower() in _PHONE_IMAGES:  # abre como vídeo de um ladrilho só da foto
        raise MediaProbeError(_IMAGE, path)

    streams = document.get("streams") or []
    video = next(
        (
            parsed
            for stream in streams
            if stream.get("codec_type") == "video"
            and not (stream.get("disposition") or {}).get("attached_pic")
            and (parsed := _video(stream)) is not None
        ),
        None,
    )
    audio = tuple(
        parsed
        for stream in streams
        if stream.get("codec_type") == "audio" and (parsed := _audio(stream)) is not None
    )
    if video is None and not audio:
        raise MediaProbeError("O arquivo não tem vídeo nem áudio utilizável.", path)

    duration = _seconds(file_format.get("duration")) or max(
        (_seconds(stream.get("duration")) or Fraction(0) for stream in streams),
        default=Fraction(0),
    )
    if not duration:
        raise MediaProbeError(
            "Não foi possível determinar a duração (a gravação pode estar incompleta).", path
        )
    return MediaInfo(duration, video, audio)


def parse_photo_info(document: Mapping[str, Any], path: Path) -> MediaInfo:
    video = next((v for v in map(_video, document.get("streams") or []) if v is not None), None)
    frames = document.get("frames") or []
    if video is None or not frames:
        raise MediaProbeError("Não foi possível abrir a foto: o arquivo está corrompido.", path)
    video = replace(
        video, frame_rate=None, variable_frame_rate=False, rotation=_rotation(frames[0]), still=True
    )
    return MediaInfo(PHOTO_DURATION, video)


def _video(stream: Mapping[str, Any]) -> VideoStreamInfo | None:
    width, height = stream.get("width"), stream.get("height")
    codec = stream.get("codec_name")
    if not codec or not _is_positive_int(width) or not _is_positive_int(height):
        return None
    average = _rate(stream.get("avg_frame_rate"))
    nominal = _rate(stream.get("r_frame_rate"))
    variable = average is None or (
        nominal is not None and abs(nominal - average) / nominal > VFR_TOLERANCE
    )
    frame_rate = None
    if average is not None:
        try:
            frame_rate = FrameRate(average.numerator, average.denominator)
        except DomainValidationError:  # taxa absurda declarada pelo arquivo
            variable = True
    return VideoStreamInfo(
        index=stream["index"],
        codec_name=codec,
        width=width,
        height=height,
        frame_rate=frame_rate,
        variable_frame_rate=variable,
        rotation=_rotation(stream),
    )


def _audio(stream: Mapping[str, Any]) -> AudioStreamInfo | None:
    codec, channels = stream.get("codec_name"), stream.get("channels")
    try:
        sample_rate = int(stream.get("sample_rate", 0))
    except (TypeError, ValueError):
        sample_rate = 0
    if not codec or sample_rate <= 0 or not _is_positive_int(channels):
        _logger.warning("Faixa de áudio %s ignorada: dados incompletos", stream.get("index"))
        return None
    title = str((stream.get("tags") or {}).get("title", ""))
    return AudioStreamInfo(stream["index"], codec, sample_rate, channels, title)


def _rotation(stream: Mapping[str, Any]) -> int:
    for side_data in stream.get("side_data_list") or []:
        if "rotation" in side_data:
            try:
                return round(float(side_data["rotation"]) / 90) * 90 % 360
            except (TypeError, ValueError):
                break
    return 0


def _rate(text: Any) -> Fraction | None:
    """``"30000/1001"`` -> Fraction; ``"0/0"`` ou inválido -> None."""
    try:
        value = Fraction(str(text))
    except (ValueError, ZeroDivisionError):
        return None
    return value if value > 0 else None


def _seconds(text: Any) -> Fraction | None:
    try:
        value = Fraction(str(text))  # decimal em texto: conversão exata, sem float
    except (ValueError, ZeroDivisionError):
        return None
    return value if value > 0 else None


def _is_positive_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0
