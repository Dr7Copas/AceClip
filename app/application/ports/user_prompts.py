"""Porta de interação com o usuário (escolher arquivos, confirmar, avisar).

A interface fornece a implementação (diálogos Qt); testes usam respostas programadas.
"""

from enum import Enum
from pathlib import Path
from typing import Protocol


class CloseDecision(Enum):
    SAVE = "save"
    DISCARD = "discard"
    CANCEL = "cancel"


class UserPrompts(Protocol):
    def ask_unsaved_changes(self, project_name: str) -> CloseDecision: ...

    def choose_project_to_open(self, start_dir: Path | None) -> Path | None: ...

    def choose_media_files(
        self, start_dir: Path | None, title: str = "Importar mídia", kind: str = "media"
    ) -> list[Path]:
        """``kind``: "media" (vídeo e áudio), "video", "image", "font", "lut" ou "preset":
        só muda o filtro."""
        ...

    def choose_folder(self, start_dir: Path | None, title: str) -> Path | None: ...

    def ask_text(self, title: str, label: str, current: str) -> str | None: ...

    def choose_export_path(self, suggested: Path) -> Path | None: ...

    def choose_save_path(self, suggested: Path) -> Path | None: ...

    def choose_preset_path(self, suggested: Path) -> Path | None:
        """Onde gravar um ``.acepreset`` exportado."""
        ...

    def confirm(self, title: str, message: str) -> bool: ...

    def show_error(self, title: str, message: str) -> None: ...
