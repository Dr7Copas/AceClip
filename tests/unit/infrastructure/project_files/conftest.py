import copy
from dataclasses import replace
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path

import pytest

from app.domain.captions import (
    Caption,
    CaptionAnimation,
    CaptionBackground,
    CaptionPosition,
    CaptionSize,
    CaptionStyle,
    CaptionWord,
)
from app.domain.media import (
    AudioStreamInfo,
    MediaFingerprint,
    MediaInfo,
    MediaSource,
    VideoStreamInfo,
)
from app.domain.music import BeatCorrection
from app.domain.overlays import Overlay, OverlayBlend, OverlayKind, OverlayPosition
from app.domain.project import AceClipProject, FrameRate, Marker, Resolution
from app.domain.timeline import (
    AnimatedValue,
    Clip,
    ClipEffect,
    Crop,
    Direction,
    EffectKind,
    Interpolation,
    Keyframe,
    SpeedPoint,
    Stack,
    Timeline,
    Track,
    TrackKind,
    Transition,
    TransitionKind,
)

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures" / "projects"
REFERENCE_V1 = FIXTURES / "v1_reference.aceclip"

VALID_DOCUMENT = {
    "format_name": "AceClip",
    "format_version": 12,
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


@pytest.fixture
def v1_document(valid_document):
    """Documento como o AceClip gravava na versão 1."""
    del valid_document["media"], valid_document["timeline"], valid_document["markers"]
    del valid_document["captions"], valid_document["beat_corrections"]
    del valid_document["caption_style"], valid_document["overlays"]
    valid_document["format_version"] = 1
    return valid_document


REFERENCE_V2 = FIXTURES / "v2_reference.aceclip"
REFERENCE_V3 = FIXTURES / "v3_reference.aceclip"
REFERENCE_V4 = FIXTURES / "v4_reference.aceclip"
REFERENCE_V5 = FIXTURES / "v5_reference.aceclip"
REFERENCE_V6 = FIXTURES / "v6_reference.aceclip"
REFERENCE_V7 = FIXTURES / "v7_reference.aceclip"
REFERENCE_V8 = FIXTURES / "v8_reference.aceclip"
REFERENCE_V9 = FIXTURES / "v9_reference.aceclip"
REFERENCE_V10 = FIXTURES / "v10_reference.aceclip"
REFERENCE_V11 = FIXTURES / "v11_reference.aceclip"
REFERENCE_V12 = FIXTURES / "v12_reference.aceclip"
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
def reference_v3_project(reference_media_project):
    """A referência v2 com tudo o que a v3 acrescenta: velocidade até o fim exato da mídia,
    transição com sobra, keyframes, fades, cor, opções de trilha e marcador."""
    base = reference_media_project
    game, _music = base.media
    video_track, audio_track, mic_track = base.timeline.tracks
    (video,), (game_audio, song), (mic,) = video_track.clips, audio_track.clips, mic_track.clips
    rate = base.frame_rate

    color = AnimatedValue(
        -10,
        (
            Keyframe(Fraction(1, 2), 20, Interpolation.HOLD),
            Keyframe(Fraction(3, 2), -30),
        ),
    )
    video = replace(
        video, brightness=color, contrast=AnimatedValue(15), saturation=AnimatedValue(-100),
        fade_in=5, transition_out=Transition(TransitionKind.WIPE, 8, Direction.UP),
    )  # fmt: skip
    second = Clip(
        "88888888-8888-4888-8888-888888888888", game.media_id, TrackKind.VIDEO, 0, 90, 30,
        Fraction(20), fade_out=10,
    )  # fmt: skip
    volume = AnimatedValue(80, (Keyframe(Fraction(1), 0), Keyframe(Fraction(2), 200)))
    game_audio = replace(game_audio, volume=volume)
    mic = replace(mic, volume=AnimatedValue(150))
    # 1,5x terminando exatamente no fim da música (30 s)
    fast = Fraction(3, 2)
    song = replace(
        song, duration=60, speed=fast, source_in=30 - Fraction(60) / rate.as_fraction() * fast
    )
    timeline = Timeline(
        (
            replace(video_track, clips=(video, second), locked=True),
            replace(audio_track, clips=(game_audio, song)),
            replace(mic_track, clips=(mic,), muted=True),
            Track("dddddddd-dddd-4ddd-8ddd-dddddddddddd", TrackKind.VIDEO, hidden=True),
        )
    )
    marker = Marker("99999999-9999-4999-8999-999999999999", 45, "Ação — combo", "#e0603f")
    return AceClipProject(
        project_id=base.project_id,
        name=base.name,
        created_at=base.created_at,
        modified_at=base.modified_at,
        frame_rate=base.frame_rate,
        resolution=base.resolution,
        media=base.media,
        timeline=timeline,
        markers=(marker,),
    )


@pytest.fixture
def reference_v3_path():
    return REFERENCE_V3


@pytest.fixture
def reference_v4_project(reference_v3_project):
    """A referência v3 com o que a v4 acrescenta: zoom animado (com HOLD) e foco no vídeo."""
    project = reference_v3_project
    video_track, *others = project.timeline.tracks
    video, second = video_track.clips
    zoom = AnimatedValue(
        316, (Keyframe(Fraction(1, 2), 150, Interpolation.HOLD), Keyframe(Fraction(3, 2), 400))
    )
    video = replace(video, zoom=zoom, focus_x=AnimatedValue(250, (Keyframe(Fraction(1), 750),)))
    second = replace(second, focus_y=AnimatedValue(0))
    timeline = Timeline((replace(video_track, clips=(video, second)), *others))
    return replace(project, timeline=timeline)


@pytest.fixture
def reference_v4_path():
    return REFERENCE_V4


@pytest.fixture
def reference_v5_project(reference_v4_project):
    """A referência v4 com legendas (texto inventado): uma com palavras, outra editada."""
    project = reference_v4_project
    game = project.timeline.tracks[0].clips[0].media_id
    words = (CaptionWord(20000, 20400, "Que"), CaptionWord(20400, 21100, "jogada!"))
    captions = (
        Caption("aaaa0000-0000-4000-8000-000000000001", game, 20000, 21100, "Que jogada!", words),
        Caption("aaaa0000-0000-4000-8000-000000000002", game, 21500, 23250,
                "Vamos nessa —\n2º round"),
    )  # fmt: skip
    return replace(project, captions=captions)


@pytest.fixture
def reference_v5_path():
    return REFERENCE_V5


@pytest.fixture
def reference_v6_project(reference_v5_project):
    """A referência v5 com correções de batidas (valores inventados): uma só deslocada,
    outra com andamento fixo."""
    project = reference_v5_project
    first, second = (source.media_id for source in project.media[:2])
    corrections = (
        BeatCorrection(first, offset_ms=-35),
        BeatCorrection(second, offset_ms=250, bpm_milli=128_500, anchor_ms=410),
    )
    return replace(project, beat_corrections=corrections)


@pytest.fixture
def reference_v6_path():
    return REFERENCE_V6


@pytest.fixture
def reference_v7_project(reference_v6_project):
    """A referência v6 com um tipo de transição que só a v7 aceita (clarão)."""
    project = reference_v6_project
    video_track, *others = project.timeline.tracks
    first, *rest = video_track.clips
    first = replace(first, transition_out=Transition(TransitionKind.FLASH, 8, Direction.LEFT))
    timeline = Timeline((replace(video_track, clips=(first, *rest)), *others))
    return replace(project, timeline=timeline)


@pytest.fixture
def reference_v7_path():
    return REFERENCE_V7


@pytest.fixture
def reference_v8_project(reference_v7_project):
    """A referência v7 com um estilo de legenda diferente do padrão em todos os campos."""
    style = CaptionStyle(
        "Impact", CaptionSize.LARGE, CaptionPosition.TOP, "#FFE600", None,
        CaptionBackground.BOX, True,
    )  # fmt: skip
    return replace(reference_v7_project, caption_style=style)


@pytest.fixture
def reference_v8_path():
    return REFERENCE_V8


@pytest.fixture
def reference_v9_project(reference_v8_project):
    """A referência v8 com fonte do usuário nas legendas, um logo e um texto por cima."""
    font = PROJECT_DIR / "fontes" / "MinhaFonte.ttf"
    style = replace(reference_v8_project.caption_style, font="Minha Fonte", font_path=font)
    overlays = (
        Overlay("0b6d6a52-4f7e-4c8b-9a51-3f1d2e7c8a01", OverlayKind.IMAGE, 0, 300,
                OverlayPosition.TOP_RIGHT, 12, 80, image=PROJECT_DIR / "logos" / "logo.png"),
        Overlay("0b6d6a52-4f7e-4c8b-9a51-3f1d2e7c8a02", OverlayKind.TEXT, 30, 90,
                OverlayPosition.BOTTOM_LEFT, 6, 100, text="Inscreva-se!", font="Minha Fonte",
                font_path=font, color="#ffe600"),
    )  # fmt: skip
    return replace(reference_v8_project, caption_style=style, overlays=overlays)


@pytest.fixture
def reference_v9_path():
    return REFERENCE_V9


@pytest.fixture
def reference_v10_project(reference_v9_project):
    """A referência v9 com tudo o que a v10 acrescenta, sem nenhum valor neutro."""
    project = reference_v9_project
    photo = _media(
        "aaaa1111-1111-4111-8111-111111111111",
        PROJECT_DIR / "fotos" / "capa.png",
        MediaInfo(Fraction(3600), VideoStreamInfo(0, "png", 1200, 800, None, False, 0, True)),
    )
    smoke = _media(
        "aaaa2222-2222-4222-8222-222222222222",
        PROJECT_DIR / "efeitos" / "fumaça.mov",
        MediaInfo(Fraction(5, 2), VideoStreamInfo(0, "qtrle", 1920, 1080, FrameRate(30))),
    )
    video_track, *others = project.timeline.tracks
    first, second = video_track.clips
    effects = (
        ClipEffect(EffectKind.LUT, AnimatedValue(80), file=PROJECT_DIR / "cores" / "filme.cube"),
        ClipEffect(
            EffectKind.SHAKE,
            AnimatedValue(30, (Keyframe(Fraction(1), 0), Keyframe(Fraction(5, 4), 90))),
            speed=150,
        ),
    )
    first = replace(
        first, effects=effects, transition_out=Transition(TransitionKind.WHIP, 8, Direction.UP)
    )
    still = Clip(
        "aaaa3333-3333-4333-8333-333333333333", photo.media_id, TrackKind.VIDEO, 0, 120, 60,
        Fraction(1800),
    )  # fmt: skip
    ramped = Clip(
        "aaaa4444-4444-4444-8444-444444444444", first.media_id, TrackKind.VIDEO,
        first.stream_index, 200, 20,
        ramp=(SpeedPoint(Fraction(1, 3), 100), SpeedPoint(Fraction(3, 4), 35)),
    )  # fmt: skip
    timeline = Timeline((replace(video_track, clips=(first, second, still, ramped)), *others))
    style = replace(
        project.caption_style, animation=CaptionAnimation.BOUNCE, animation_speed=150,
        animation_intensity=80, scale=120, offset_y=-10, spacing=5, glow="#00e5ff", shadow=40,
        emphasis="#00E676",
    )  # fmt: skip
    overlay = Overlay(
        "0b6d6a52-4f7e-4c8b-9a51-3f1d2e7c8a03", OverlayKind.VIDEO, 10, 160, opacity=70,
        media_id=smoke.media_id, source_in=Fraction(1, 3), loop=True,
        blend=OverlayBlend.SCREEN, fill=True,
    )  # fmt: skip
    return replace(
        project,
        media=(*project.media, photo, smoke),
        timeline=timeline,
        captions=tuple(
            replace(c, emphasis=(1,)) if n == 0 else c for n, c in enumerate(project.captions)
        ),
        caption_style=style,
        overlays=(*project.overlays, overlay),
    )


@pytest.fixture
def reference_v10_path():
    return REFERENCE_V10


@pytest.fixture
def reference_v11_project(reference_v10_project):
    """A referência v10 com um clipe empilhado."""
    video, *others = reference_v10_project.timeline.tracks
    first, *rest = video.clips
    stack = Stack(Crop(150, 300, 2700, 2688), Crop(2650, 0, 4704, 10_000), 296)
    video = replace(video, clips=(replace(first, stack=stack), *rest))
    return replace(reference_v10_project, timeline=Timeline((video, *others)))


@pytest.fixture
def reference_v11_path():
    return REFERENCE_V11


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


@pytest.fixture
def reference_v12_project(reference_v11_project):
    """A referência v11 com um clipe de fundo borrado."""
    video, *others = reference_v11_project.timeline.tracks
    *rest, last = video.clips
    video = replace(video, clips=(*rest, replace(last, blur_background=True)))
    return replace(reference_v11_project, timeline=Timeline((video, *others)))


@pytest.fixture
def reference_v12_path():
    return REFERENCE_V12
