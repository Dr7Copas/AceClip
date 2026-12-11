"""Portas de preferências (implementadas por ``JsonPreferencesStore``).

Contrato: ``load_*`` nunca levanta (falhas viram valores padrão, registradas no log);
``save_*`` grava atomicamente e levanta ``OSError`` (ou subclasse) com mensagem para o
usuário quando falha.
"""

from typing import Protocol

from app.domain.preferences import AppSettings, RecentProjects


class SettingsStore(Protocol):
    def load_settings(self) -> AppSettings: ...

    def save_settings(self, settings: AppSettings) -> None: ...


class RecentProjectsStore(Protocol):
    def load_recent(self) -> RecentProjects: ...

    def save_recent(self, recent: RecentProjects) -> None: ...
