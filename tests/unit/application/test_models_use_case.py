"""ModelManager: de onde vem o modelo, o que pode ser removido, e os destaques seguindo
a instalação sem reiniciar."""

from pathlib import Path

import pytest

from app.application.use_cases import HighlightFinder, ModelManager
from app.domain.models import WHISPER_TURBO, ModelError


class FakeStore:
    def __init__(self, root: Path):
        self.root = root
        self.installed = None
        self.removed = []

    def location(self, spec):
        return self.root / spec.model_id / spec.file_name

    def installed_path(self, spec):
        return self.installed

    def download(self, spec, on_progress, check):
        self.installed = self.location(spec)
        return self.installed

    def install_file(self, spec, source, on_progress, check):
        self.installed = self.location(spec)
        return self.installed

    def remove(self, spec):
        self.removed.append(spec)
        self.installed = None

    def clean_partials(self, spec):
        self.cleaned = spec


def test_explicit_variable_wins_then_managed_then_development(tmp_path):
    store = FakeStore(tmp_path)
    dev, env = tmp_path / "dev.bin", tmp_path / "env.bin"
    manager = ModelManager(store, development=lambda spec: dev)
    assert manager.state(WHISPER_TURBO).path == dev
    store.download(WHISPER_TURBO, None, None)
    state = manager.state(WHISPER_TURBO)
    assert state.managed and state.path == store.location(WHISPER_TURBO)
    with_env = ModelManager(store, override=lambda spec: env, development=lambda spec: dev)
    assert with_env.state(WHISPER_TURBO).path == env


def test_only_the_managed_copy_can_be_removed(tmp_path):
    store = FakeStore(tmp_path)
    manager = ModelManager(store, development=lambda spec: tmp_path / "dev.bin")
    with pytest.raises(ModelError, match="Só a cópia instalada"):
        manager.remove(WHISPER_TURBO)
    assert store.removed == []
    manager.install_file(WHISPER_TURBO, tmp_path / "meu.bin")
    manager.remove(WHISPER_TURBO)
    assert store.removed == [WHISPER_TURBO]


def test_without_a_store_nothing_installs(tmp_path):
    manager = ModelManager(None, unavailable_reason="Sem pasta de dados.")
    assert not manager.can_install and manager.location(WHISPER_TURBO) is None
    with pytest.raises(ModelError, match="Sem pasta de dados"):
        manager.download(WHISPER_TURBO)


def test_highlights_follow_the_installation_without_restarting(tmp_path):
    store = FakeStore(tmp_path)
    manager = ModelManager(store)
    finder = HighlightFinder(
        None, "Modelo ausente.", resolve=lambda: object() if manager.path(WHISPER_TURBO) else None
    )
    assert not finder.available and finder.unavailable_reason == "Modelo ausente."
    manager.download(WHISPER_TURBO)
    assert finder.available and finder.unavailable_reason is None
    manager.remove(WHISPER_TURBO)
    assert not finder.available
