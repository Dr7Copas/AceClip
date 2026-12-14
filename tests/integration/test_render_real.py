"""Exporta de verdade mídias geradas no teste e confere o resultado com o ffprobe."""

import json
import subprocess
from fractions import Fraction

import pytest

from app.application.commands.timeline import AddMediaToTimeline, execute
from app.application.use_cases import ExportService
from app.domain.project import AceClipProject, FrameRate, Resolution
from app.infrastructure.ffmpeg import (
    FFmpegNotFoundError,
    FFmpegRenderer,
    FFprobeMediaProber,
    find_ffmpeg,
)

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def binaries():
    try:
        return find_ffmpeg().binaries
    except FFmpegNotFoundError as error:
        pytest.skip(f"FFmpeg indisponível: {error}")


@pytest.fixture
def make(binaries, tmp_path):
    def build(name, *args):
        target = tmp_path / name
        command = [str(binaries.ffmpeg), "-v", "error", "-y", *args, str(target)]
        subprocess.run(command, check=True, capture_output=True, timeout=120)
        return target

    return build


def lavfi(source):
    return ["-f", "lavfi", "-i", source]


def probe(binaries, path):
    command = [
        str(binaries.ffprobe), "-v", "error", "-of", "json", "-count_frames",
        "-show_streams", "-show_format", str(path),
    ]  # fmt: skip
    document = json.loads(subprocess.run(command, check=True, capture_output=True).stdout)
    streams = {s["codec_type"]: s for s in document["streams"]}
    return streams, document["format"]


def project_with(binaries, files, *, rate, resolution, gap=0):
    project = AceClipProject.create("P", frame_rate=rate, resolution=resolution)
    prober = FFprobeMediaProber(binaries.ffprobe)
    for number, (path, duration) in enumerate(files):
        source = prober.probe(path)
        project.add_media(source)
        start = project.timeline.duration + (gap if number else 0)
        execute(project, AddMediaToTimeline(source.media_id, start=start, duration=duration))
    return project


def export(binaries, project, output, progress=None, check=lambda: None):
    service = ExportService(FFmpegRenderer(binaries.ffmpeg))
    plan, output = service.prepare(project, output)
    service.run(plan, output, (progress or (lambda f: None)), check)
    return output


def test_two_clips_with_gap_vfr_and_two_audio_tracks(binaries, make, tmp_path):
    vfr = make(
        "vfr.mp4", *lavfi("testsrc2=size=640x360:rate=60"), *lavfi("sine=frequency=300"),
        "-t", "3", "-vf", r"select='not(mod(n\,7))+not(mod(n\,2))'", "-fps_mode", "vfr",
        "-c:v", "libx264", "-pix_fmt", "yuvj420p", "-c:a", "aac",
    )  # fmt: skip
    two = make(
        "duas faixas ção.mkv", *lavfi("testsrc2=size=320x240:rate=25"), *lavfi("sine"),
        *lavfi("sine=frequency=800"), "-t", "3", "-map", "0", "-map", "1", "-map", "2",
        "-c:v", "libx264", "-c:a", "aac",
    )  # fmt: skip
    project = project_with(
        binaries, [(vfr, 60), (two, 45)], rate=FrameRate.NTSC_29_97,
        resolution=Resolution.HD_720, gap=15,
    )  # fmt: skip
    seen = []

    output = export(binaries, project, tmp_path / "saida.mp4", seen.append)

    streams, file_format = probe(binaries, output)
    video, audio = streams["video"], streams["audio"]
    assert int(video["nb_read_frames"]) == project.timeline.duration == 120
    assert Fraction(video["avg_frame_rate"]) == Fraction(30000, 1001)
    assert (video["width"], video["height"], video["codec_name"]) == (1280, 720, "h264")
    assert video["pix_fmt"] == "yuv420p" and video.get("color_range") == "tv"
    assert audio["codec_name"] == "aac" and audio["sample_rate"] == "48000"
    assert abs(float(file_format["duration"]) - 120 * 1001 / 30000) < 0.1
    assert seen and seen[-1] == 120


def test_rotated_video_in_vertical_project_fills_the_frame(binaries, make, tmp_path):
    base = make("base.mp4", *lavfi("color=c=white:size=640x360:rate=30"), "-t", "1")
    rotated = make("girado.mp4", "-display_rotation", "90", "-i", str(base), "-c", "copy")
    project = project_with(
        binaries, [(rotated, 30)], rate=FrameRate.FPS_30,
        resolution=Resolution.VERTICAL_FULL_HD,
    )  # fmt: skip

    output = export(binaries, project, tmp_path / "vertical.mp4")

    # com a rotação aplicada, o branco ocupa o quadro 9:16 inteiro: cantos brancos
    corner = subprocess.run(
        [str(binaries.ffmpeg), "-v", "error", "-i", str(output), "-frames:v", "1",
         "-vf", "crop=8:8:0:0,format=gray", "-f", "rawvideo", "-"],
        check=True, capture_output=True,
    ).stdout  # fmt: skip
    assert min(corner) > 200
    assert "audio" not in probe(binaries, output)[0]


def test_cancel_leaves_no_file(binaries, make, tmp_path):
    long = make("longo.mp4", *lavfi("testsrc2=size=1280x720:rate=30"), "-t", "20")
    project = project_with(
        binaries, [(long, 600)], rate=FrameRate.FPS_30, resolution=Resolution.FULL_HD
    )
    folder = tmp_path / "saida"
    folder.mkdir()

    class Stop(Exception):
        pass

    calls = []

    def check():
        calls.append(1)
        if len(calls) > 20:
            raise Stop

    with pytest.raises(Stop):
        export(binaries, project, folder / "x.mp4", check=check)

    assert list(folder.iterdir()) == []


def test_installed_ffmpeg_passes_the_encoder_check(binaries):
    FFmpegRenderer(binaries.ffmpeg).check_encoder()
