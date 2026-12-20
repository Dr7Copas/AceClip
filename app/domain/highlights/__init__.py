"""Sugestões de destaques a partir de sinais medidos na mídia (sem interface nem FFmpeg)."""

from app.domain.highlights.reactions import SpeechParams, reactions_in, score_speech
from app.domain.highlights.reactions import normalize as normalize_text
from app.domain.highlights.scoring import Highlight, HighlightParams, score_highlights
from app.domain.highlights.signals import AnalysisError, MediaSignals

__all__ = [
    "AnalysisError",
    "Highlight",
    "HighlightParams",
    "MediaSignals",
    "SpeechParams",
    "normalize_text",
    "reactions_in",
    "score_highlights",
    "score_speech",
]
