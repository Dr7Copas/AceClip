"""Interfaces (portas) que a camada de aplicação usa; implementações vêm da infraestrutura
e são ligadas em ``app/core/bootstrap.py``."""

from app.application.ports.project_store import LoadedProjectFile, ProjectStore

__all__ = ["LoadedProjectFile", "ProjectStore"]
