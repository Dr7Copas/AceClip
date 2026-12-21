"""Análise musical sem interface nem FFmpeg: andamento, batidas e volume por batida."""

from app.domain.music.levels import (
    BANDS,
    FLOOR_DB,
    HOP,
    SAMPLE_RATE,
    BandLevels,
    MusicAnalysisError,
    clamp_db,
)
from app.domain.music.music_map import ANALYSIS_VERSION, MusicMap, analyze_levels

__all__ = [
    "ANALYSIS_VERSION",
    "BANDS",
    "FLOOR_DB",
    "HOP",
    "SAMPLE_RATE",
    "BandLevels",
    "MusicAnalysisError",
    "MusicMap",
    "analyze_levels",
    "clamp_db",
]
