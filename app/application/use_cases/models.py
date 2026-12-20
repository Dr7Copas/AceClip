"""Modelos de IA: o que está instalado, de onde vem, instalar (baixar ou de um arquivo) e
remover. O consentimento para baixar é pedido pela interface antes de ``download``."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from app.application.ports.model_store import ModelStore
from app.domain.models import ModelError, ModelSpec

Lookup = Callable[[ModelSpec], Path | None]

MANAGED = "Instalado pelo AceClip"
OVERRIDE = "Definido pela variável ACECLIP_WHISPER_MODEL"
DEVELOPMENT = "Cópia da pasta models/ do código-fonte (desenvolvimento)"


@dataclass(frozen=True)
class ModelState:
    spec: ModelSpec
    path: Path | None  # o arquivo que o app usa; None = não instalado
    origin: str = ""
    managed: bool = False  # só a cópia instalada pelo app pode ser removida por ele

    @property
    def installed(self) -> bool:
        return self.path is not None


class ModelManager:
    def __init__(
        self,
        store: ModelStore | None,
        *,
        override: Lookup = lambda spec: None,
        development: Lookup = lambda spec: None,
        unavailable_reason: str = "",
    ) -> None:
        self._store = store
        self._override = override
        self._development = development
        self.unavailable_reason = unavailable_reason

    @property
    def can_install(self) -> bool:
        return self._store is not None

    def state(self, spec: ModelSpec) -> ModelState:
        """Ordem: variável de ambiente (explícita) → instalado pelo app → pasta de
        desenvolvimento."""
        if (path := self._override(spec)) is not None:
            return ModelState(spec, path, OVERRIDE)
        if self._store is not None and (path := self._store.installed_path(spec)) is not None:
            return ModelState(spec, path, MANAGED, managed=True)
        if (path := self._development(spec)) is not None:
            return ModelState(spec, path, DEVELOPMENT)
        return ModelState(spec, None)

    def location(self, spec: ModelSpec) -> Path | None:
        return None if self._store is None else self._store.location(spec)

    def path(self, spec: ModelSpec) -> Path | None:
        return self.state(spec).path

    def download(
        self,
        spec: ModelSpec,
        on_progress: Callable[[float], None] = lambda fraction: None,
        check_cancelled: Callable[[], None] = lambda: None,
    ) -> Path:
        """Roda em background, depois do consentimento do usuário."""
        return self._require_store().download(spec, on_progress, check_cancelled)

    def install_file(
        self,
        spec: ModelSpec,
        source: Path,
        on_progress: Callable[[float], None] = lambda fraction: None,
        check_cancelled: Callable[[], None] = lambda: None,
    ) -> Path:
        return self._require_store().install_file(spec, source, on_progress, check_cancelled)

    def remove(self, spec: ModelSpec) -> None:
        if not self.state(spec).managed:
            raise ModelError("Só a cópia instalada pelo AceClip pode ser removida por aqui.")
        self._require_store().remove(spec)

    def clean_partials(self, specs: tuple[ModelSpec, ...]) -> None:
        """Na abertura: um download interrompido à força não deixa centenas de MB para trás."""
        if self._store is not None:
            for spec in specs:
                self._store.clean_partials(spec)

    def _require_store(self) -> ModelStore:
        if self._store is None:
            raise ModelError(self.unavailable_reason or "Instalação de modelos indisponível.")
        return self._store
