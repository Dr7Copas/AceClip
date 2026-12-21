"""Trechos de uma gravação que não servem para a montagem (sem interface nem FFmpeg)."""

from app.domain.footage.footage_map import (
    DARK_LEVEL,
    FOOTAGE_VERSION,
    STEP,
    STILL_LEVEL,
    FootageAnalysisError,
    FootageMap,
    footage_map,
)

__all__ = [
    "DARK_LEVEL",
    "FOOTAGE_VERSION",
    "STEP",
    "STILL_LEVEL",
    "FootageAnalysisError",
    "FootageMap",
    "footage_map",
]
