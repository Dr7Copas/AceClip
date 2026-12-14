"""Textos de exibição para tipos do domínio (sem regras de negócio)."""

from app.domain.project import FrameRate, Resolution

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
    ("Vertical 1080×1920", Resolution.VERTICAL_FULL_HD),
    ("Quadrado 1080×1080", Resolution.SQUARE_1080),
)


def format_frame_rate(frame_rate: FrameRate) -> str:
    """Ex.: ``30 fps``, ``29,97 fps`` (vírgula decimal, pt-BR)."""
    value = frame_rate.as_float()
    text = f"{value:.0f}" if frame_rate.denominator == 1 else f"{value:.3f}".rstrip("0")
    return f"{text.replace('.', ',')} fps"


def format_resolution(resolution: Resolution) -> str:
    return f"{resolution.width}×{resolution.height}"
