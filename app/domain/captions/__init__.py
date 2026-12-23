"""Legendas do projeto (presas ao tempo da gravação) e onde aparecem na timeline."""

from app.domain.captions.build import CaptionParams, captions_from_transcript, edit_text, retime
from app.domain.captions.emphasis import EmphasisReason, EmphasisSuggestion, suggest_emphasis
from app.domain.captions.model import (
    MAX_TEXT_LENGTH,
    Caption,
    CaptionWord,
    new_caption_id,
    sorted_captions,
    validate_caption_text,
)
from app.domain.captions.placement import (
    MIN_VISIBLE_MS,
    PlacedCaption,
    PlacedWord,
    captions_on_timeline,
)
from app.domain.captions.style import (
    CAPTION_FONTS,
    DEFAULT_CAPTION_STYLE,
    CaptionAnimation,
    CaptionBackground,
    CaptionPosition,
    CaptionSize,
    CaptionStyle,
)

__all__ = [
    "CAPTION_FONTS",
    "DEFAULT_CAPTION_STYLE",
    "MAX_TEXT_LENGTH",
    "MIN_VISIBLE_MS",
    "Caption",
    "CaptionAnimation",
    "CaptionBackground",
    "CaptionParams",
    "CaptionPosition",
    "CaptionSize",
    "CaptionStyle",
    "CaptionWord",
    "EmphasisReason",
    "EmphasisSuggestion",
    "PlacedCaption",
    "PlacedWord",
    "captions_from_transcript",
    "captions_on_timeline",
    "edit_text",
    "new_caption_id",
    "retime",
    "sorted_captions",
    "suggest_emphasis",
    "validate_caption_text",
]
