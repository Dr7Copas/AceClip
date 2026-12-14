"""Falha ao ler um arquivo de mídia, com mensagem pronta para o usuário."""

from pathlib import Path


class MediaProbeError(Exception):
    def __init__(self, message: str, path: Path | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.path = path


class ThumbnailError(Exception):
    """Não foi possível gerar a miniatura (a interface mostra um espaço reservado)."""
