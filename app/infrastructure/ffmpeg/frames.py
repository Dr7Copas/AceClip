"""Quadros minúsculos em cinza de um trecho curto, para medir o movimento da imagem.

Lê só o trecho pedido (``-ss`` antes da entrada), nunca a gravação inteira."""

import tempfile
from pathlib import Path

from app.domain.media import MediaSource, ThumbnailError
from app.domain.movement import HEIGHT, WIDTH
from app.infrastructure.ffmpeg.process import (
    CancelCheck,
    CommandError,
    CommandRunner,
    run_command,
)

TIMEOUT_SECONDS = 60.0


class FFmpegFrameReader:
    def __init__(self, ffmpeg: Path, runner: CommandRunner = run_command) -> None:
        self._ffmpeg = ffmpeg
        self._runner = runner

    def read(
        self,
        source: MediaSource,
        start: float,
        seconds: float,
        rate: float,
        check_cancelled: CancelCheck | None = None,
    ) -> tuple[bytes, ...]:
        if source.info.video is None:
            raise ThumbnailError(f"Sem imagem para ler: {source.display_name}")
        if not source.path.is_file():
            raise ThumbnailError(f"Arquivo não encontrado: {source.display_name}")
        try:
            with tempfile.TemporaryDirectory(prefix="aceclip-frames-") as work:
                raw = Path(work) / "quadros.gray"
                args = [
                    str(self._ffmpeg), "-v", "error", "-nostdin", "-y",
                    "-protocol_whitelist", "file", "-ss", f"{max(0.0, start):.3f}",
                    "-t", f"{seconds:.3f}", "-i", str(source.path),
                    "-map", f"0:{source.info.video.index}", "-an", "-sn",
                    "-vf", f"fps={rate:.3f},scale={WIDTH}:{HEIGHT}:flags=area,format=gray",
                    "-f", "rawvideo", str(raw),
                ]  # fmt: skip
                result = self._runner(args, TIMEOUT_SECONDS, check_cancelled)
                if result.returncode != 0 or not raw.is_file():
                    raise ThumbnailError(f"Não foi possível ler a imagem: {source.display_name}")
                data = raw.read_bytes()
        except (CommandError, OSError) as error:
            raise ThumbnailError(str(error)) from error
        size = WIDTH * HEIGHT
        return tuple(data[i : i + size] for i in range(0, len(data) - size + 1, size))
