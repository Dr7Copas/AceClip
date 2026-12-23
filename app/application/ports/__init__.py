"""Interfaces (portas) que a camada de aplicação usa; implementações vêm da infraestrutura
(ou da interface, no caso de ``UserPrompts``) e são ligadas em ``app/core/bootstrap.py``."""

from app.application.ports.cache_store import CacheStore, CacheUsage
from app.application.ports.frame_reader import FrameReader
from app.application.ports.media_analysis import MediaAnalyzer
from app.application.ports.media_prober import MediaProber
from app.application.ports.model_store import ModelStore
from app.application.ports.music_analysis import MusicAnalyzer
from app.application.ports.preferences_store import RecentProjectsStore, SettingsStore
from app.application.ports.preset_store import PresetStore
from app.application.ports.project_store import LoadedProjectFile, ProjectStore
from app.application.ports.recovery_store import RecoveryStore
from app.application.ports.render_engine import RenderEngine
from app.application.ports.thumbnails import ThumbnailProvider
from app.application.ports.transcription import Transcriber
from app.application.ports.user_prompts import CloseDecision, UserPrompts
from app.application.ports.waveforms import PEAKS_PER_SECOND, WaveformProvider

__all__ = [
    "PEAKS_PER_SECOND",
    "CacheStore",
    "CacheUsage",
    "CloseDecision",
    "FrameReader",
    "LoadedProjectFile",
    "MediaAnalyzer",
    "MediaProber",
    "ModelStore",
    "MusicAnalyzer",
    "PresetStore",
    "ProjectStore",
    "RecentProjectsStore",
    "RecoveryStore",
    "RenderEngine",
    "SettingsStore",
    "ThumbnailProvider",
    "Transcriber",
    "UserPrompts",
    "WaveformProvider",
]
