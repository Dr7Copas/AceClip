"""Análise musical sem interface nem FFmpeg: andamento, batidas e volume por batida."""

from app.domain.music.correction import (
    MAX_BPM_MILLI,
    MAX_OFFSET_MS,
    MIN_BPM_MILLI,
    BeatCorrection,
    corrected_beats,
    current_bpm,
    detected_tempo,
    half_beat,
    scaled_tempo,
    shifted,
    sorted_corrections,
    with_tempo,
)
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
    "MAX_BPM_MILLI",
    "MAX_OFFSET_MS",
    "MIN_BPM_MILLI",
    "SAMPLE_RATE",
    "BandLevels",
    "BeatCorrection",
    "MusicAnalysisError",
    "MusicMap",
    "analyze_levels",
    "clamp_db",
    "corrected_beats",
    "current_bpm",
    "detected_tempo",
    "half_beat",
    "scaled_tempo",
    "shifted",
    "sorted_corrections",
    "with_tempo",
]
