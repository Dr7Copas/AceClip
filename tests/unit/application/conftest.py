import copy

import pytest

VALID_DOCUMENT = {
    "format_name": "AceClip",
    "format_version": 10,
    "project_id": "6f1c2b7e-3d7a-4c39-9b1e-2a8d5f0c4e11",
    "name": "Projeto",
    "created_at": "2026-12-05T12:00:00Z",
    "modified_at": "2026-12-05T12:00:00Z",
    "frame_rate": {"numerator": 30, "denominator": 1},
    "resolution": {"width": 1920, "height": 1080},
    "media": [],
    "timeline": {"tracks": []},
    "markers": [],
    "captions": [],
    "beat_corrections": [],
    "caption_style": {
        "font": "Anton",
        "font_file": None,
        "size": "medium",
        "position": "bottom",
        "text_color": "#FFFFFF",
        "highlight": "#F2A81D",
        "background": "outline",
        "uppercase": False,
        "animation": "none",
        "animation_speed": 100,
        "animation_intensity": 50,
        "scale": 100,
        "offset_y": 0,
        "spacing": 0,
        "glow": None,
        "shadow": None,
        "emphasis": "#FF3D3D",
    },
    "overlays": [],
}


@pytest.fixture
def valid_document():
    return copy.deepcopy(VALID_DOCUMENT)
