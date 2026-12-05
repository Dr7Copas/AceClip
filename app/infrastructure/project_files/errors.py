"""Erros ao salvar ou abrir arquivos ``.aceclip``.

As mensagens são escritas para serem mostradas ao usuário.
"""

from pathlib import Path


class ProjectStorageError(Exception):
    def __init__(self, message: str, path: Path | None = None) -> None:
        super().__init__(message)
        self.path = path


class ProjectNotFoundError(ProjectStorageError):
    """O arquivo não existe ou não é um arquivo."""


class ProjectReadError(ProjectStorageError):
    """O arquivo existe, mas não pôde ser lido (permissão, disco, tamanho)."""


class ProjectFormatError(ProjectStorageError):
    """O conteúdo não é um projeto AceClip válido."""


class UnsupportedProjectVersionError(ProjectFormatError):
    """Projeto criado por uma versão mais nova (ou desconhecida) do formato."""

    def __init__(self, message: str, path: Path | None, version: object) -> None:
        super().__init__(message, path)
        self.version = version


class ProjectWriteError(ProjectStorageError):
    """Não foi possível gravar o arquivo; o arquivo anterior, se existia, foi preservado."""
