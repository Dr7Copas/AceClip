"""Fotos como clipes (Etapa 9.14): como abrir o arquivo e transformá-lo num trecho de vídeo.

O tipo vem do conteúdo, não do nome: é comum um PNG chamado ``.jpg``, e com o leitor certo um
``%`` no nome não vira sequência de imagens. A foto é aberta uma vez, convertida e reduzida, e
só então repetida: uma de 24 megapixels não é escalada a cada quadro."""

import json
import logging
from fractions import Fraction
from pathlib import Path

from app.domain.export.plan import RenderPlan, VideoSegment
from app.infrastructure.ffmpeg.process import CommandError, CommandRunner

_WITH_ALPHA = frozenset({"png", "webp"})
DEFAULT_MATRIX = "bt709"
UNKNOWN = "unknown"
# matriz de cor marcada no arquivo → nome dela no filtro ``scale``
_MATRICES = {
    UNKNOWN: "bt709",  # vídeo sem marcação
    "bt709": "bt709",
    "smpte170m": "smpte170m",
    "bt470bg": "bt470",
    "bt2020nc": "bt2020",
}

_logger = logging.getLogger(__name__)


def photo_reader(path: Path) -> str | None:
    """Leitor do FFmpeg para uma foto, pelos primeiros bytes; ``None`` se não for uma das
    aceitas (JPG, PNG, WebP e BMP). Levanta ``OSError``."""
    with path.open("rb") as file:
        head = file.read(16)
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg_pipe"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png_pipe"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp_pipe"
    if head[:2] == b"BM" and head[6:10] == b"\0\0\0\0":
        return "bmp_pipe"
    return None


def photo_input(path: Path, codec: str) -> list[str]:
    """``image2`` entrega o arquivo inteiro como um quadro só. Fotos de celular guardam outra
    imagem, menor, no fim do JPG (HDR, prévia); ``jpeg_pipe`` a daria como segundo quadro, e a
    mudança de tamanho refaria o grafo no meio da exportação. O decodificador vem do conteúdo."""
    return [
        "-protocol_whitelist", "file", "-f", "image2", "-pattern_type", "none",
        "-c:v", codec, "-i", str(path),
    ]  # fmt: skip


def is_photo(segment: VideoSegment) -> bool:
    return segment.media is not None and segment.media.info.is_photo


def has_photos(plan: RenderPlan) -> bool:
    return any(is_photo(piece) for piece in plan.video_pieces)


def photo_chain(plan: RenderPlan, segment: VideoSegment, matrix: str) -> str:
    """Do quadro único a um trecho com a taxa do projeto, já com vírgula no fim."""
    video = segment.media.info.video
    width, height = video.display_size
    zoom = max([segment.zoom, *(key.value for key in segment.zoom_keys)])
    fit = min(Fraction(plan.width, width), Fraction(plan.height, height))
    # nunca amplia aqui; o zoom ainda precisa dos pontos que vai mostrar
    ratio = min(Fraction(1), fit * zoom / 100)
    size = ":".join(str(max(2, round(side * ratio / 2) * 2)) for side in (width, height))
    # o que é transparente fica preto, não com a cor escondida do arquivo
    rgb = "gbrap,premultiply=inplace=1,format=gbrp" if video.codec_name in _WITH_ALPHA else "gbrp"
    rate = plan.frame_rate
    return (
        f"format={rgb},scale={size}:out_color_matrix={_MATRICES[matrix]}:out_range=tv,"
        f"format=yuv444p,setparams=colorspace={matrix},loop=loop={segment.frames}:size=1,"
        f"settb={rate.denominator}/{rate.numerator},setpts=N,"
        f"fps={rate.numerator}/{rate.denominator},"
    )


class MatrixReader:
    """Com que matriz de cor entram as fotos de um plano: a do primeiro vídeo dele, inclusive
    "sem marcação".

    Com marcações diferentes, o FFmpeg converteria sozinho as cores de um dos clipes. São as
    fotos que se adaptam: os vídeos saem como sairiam sem elas."""

    def __init__(self, ffmpeg: Path, runner: CommandRunner) -> None:
        self._ffprobe = ffmpeg.with_name(ffmpeg.name.replace("ffmpeg", "ffprobe"))
        self._runner = runner
        self._known: dict[Path, str] = {}

    def of(self, plan: RenderPlan) -> str | None:
        """``None`` num plano sem fotos (o grafo fica como sempre foi)."""
        if not has_photos(plan):
            return None
        pieces = (p for p in plan.video_pieces if p.media is not None and not is_photo(p))
        first = next(pieces, None)
        if first is None:
            return DEFAULT_MATRIX
        path = first.media.path
        if path not in self._known:
            self._known[path] = self._read(path, first.media.info.video.index)
        return self._known[path]

    def _read(self, path: Path, index: int) -> str:
        args = [
            str(self._ffprobe), "-v", "error", "-protocol_whitelist", "file",
            "-show_entries", "stream=index,color_space", "-of", "json", str(path),
        ]  # fmt: skip
        try:
            result = self._runner(args, 30.0, None)
            streams = json.loads(result.stdout)["streams"]
            found = next(s.get("color_space") for s in streams if s["index"] == index)
        except (CommandError, ValueError, KeyError, TypeError, StopIteration) as error:
            _logger.warning("Matriz de cor de %s desconhecida: %r", path, error)
            return DEFAULT_MATRIX
        found = found or UNKNOWN
        return found if found in _MATRICES else DEFAULT_MATRIX
