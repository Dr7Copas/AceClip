"""Fotos como clipes, gravadas de verdade (9.14): cor igual à do arquivo ao lado de qualquer
vídeo, giro do celular, transparência, transições, zoom, e o mesmo no preview e parado."""

import struct
import subprocess
from dataclasses import replace
from fractions import Fraction

import pytest
from PySide6.QtGui import QColor, QImage, QPainter
from tests.integration.test_overlays_real import H, W, pixel, rgb_frames
from tests.integration.test_render_real import binaries, make

from app.application.commands.timeline import (
    AddManyToTimeline,
    AddMediaToTimeline,
    SetEffects,
    SetTransition,
    SplitClip,
    TrimClipEnd,
    TrimClipStart,
    execute,
)
from app.application.use_cases import ExportService, build_render_plan, build_still_plan
from app.application.use_cases.effect_preview import chunk_plan, effect_chunks
from app.domain.export.plan import RenderError
from app.domain.media import PHOTO_START, MediaProbeError
from app.domain.project import AceClipProject, FrameRate, Resolution
from app.domain.timeline import (
    AnimatedValue,
    ClipEffect,
    EffectKind,
    Keyframe,
    Timeline,
    Transition,
    TransitionKind,
)
from app.infrastructure.ffmpeg import FFmpegRenderer, FFmpegThumbnailer, FFprobeMediaProber

__all__ = ["binaries", "make"]
pytestmark = pytest.mark.integration
RED, BLUE = QColor(200, 60, 60), QColor(60, 60, 200)


def picture(path, width=400, height=300, left=BLUE, right=RED, kind="PNG"):
    """Metade de cada cor."""
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(right)
    painter = QPainter(image)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
    painter.fillRect(0, 0, width // 2, height, left)
    painter.end()
    assert image.save(str(path), kind, 100)
    return path


def with_exif(path, orientation):
    data = path.read_bytes()
    tag = b"Exif\0\0II*\0" + struct.pack("<IHHHIHHI", 8, 1, 0x112, 3, 1, orientation, 0, 0)
    path.write_bytes(data[:2] + b"\xff\xe1" + struct.pack(">H", len(tag) + 2) + tag + data[2:])
    return path


def project_of(binaries, *paths, size=(W, H), rate=30, frames=30):
    project = AceClipProject.create("Fotos", FrameRate(rate), Resolution(*size))
    prober = FFprobeMediaProber(binaries.ffprobe)
    for path in paths:
        source = prober.probe(path)
        project.add_media(source)
        spare = Fraction(0 if source.info.is_photo or source.info.duration < 2 else 1)
        execute(project, AddMediaToTimeline(source.media_id, None, spare, frames))
    return project


def export(binaries, project, output, **kwargs):
    service = ExportService(FFmpegRenderer(binaries.ffmpeg, **kwargs))
    plan, output = service.prepare(project, output)
    service.run(plan, output)
    return rgb_frames(binaries, output)


def clips(project):
    return project.timeline.tracks[0].clips


def change(project, clip, **values):
    track = project.timeline.tracks[0]
    changed = tuple(replace(c, **values) if c is clip else c for c in track.clips)
    project.set_timeline(Timeline((replace(track, clips=changed), *project.timeline.tracks[1:])))


def near(color, expected, tolerance=6):
    wanted = (expected.red(), expected.green(), expected.blue())
    return max(abs(a - b) for a, b in zip(color, wanted, strict=True)) <= tolerance


def yuv(binaries, path):
    raw = subprocess.run(
        [str(binaries.ffmpeg), "-v", "error", "-i", str(path), "-f", "rawvideo",
         "-pix_fmt", "yuv420p", "-"], check=True, capture_output=True,
    ).stdout  # fmt: skip
    size, luma = W * H * 3 // 2, W * H
    middle = H // 2 * W + W // 2
    chroma = H // 4 * W // 2 + W // 4
    return [
        (raw[i + middle], raw[i + luma + chroma], raw[i + luma + luma // 4 + chroma])
        for i in range(0, len(raw), size)
    ]


# cor (200, 60, 60) na matriz de cada vídeo
RED_YUV = (91, 114, 189)
SPACES = {"bt709": "bt709", "smpte170m": "smpte170m", None: "bt709"}


@pytest.mark.parametrize("tag", list(SPACES))
@pytest.mark.parametrize("kind", ["PNG", "JPG"])
@pytest.mark.parametrize("parts", [1, 24])
def test_colors_match_beside_any_video_and_the_video_does_not_change(
    binaries, make, tmp_path, tag, kind, parts
):
    marks = f",setparams=colorspace={tag}:color_primaries={tag}:color_trc={tag}" if tag else (
        ",setparams=colorspace=unknown:color_primaries=unknown:color_trc=unknown"
    )  # fmt: skip
    video = make("v.mp4", "-f", "lavfi", "-i", f"color=0xC83C3C:s={W}x{H}:r=30:d=4", "-vf",
                 f"scale=out_color_matrix={SPACES[tag]}:out_range=tv,format=yuv420p{marks}",
                 "-c:v", "libx264", "-crf", "4")  # fmt: skip
    photo = picture(tmp_path / f"f.{kind.lower()}", W, H, RED, RED, kind)
    alone = yuv(binaries, video)[10]
    project = project_of(binaries, photo, video, photo)
    execute(project, SetTransition(clips(project)[1].clip_id, Transition(TransitionKind.FADE, 10)))
    execute(project, SetTransition(clips(project)[0].clip_id, Transition(TransitionKind.GLITCH, 8)))
    export(binaries, project, tmp_path / "s.mp4", max_inputs=parts)
    seen = yuv(binaries, tmp_path / "s.mp4")
    assert len(seen) == 90
    for frame in (0, 15, 24, 35, 45, 54, 58, 62, 70, 89):  # foto, vídeo e as duas transições
        assert max(abs(a - b) for a, b in zip(seen[frame], alone, strict=True)) <= 2, frame


@pytest.mark.parametrize("tag", list(SPACES))
@pytest.mark.parametrize("animated", [False, True])
def test_a_zoomed_photo_keeps_its_color(binaries, make, tmp_path, tag, animated):
    """Com zoom, a foto passa por uma tela preta antes de se juntar aos vídeos."""
    name = tag or "unknown"
    video = make("v.mp4", "-f", "lavfi", "-i", f"color=0xC83C3C:s={W}x{H}:r=30:d=4", "-vf",
                 f"scale=out_color_matrix={SPACES[tag]}:out_range=tv,format=yuv420p,"
                 f"setparams=colorspace={name}:color_primaries={name}:color_trc={name}",
                 "-c:v", "libx264", "-crf", "4")  # fmt: skip
    alone = yuv(binaries, video)[10]
    photo = picture(tmp_path / "f.png", W, H, RED, RED)
    keys = (Keyframe(PHOTO_START, 110), Keyframe(PHOTO_START + 1, 200)) if animated else ()
    for order in ((photo, video), (video, photo), (photo,)):
        project = project_of(binaries, *order)
        for clip in clips(project):
            if project.media_by_id[clip.media_id].info.is_photo:
                change(project, clip, zoom=AnimatedValue(150, keys))
        export(binaries, project, tmp_path / "s.mp4")
        seen = yuv(binaries, tmp_path / "s.mp4")
        # sozinha, a foto usa a matriz padrão
        expected = alone if len(order) > 1 or SPACES[tag] == "bt709" else RED_YUV
        for frame in range(5, len(seen), 10):
            wrong = max(abs(a - b) for a, b in zip(seen[frame], expected, strict=True))
            assert wrong <= 2, (order, frame, seen[frame], expected)


@pytest.mark.parametrize("zoom", [100, 150])
def test_gaps_around_a_photo_do_not_change_it(binaries, tmp_path, zoom):
    path = picture(tmp_path / "f.png", W, H, RED, RED)
    project = project_of(binaries, path)
    change(project, clips(project)[0], start=20, zoom=AnimatedValue(zoom))
    media_id = project.media[0].media_id
    execute(project, AddMediaToTimeline(media_id, start=70, duration=20))
    export(binaries, project, tmp_path / "s.mp4")
    seen = yuv(binaries, tmp_path / "s.mp4")
    assert len(seen) == 90
    for frame in (25, 45, 75, 88):
        near_red = zip(seen[frame], RED_YUV, strict=True)
        assert max(abs(a - b) for a, b in near_red) <= 2, (frame, seen[frame])
    for frame in (5, 60):
        assert seen[frame][0] <= 17


@pytest.mark.parametrize("zoom", [100, 150])
def test_a_second_image_inside_the_file_is_ignored(binaries, make, tmp_path, zoom):
    """Celulares guardam outra imagem (HDR, prévia) no fim do JPG."""
    big = picture(tmp_path / "a.jpg", 1600, 1200, RED, RED, "JPG")
    small = picture(tmp_path / "b.jpg", 160, 90, BLUE, BLUE, "JPG")
    big.write_bytes(big.read_bytes() + small.read_bytes())
    video = make("v.mp4", "-f", "lavfi", "-i", f"color=0x3CC83C:s={W}x{H}:r=30:d=4",
                 "-pix_fmt", "yuv420p")  # fmt: skip
    project = project_of(binaries, big, video, big)
    assert project.media[0].info.video.display_size == (1600, 1200)
    for clip in clips(project):
        if project.media_by_id[clip.media_id].info.is_photo:
            change(project, clip, zoom=AnimatedValue(zoom))
    frames = export(binaries, project, tmp_path / "s.mp4")
    assert len(frames) == 90
    seen = yuv(binaries, tmp_path / "s.mp4")
    for n in (0, 1, 2, 15, 29, 60, 61, 62, 89):
        assert max(abs(a - b) for a, b in zip(seen[n], RED_YUV, strict=True)) <= 2, (n, seen[n])
    assert pixel(frames[45], W // 2, H // 2)[1] > 150


def test_a_photo_does_not_change_videos_of_different_kinds(binaries, make, tmp_path):
    """O segundo vídeo tem outra matriz: sai igual com e sem uma foto no projeto."""
    videos = [
        make(f"{tag}.mp4", "-f", "lavfi", "-i", f"color=0xC83C3C:s={W}x{H}:r=30:d=4", "-vf",
             f"scale=out_color_matrix={tag}:out_range=tv,format=yuv420p,"
             f"setparams=colorspace={tag}:color_primaries={tag}:color_trc={tag}",
             "-c:v", "libx264", "-crf", "4")
        for tag in ("bt709", "smpte170m")
    ]  # fmt: skip
    photo = picture(tmp_path / "f.png", W, H, RED, RED)
    export(binaries, project_of(binaries, *videos), tmp_path / "sem.mp4")
    export(binaries, project_of(binaries, *videos, photo), tmp_path / "com.mp4")
    before, after = yuv(binaries, tmp_path / "sem.mp4"), yuv(binaries, tmp_path / "com.mp4")
    for frame in (10, 45):
        assert max(abs(a - b) for a, b in zip(before[frame], after[frame], strict=True)) <= 1
    assert max(abs(a - b) for a, b in zip(after[10], after[75], strict=True)) <= 2


@pytest.mark.parametrize(("orientation", "left"), [(3, RED), (6, None), (8, None)])
def test_phone_photos_come_upright(binaries, tmp_path, orientation, left):
    path = with_exif(picture(tmp_path / "IMG_%03d d'água.jpg", kind="JPG"), orientation)
    project = project_of(binaries, path)
    (source,) = project.media
    assert source.info.is_photo and source.info.audio == ()
    assert source.info.video.display_size == ((400, 300) if left else (300, 400))
    frames = export(binaries, project, tmp_path / "s.mp4")
    assert len(frames) == 30
    if left:
        assert near(pixel(frames[9], W // 2 - 60, H // 2), RED)
    else:
        top, bottom = (BLUE, RED) if orientation == 6 else (RED, BLUE)
        assert near(pixel(frames[9], W // 2, 40), top)
        assert near(pixel(frames[9], W // 2, H - 40), bottom)
        assert max(pixel(frames[9], 100, H // 2)) < 6  # bordas pretas
    thumbnailer = FFmpegThumbnailer(binaries.ffmpeg, tmp_path / "cache")
    small = QImage(str(thumbnailer.thumbnail(source)))
    assert (small.width() < small.height()) is (left is None)
    strip = {thumbnailer.frame_at(source, Fraction(s)) for s in (1, 1800)}
    assert len(strip) == 1


def test_a_wrong_extension_opens_and_transparency_is_black(binaries, tmp_path):
    hidden = QColor(0, 255, 0, 0)  # transparente, com verde escondido
    path = picture(tmp_path / "print.jpg", left=hidden, kind="PNG")
    frames = export(binaries, project_of(binaries, path), tmp_path / "s.mp4")
    assert max(pixel(frames[5], W // 2 - 60, H // 2)) < 8
    assert near(pixel(frames[5], W // 2 + 60, H // 2), RED)


@pytest.mark.parametrize("kind", ["WEBP", "BMP"])
def test_other_kinds(binaries, tmp_path, kind):
    path = picture(tmp_path / f"f.{kind.lower()}", kind=kind)
    frames = export(binaries, project_of(binaries, path), tmp_path / "s.mp4")
    assert near(pixel(frames[5], W // 2 + 60, H // 2), RED, 8)


def test_refused_files_say_why(binaries, make, tmp_path):
    prober = FFprobeMediaProber(binaries.ffprobe)
    gif = make("a.gif", "-f", "lavfi", "-i", "testsrc=s=64x64:d=1")
    with pytest.raises(MediaProbeError, match="JPG ou PNG"):
        prober.probe(gif)
    cut = tmp_path / "cortada.png"
    cut.write_bytes(picture(tmp_path / "f.png").read_bytes()[:40])
    with pytest.raises(MediaProbeError):
        prober.probe(cut)


def test_preview_and_still_match_the_export(binaries, tmp_path):
    """Zoom animado, efeito, corte no meio, transição entre fotos e bordas esticadas."""
    first = picture(tmp_path / "a.png", 1600, 1200)
    second = picture(tmp_path / "b.jpg", 300, 500, RED, BLUE, "JPG")
    project = project_of(binaries, first, second, frames=60)
    execute(project, SetTransition(clips(project)[0].clip_id, Transition(TransitionKind.SLIDE, 12)))
    execute(project, TrimClipEnd(clips(project)[1].clip_id, end=150))
    start = clips(project)[0].source_in
    change(project, clips(project)[0], zoom=AnimatedValue(
        100, (Keyframe(start, 100), Keyframe(start + 2, 220))))  # fmt: skip
    execute(project, SetEffects(clips(project)[1].clip_id, (ClipEffect(EffectKind.VIGNETTE),)))
    execute(project, SplitClip(clips(project)[0].clip_id, 25))
    engine = FFmpegRenderer(binaries.ffmpeg)
    result = export(binaries, project, tmp_path / "s.mp4")
    assert len(result) == 150
    seen = {}
    for chunk in effect_chunks(project):
        path = engine.render_preview(chunk_plan(project, chunk), tmp_path / "p")
        for offset, frame in enumerate(rgb_frames(binaries, path)[: chunk.end - chunk.start]):
            seen[chunk.start + offset] = frame
    assert set(seen) == set(range(150))  # uma foto é sempre preparada para o play
    points = [(x, y) for x in (40, 260, 380, 600) for y in (40, 180, 320)]
    for n in (0, 12, 24, 25, 40, 52, 58, 63, 70, 100, 149):
        still = QImage(str(engine.render_still(build_still_plan(project, n), tmp_path / "q")))
        still = still.scaled(W, H)
        for x, y in points:
            wanted = pixel(result[n], x, y)
            assert max(abs(a - b) for a, b in zip(pixel(seen[n], x, y), wanted, strict=True)) < 14
            color = still.pixelColor(x, y)
            assert near(wanted, color, 14), (n, x, y, wanted, color.getRgb())


def test_both_edges_stretch(binaries, tmp_path):
    project = project_of(binaries, picture(tmp_path / "a.png"), frames=30)
    execute(project, TrimClipEnd(clips(project)[0].clip_id, end=300))
    execute(project, TrimClipStart(clips(project)[0].clip_id, start=20))
    execute(project, TrimClipStart(clips(project)[0].clip_id, start=0))
    (clip,) = clips(project)
    assert (clip.start, clip.duration) == (0, 300)
    assert build_render_plan(project).total_frames == 300


def test_missing_photo_is_named(binaries, tmp_path):
    path = picture(tmp_path / "praia.png")
    project = project_of(binaries, path)
    path.unlink()
    with pytest.raises(RenderError, match=r"praia\.png"):
        export(binaries, project, tmp_path / "s.mp4")


def test_many_photos_at_once(binaries, make, tmp_path):
    video = make("v.mp4", "-f", "lavfi", "-i", f"testsrc2=s={W}x{H}:r=30:d=1",
                 "-pix_fmt", "yuv420p")  # fmt: skip
    project = project_of(binaries, video)
    prober = FFprobeMediaProber(binaries.ffprobe)
    ids = []
    for n in range(6):
        source = prober.probe(picture(tmp_path / f"{n}.png", 64 + n, 64))
        project.add_media(source)
        ids.append(source.media_id)
    execute(project, AddManyToTimeline(tuple(ids), 0, photo_frames=10))
    assert [c.media_id for c in clips(project)][1:] == ids
    assert len(export(binaries, project, tmp_path / "s.mp4", max_inputs=3)) == 90
