"""Se uma imagem ou vídeo tem canal de transparência.

O formato de cor que o ffprobe mostra não basta: um WebM VP8/VP9 aparece sem transparência e a
declara numa marca; um PNG com paleta a guarda num bloco à parte; e um WebP sem perdas aparece
sempre com ela. Nas imagens vale o que o próprio arquivo diz."""

import re
import struct
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from app.domain.media import MediaSource

_FORMATS = re.compile(r"yuva|gbrap|rgba|bgra|argb|abgr|ya\d|ayuv|vuya")
HEAD_BYTES = 64 * 1024  # o bloco tRNS vem antes da imagem


def has_alpha(source: MediaSource, document: Mapping[str, Any]) -> bool:
    video = source.info.video
    if video is None:
        return False
    if video.still:
        return _image_alpha(source.path)
    streams = document.get("streams") or []
    stream = next((s for s in streams if s.get("index") == video.index), {})
    tags = {str(k).lower(): str(v) for k, v in (stream.get("tags") or {}).items()}
    return tags.get("alpha_mode") == "1" or bool(_FORMATS.match(str(stream.get("pix_fmt", ""))))


def _image_alpha(path: Path) -> bool:
    try:
        with path.open("rb") as file:
            head = file.read(HEAD_BYTES)
    except OSError:
        return False
    if head.startswith(b"\x89PNG"):
        return head[25:26] in (b"\x04", b"\x06") or _png_has_transparent_color(head)
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        if head[12:16] == b"VP8X":
            return bool(head[20] & 0x10) if len(head) > 20 else False
        if head[12:16] == b"VP8L" and len(head) >= 25:
            return bool(int.from_bytes(head[21:25], "little") >> 28 & 1)
    return False


def _png_has_transparent_color(head: bytes) -> bool:
    position = 8
    while position + 8 <= len(head):
        length, name = struct.unpack(">I4s", head[position : position + 8])
        if name in (b"tRNS", b"IDAT"):
            return name == b"tRNS"
        position += 12 + length
    return False
