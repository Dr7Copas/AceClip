"""Porta dos presets do usuário (implementada por ``JsonPresetStore``)."""

from pathlib import Path
from typing import Protocol

from app.domain.presets import Preset


class PresetStore(Protocol):
    def load(self) -> list[Preset]:
        """Os guardados. Um arquivo ilegível fica de fora, com aviso no log, e não é apagado."""
        ...

    def save(self, preset: Preset) -> None:
        """Cria ou substitui. Levanta ``PresetError``."""
        ...

    def delete(self, preset_id: str) -> None:
        """Levanta ``PresetError``."""
        ...

    def export(self, preset: Preset, target: Path) -> None:
        """Grava sem caminhos deste computador. Levanta ``PresetError``."""
        ...

    def read(self, path: Path) -> Preset:
        """Lê um preset de fora, com identificador novo. Os arquivos de que ele depende vêm só
        com o nome, sem pasta. Levanta ``PresetError``."""
        ...
