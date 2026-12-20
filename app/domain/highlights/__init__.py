"""Sugestões de destaques a partir de sinais medidos na mídia (sem interface nem FFmpeg)."""

from app.domain.highlights.scoring import Highlight, HighlightParams, score_highlights
from app.domain.highlights.signals import AnalysisError, MediaSignals

__all__ = [
    "AnalysisError",
    "Highlight",
    "HighlightParams",
    "MediaSignals",
    "score_highlights",
]
