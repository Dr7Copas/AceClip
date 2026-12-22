"""Textos de exibição para tipos do domínio (sem regras de negócio)."""

from fractions import Fraction

from app.domain.media import MediaInfo
from app.domain.project import FrameRate, Resolution
from app.domain.timing import frames_to_seconds

FRAME_RATE_CHOICES: tuple[FrameRate, ...] = (
    FrameRate.NTSC_23_976,
    FrameRate.FILM_24,
    FrameRate.PAL_25,
    FrameRate.NTSC_29_97,
    FrameRate.FPS_30,
    FrameRate.PAL_50,
    FrameRate.NTSC_59_94,
    FrameRate.FPS_60,
    FrameRate.FPS_120,
    FrameRate.FPS_144,
    FrameRate.FPS_240,
)

RESOLUTION_CHOICES: tuple[tuple[str, Resolution], ...] = (
    ("Full HD 1080p", Resolution.FULL_HD),
    ("HD 720p", Resolution.HD_720),
    ("QHD 1440p", Resolution.QHD),
    ("4K UHD", Resolution.UHD_4K),
    ("Vertical — Shorts, TikTok, Reels", Resolution.VERTICAL_FULL_HD),
    ("Quadrado 1080×1080", Resolution.SQUARE_1080),
)


SPEED_CHOICES: tuple[Fraction, ...] = tuple(
    Fraction(text) for text in ("1/4", "1/2", "3/4", "1", "5/4", "3/2", "2", "3", "4")
)


def format_speed(speed: Fraction) -> str:
    """Ex.: ``1,5x``, ``0,25x``."""
    return f"{float(speed):.2f}".rstrip("0").rstrip(".").replace(".", ",") + "x"


def format_frame_rate(frame_rate: FrameRate) -> str:
    """Ex.: ``30 fps``, ``29,97 fps`` (vírgula decimal, pt-BR)."""
    value = frame_rate.as_float()
    text = f"{value:.0f}" if frame_rate.denominator == 1 else f"{value:.3f}".rstrip("0")
    return f"{text.replace('.', ',')} fps"


def format_resolution(resolution: Resolution) -> str:
    return f"{resolution.width}×{resolution.height}"


def format_duration(seconds: Fraction) -> str:
    """``m:ss`` ou ``h:mm:ss`` (segundos truncados)."""
    total = int(seconds)
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def describe_media(info: MediaInfo) -> str:
    """Resumo de uma linha, ex.: ``1:19 · 1920×1080 · 30 fps · áudio estéreo``."""
    video = info.video
    if info.is_photo:
        width, height = video.display_size
        return f"Foto · {width}×{height}"
    parts = [format_duration(info.duration)]
    if video is not None:
        width, height = video.display_size
        parts.append(f"{width}×{height}")
        if video.variable_frame_rate:
            parts.append("taxa variável")
        elif video.frame_rate is not None:
            parts.append(format_frame_rate(video.frame_rate))
    if not info.audio:
        parts.append("sem áudio")
    elif len(info.audio) > 1:
        parts.append(f"{len(info.audio)} faixas de áudio")
    elif video is None:
        parts.append("áudio")
    else:
        parts.append("com áudio")
    return " · ".join(parts)


def format_clock(seconds: Fraction) -> str:
    """``m:ss,cc`` (ou ``h:mm:ss,cc``), truncado nos centésimos."""
    seconds_total, centis = divmod(int(seconds * 100), 100)
    minutes, secs = divmod(seconds_total, 60)
    hours, minutes = divmod(minutes, 60)
    clock = f"{hours}:{minutes:02d}" if hours else str(minutes)
    return f"{clock}:{secs:02d},{centis:02d}"


def format_position(frame: int, frame_rate: FrameRate) -> str:
    """Tempo exato e número do quadro, ex.: ``0:12,40 · quadro 372``."""
    return f"{format_clock(frames_to_seconds(frame, frame_rate))} · quadro {frame}"
