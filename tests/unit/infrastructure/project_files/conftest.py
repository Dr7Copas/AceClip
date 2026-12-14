import copy
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path

import pytest

from app.domain.media import (
    AudioStreamInfo,
    MediaFingerprint,
    MediaInfo,
    MediaSource,
    VideoStreamInfo,
)
from app.domain.project import AceClipProject, FrameRate, Resolution
from app.domain.timeline import Clip, Timeline, Track, TrackKind

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures" / "projects"
REFERENCE_V1 = FIXTURES / "v1_reference.aceclip"

VALID_DOCUMENT = {
    "format_name": "AceClip",
    "format_version": 2,
    "project_id": "6f1c2b7e-3d7a-4c39-9b1e-2a8d5f0c4e11",
    "name": "Projeto",
    "created_at": "2026-12-05T12:00:00Z",
    "modified_at": "2026-12-05T12:00:00Z",
    "frame_rate": {"numerator": 30, "denominator": 1},
    "resolution": {"width": 1920, "height": 1080},
    "media": [],
    "timeline": {"tracks": []},
}


@pytest.fixture
def valid_document():
    return copy.deepcopy(VALID_DOCUMENT)


@pytest.fixture
def v1_document(valid_document):
    """Documento como o AceClip gravava na versão 1."""
    del valid_document["media"], valid_document["timeline"]
    valid_document["format_version"] = 1
    return valid_document


REFERENCE_V2 = FIXTURES / "v2_reference.aceclip"
PROJECT_DIR = Path(r"C:\Projetos\AceClip")


def _media(media_id, path, info):
    return MediaSource(
        media_id, Path(path), MediaFingerprint(1234567, 1_796_000_000_000_000_000), info
    )


@pytest.fixture
def reference_media_project():
    """Gravação com taxa variável e duas faixas de áudio nomeadas, mais uma música em outra
    unidade, com clipes vinculados e um ``source_in`` fora da borda de um quadro."""
    game = _media(
        "11111111-1111-4111-8111-111111111111",
        r"C:\Projetos\Gravações\Partida — ação.mp4",
        MediaInfo(
            Fraction(59464, 1000),
            VideoStreamInfo(0, "hevc", 1920, 1080, FrameRate(1772000000, 29726377), True, 90),
            (
                AudioStreamInfo(1, "aac", 48000, 2, "Jogo"),
                AudioStreamInfo(2, "aac", 48000, 1, "Microfone"),
            ),
        ),
    )
    music = _media(
        "22222222-2222-4222-8222-222222222222",
        r"D:\Músicas\trilha.mp3",
        MediaInfo(Fraction(30), None, (AudioStreamInfo(0, "mp3", 44100, 2),)),
    )
    link = "33333333-3333-4333-8333-333333333333"
    source_in = Fraction(1001, 7000)
    game_id = game.media_id
    video = Clip(
        "44444444-4444-4444-8444-444444444444",
        game_id, TrackKind.VIDEO, 0, 0, 90, source_in, link,
    )  # fmt: skip
    game_audio = Clip(
        "55555555-5555-4555-8555-555555555555",
        game_id, TrackKind.AUDIO, 1, 0, 90, source_in, link,
    )  # fmt: skip
    mic = Clip(
        "66666666-6666-4666-8666-666666666666",
        game_id, TrackKind.AUDIO, 2, 0, 90, source_in, link,
    )  # fmt: skip
    song = Clip(
        "77777777-7777-4777-8777-777777777777",
        music.media_id, TrackKind.AUDIO, 0, 120, 60,
    )  # fmt: skip
    timeline = Timeline(
        (
            Track("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", TrackKind.VIDEO, (video,)),
            Track("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", TrackKind.AUDIO, (game_audio, song)),
            Track("cccccccc-cccc-4ccc-8ccc-cccccccccccc", TrackKind.AUDIO, (mic,)),
        )
    )
    return AceClipProject(
        project_id="6f1c2b7e-3d7a-4c39-9b1e-2a8d5f0c4e11",
        name="Edição — Highlights",
        created_at=datetime(2026, 12, 5, 12, 0, tzinfo=UTC),
        modified_at=datetime(2026, 12, 5, 12, 30, 15, 250000, tzinfo=UTC),
        frame_rate=FrameRate.NTSC_29_97,
        resolution=Resolution.VERTICAL_FULL_HD,
        media=(game, music),
        timeline=timeline,
    )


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


@pytest.fixture
def reference_v2_path():
    return REFERENCE_V2


@pytest.fixture
def project_dir():
    return PROJECT_DIR
