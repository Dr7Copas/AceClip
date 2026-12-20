from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from app.domain.models import ModelSpec

Progress = Callable[[float], None]
CancelCheck = Callable[[], None]


class ModelStore(Protocol):
    """Pasta dos modelos instalados pelo app. Erros: ``ModelError`` com mensagem pronta."""

    def installed_path(self, spec: ModelSpec) -> Path | None: ...

    def location(self, spec: ModelSpec) -> Path: ...

    def download(self, spec: ModelSpec, on_progress: Progress, check: CancelCheck) -> Path: ...

    def install_file(
        self, spec: ModelSpec, source: Path, on_progress: Progress, check: CancelCheck
    ) -> Path: ...

    def remove(self, spec: ModelSpec) -> None: ...

    def clean_partials(self, spec: ModelSpec) -> None: ...
