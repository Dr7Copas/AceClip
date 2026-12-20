"""Fala transcrita de uma mídia (base para destaques e, depois, legendas)."""

from app.domain.speech.grouping import GroupingParams, group_words
from app.domain.speech.transcript import Transcript, TranscriptSegment, TranscriptWord

__all__ = ["GroupingParams", "Transcript", "TranscriptSegment", "TranscriptWord", "group_words"]
