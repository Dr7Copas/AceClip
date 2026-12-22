"""Cópia de recuperação de um projeto com alterações não salvas (Etapa 7.4)."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class RecoverySnapshot:
    """Feita na thread da interface (o projeto não é seguro entre threads); gravada fora."""

    data: bytes
    name: str
    original: Path | None  # onde o usuário salvou o projeto (None: nunca salvo)
    pending_backup_version: int | None  # o original é de um formato antigo: backup ao salvar
    generation: int  # uma cópia descartada depois de feita não é gravada


@dataclass(frozen=True)
class RecoveryEntry:
    """Cópia deixada por um AceClip que não fechou direito."""

    key: str
    name: str
    original: Path | None
    pending_backup_version: int | None
    written_at: float  # segundos desde 1970
    # o original foi salvo depois desta cópia (recuperar traria uma versão mais antiga)
    original_saved_at: float | None = None

    @property
    def is_older_than_original(self) -> bool:
        return self.original_saved_at is not None and self.original_saved_at > self.written_at


class RecoveryError(Exception):
    """Cópia de recuperação ilegível (mensagem pronta para o usuário)."""
