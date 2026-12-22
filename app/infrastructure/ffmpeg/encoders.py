"""Codificadores de vídeo da exportação: H.264 pelo processador (``libx264``) ou pela placa
NVIDIA (``h264_nvenc``).

Os ajustes da placa foram escolhidos na Etapa 7.2 medindo VMAF contra o processador em
gravações reais de jogo: ``-cq 24`` empata ou supera ``-crf 20`` (com arquivos até ~2×
maiores) e codifica ~2,8× mais rápido. AMF (AMD) e Quick Sync (Intel) aparecem no FFmpeg,
mas não entram: sem uma placa dessas, não há como conferir a qualidade.
"""

from dataclasses import dataclass

VIDEO_CRF = 20
VIDEO_PRESET = "medium"


@dataclass(frozen=True)
class VideoEncoder:
    codec: str
    label: str  # como aparece para o usuário ("pelo processador", "pela placa de vídeo")
    options: tuple[str, ...]


PROCESSOR = VideoEncoder(
    "libx264", "pelo processador", ("-preset", VIDEO_PRESET, "-crf", str(VIDEO_CRF))
)
NVENC = VideoEncoder(
    "h264_nvenc",
    "pela placa de vídeo",
    (
        "-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", "24", "-b:v", "0",
        "-maxrate", "200M", "-bufsize", "400M", "-spatial-aq", "1",
    ),
)  # fmt: skip
