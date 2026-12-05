import copy
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.domain.project import AceClipProject, FrameRate, Resolution

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures" / "projects"
REFERENCE_V1 = FIXTURES / "v1_reference.aceclip"

VALID_DOCUMENT = {
    "format_name": "AceClip",
    "format_version": 1,
    "project_id": "6f1c2b7e-3d7a-4c39-9b1e-2a8d5f0c4e11",
    "name": "Projeto",
    "created_at": "2026-12-05T12:00:00Z",
    "modified_at": "2026-12-05T12:00:00Z",
    "frame_rate": {"numerator": 30, "denominator": 1},
    "resolution": {"width": 1920, "height": 1080},
}


@pytest.fixture
def valid_document():
    return copy.deepcopy(VALID_DOCUMENT)


@pytest.fixture
def reference_project():
    return AceClipProject(
        project_id="6f1c2b7e-3d7a-4c39-9b1e-2a8d5f0c4e11",
        name="Edição — Highlights",
        created_at=datetime(2026, 12, 5, 12, 0, tzinfo=UTC),
        modified_at=datetime(2026, 12, 5, 12, 30, 15, 250000, tzinfo=UTC),
        frame_rate=FrameRate.NTSC_29_97,
        resolution=Resolution.VERTICAL_FULL_HD,
    )


@pytest.fixture
def reference_v1_path():
    return REFERENCE_V1
