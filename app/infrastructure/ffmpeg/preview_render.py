"""Trechos com efeitos para o preview tocando: o grafo da exportação, em tamanho pequeno, num
H.264 rápido de fazer e de abrir em qualquer ponto. Ficam em cache pelo conteúdo do plano."""

import contextlib
import hashlib
import logging
import os
import tempfile
import uuid
from collections.abc import Callable
from pathlib import Path

from app.domain.export.plan import RenderError, RenderPlan
from app.infrastructure.ffmpeg.captions_ass import ass_document
from app.infrastructure.ffmpeg.process import CancelCheck, CommandError, CommandRunner
from app.infrastructure.ffmpeg.render_graph import build_graph

TIMEOUT_SECONDS = 180.0
MAX_CACHE_BYTES = 512 * 1024**2  # cerca de meia hora de efeitos; os menos usados saem antes
TAIL_FRAMES = 30  # último quadro repetido: a troca para o trecho seguinte pode atrasar um pouco
ENCODING = (
    "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-bf", "0", "-g", "30",
    "-pix_fmt", "yuv420p", "-bsf:v", "h264_metadata=video_full_range_flag=0",
)  # fmt: skip

_logger = logging.getLogger(__name__)


def plan_key(plan: RenderPlan, inputs: list[list[str]], filters: str, *extra: object) -> str:
    """Nome de cache de uma imagem ou vídeo deste plano. Usa o estado atual dos arquivos (não
    o da importação): um arquivo regravado gera outro."""
    try:
        stats = [s.path.stat() for s in plan.media_sources()]
        stats += [path.stat() for path in plan.user_files()]
    except OSError as error:
        raise RenderError("Arquivo de mídia inacessível.") from error
    # o grafo só cita o arquivo de legendas: o conteúdo entra na chave
    captions = ass_document(plan) if plan.burns_text else ""
    identity = (inputs, filters, [(st.st_size, st.st_mtime_ns) for st in stats], captions, *extra)
    return hashlib.sha256(repr(identity).encode("utf-8")).hexdigest()[:32]


def render_preview(
    ffmpeg: Path,
    runner: CommandRunner,
    write_captions: Callable[[RenderPlan, Path], object],
    plan: RenderPlan,
    folder: Path,
    check_cancelled: CancelCheck | None = None,
) -> Path:
    inputs, filters, _ = build_graph(plan)
    filters += f";\n[video]tpad=stop={TAIL_FRAMES}:stop_mode=clone[out]"
    target = folder / f"{plan_key(plan, inputs, filters, ENCODING)}.mp4"
    with contextlib.suppress(OSError):
        os.utime(target)  # usado agora: o último a sair do cache
        return target
    temporary = folder / f".{target.stem}.{uuid.uuid4().hex}.tmp.mp4"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="aceclip-preview-") as name:
            work = Path(name)
            graph = work / "filtros.txt"
            graph.write_text(filters, encoding="utf-8")
            if plan.burns_text:
                write_captions(plan, work)
            args = [str(ffmpeg), "-v", "error", "-nostdin", "-y"]
            for one in inputs:
                args += one
            args += [
                "-/filter_complex", str(graph), "-map", "[out]", *ENCODING,
                "-frames:v", str(plan.total_frames + TAIL_FRAMES),
                "-movflags", "+faststart", "-f", "mp4", str(temporary),
            ]  # fmt: skip
            result = runner(args, TIMEOUT_SECONDS, check_cancelled, cwd=work, low_priority=True)
        if result.returncode != 0 or not temporary.is_file():
            _logger.warning("Trecho do preview falhou: %s", result.stderr.strip()[-400:])
            raise RenderError("Não foi possível preparar os efeitos para o preview.")
        os.replace(temporary, target)
    except (CommandError, OSError) as error:
        raise RenderError(str(error)) from error
    finally:
        with contextlib.suppress(OSError):
            temporary.unlink(missing_ok=True)
    prune(folder)
    return target


def prune(folder: Path, limit: int = MAX_CACHE_BYTES) -> None:
    """Apaga os menos usados até caber no limite (um arquivo aberto no player fica)."""
    files = []
    for path in folder.glob("*.mp4"):
        with contextlib.suppress(OSError):
            stat = path.stat()
            if not path.name.startswith("."):
                files.append((stat.st_mtime, stat.st_size, path))
    excess = sum(size for _time, size, _path in files) - limit
    for _time, size, path in sorted(files):
        if excess <= 0:
            return
        with contextlib.suppress(OSError):
            path.unlink()
            excess -= size
