"""Exportação pela placa NVIDIA com o FFmpeg real (Etapa 7.2); pulado sem placa que codifique.

Confere o que já era conferido pelo processador: quadros exatos nas junções das partes
(juntadas por cópia), faixa de cores limitada gravada no H.264, o mesmo resultado do
processador e do preview pausado.
"""

import itertools
import subprocess

import pytest
from tests.integration.test_render_parts_real import gray_means, montage, sources
from tests.integration.test_render_real import binaries, make, probe

from app.application.use_cases import build_still_plan
from app.core.bootstrap import fonts_folder
from app.infrastructure.ffmpeg import FFmpegRenderer
from app.infrastructure.ffmpeg.encoders import NVENC

__all__ = ["binaries", "make"]
pytestmark = pytest.mark.integration


@pytest.fixture
def card(binaries):
    renderer = FFmpegRenderer(
        binaries.ffmpeg, fonts=fonts_folder(), max_inputs=1, use_gpu=lambda: True
    )
    plan = type("P", (), {"width": 320, "height": 240})()
    if renderer.encoder_for(plan) is not NVENC:
        pytest.skip("Sem placa NVIDIA que codifique H.264 neste computador")
    return renderer


def test_card_parts_match_the_processor_frame_by_frame(binaries, make, tmp_path, card):
    plan = montage(*sources(binaries, make))
    by_cpu, by_card = tmp_path / "cpu.mp4", tmp_path / "placa.mp4"
    FFmpegRenderer(binaries.ffmpeg, fonts=fonts_folder()).render(
        plan, by_cpu, lambda f: None, lambda: None
    )
    progress = []
    note = card.render(plan, by_card, progress.append, lambda: None)
    assert note == "pela placa de vídeo" and progress[-1] == 90
    streams, _ = probe(binaries, by_card)
    video = streams["video"]
    assert int(video["nb_read_frames"]) == 90 and video["codec_name"] == "h264"
    assert video["pix_fmt"] == "yuv420p" and video.get("color_range") == "tv"
    assert streams["audio"]["codec_name"] == "aac"
    one, other = gray_means(binaries, by_cpu), gray_means(binaries, by_card)
    assert len(one) == len(other) == 90  # nenhum quadro a mais ou a menos nas junções
    assert max(abs(a - b) for a, b in zip(one, other, strict=True)) < 4, (one, other)


def test_paused_frame_matches_the_card_export(binaries, make, tmp_path, card):
    from tests.integration.test_render_real import project_with

    from app.application.commands.timeline import SetColor, execute
    from app.application.use_cases import ExportService
    from app.domain.project import FrameRate, Resolution

    source = make("cor.mp4", "-f", "lavfi", "-i", "color=c=0x806040:size=1280x720:rate=30",
                  "-t", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p")  # fmt: skip
    project = project_with(binaries, [(source, 60)], rate=FrameRate.FPS_30,
                           resolution=Resolution.HD_720)  # fmt: skip
    execute(project, SetColor(next(project.timeline.clips()).clip_id, 30, 20, 0))
    service = ExportService(card)
    plan, output = service.prepare(project, tmp_path / "placa.mp4")
    assert service.run(plan, output).encoder == "pela placa de vídeo"
    still = card.render_still(build_still_plan(project, 15), tmp_path / "quadros")

    def rgb(path, *extra):
        raw = subprocess.run(
            [str(binaries.ffmpeg), "-v", "error", *extra, "-i", str(path), "-frames:v", "1",
             "-vf", "scale=1280:720,crop=8:8:600:300,format=rgb24", "-f", "rawvideo", "-"],
            check=True, capture_output=True,
        ).stdout  # fmt: skip
        return [sum(raw[c::3]) / (len(raw) / 3) for c in range(3)]

    exported, shown = rgb(output, "-ss", "0.5"), rgb(still)
    assert max(abs(a - b) for a, b in zip(exported, shown, strict=True)) < 4, (exported, shown)


def recording(fail_first_card_part=False):
    """O ``run_streaming`` de verdade, anotando o codificador de cada passo."""
    from app.infrastructure.ffmpeg import CommandResult
    from app.infrastructure.ffmpeg.process import run_streaming

    codecs = []

    def streamer(args, on_line, check_cancelled=None, cwd=None):
        codec = args[args.index("-c:v") + 1] if "-c:v" in args else None
        if codec and codec != "copy":
            codecs.append(codec)
            if fail_first_card_part and codecs == ["h264_nvenc"]:
                return CommandResult(1, "", "falha simulada da placa")
        return run_streaming(args, on_line, check_cancelled, cwd=cwd)

    return streamer, codecs


def card_renderer(binaries, streamer):
    return FFmpegRenderer(binaries.ffmpeg, streamer=streamer, fonts=fonts_folder(), max_inputs=1,
                          use_gpu=lambda: True)  # fmt: skip


def test_cancel_on_the_card_stops_without_redoing_on_the_processor(binaries, make, tmp_path, card):
    from app.infrastructure.ffmpeg.render_parts import split_video

    plan = montage(*sources(binaries, make))
    folder = tmp_path / "saida"
    folder.mkdir()
    first_part = sum(s.frames for s in split_video(plan, 1)[0][1])
    seen = []
    streamer, codecs = recording()

    class Stop(Exception):
        pass

    def check():
        if seen and seen[-1] > first_part:
            raise Stop

    with pytest.raises(Stop):
        card_renderer(binaries, streamer).render(plan, folder / "x.mp4", seen.append, check)
    assert codecs and set(codecs) == {"h264_nvenc"}
    assert list(folder.iterdir()) == []


def test_card_failing_mid_export_is_redone_on_the_processor(binaries, make, tmp_path, card):
    plan = montage(*sources(binaries, make))
    streamer, codecs = recording(fail_first_card_part=True)
    output = tmp_path / "saida.mp4"
    note = card_renderer(binaries, streamer).render(plan, output, lambda f: None, lambda: None)
    assert note == "pelo processador (a placa de vídeo falhou)"
    assert codecs[0] == "h264_nvenc" and set(codecs[1:]) == {"libx264"}
    streams, _ = probe(binaries, output)
    assert int(streams["video"]["nb_read_frames"]) == 90
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".")] == []  # sem sobras
    means = gray_means(binaries, output)
    assert means[0] > 200 and means[9] < 40 and means[89] < 40


def timing(binaries, path):
    """Início e duração do vídeo e do áudio, e os intervalos entre quadros."""
    import json

    out = subprocess.run(
        [str(binaries.ffprobe), "-v", "error", "-of", "json", "-show_streams",
         "-show_entries", "frame=pts_time", "-select_streams", "v", str(path)],
        check=True, capture_output=True,
    ).stdout  # fmt: skip
    document = json.loads(out)
    times = [float(f["pts_time"]) for f in document["frames"]]
    audio = subprocess.run(
        [str(binaries.ffprobe), "-v", "error", "-of", "json", "-show_streams",
         "-select_streams", "a", str(path)],
        check=True, capture_output=True,
    ).stdout  # fmt: skip
    (video_stream,) = document["streams"]
    (audio_stream,) = json.loads(audio)["streams"]
    steps = [b - a for a, b in itertools.pairwise(times)]
    return (float(video_stream["start_time"]), float(video_stream["duration"]),
            float(audio_stream["duration"]), steps)  # fmt: skip


def test_card_joins_keep_time_continuous_like_the_processor(binaries, make, tmp_path, card):
    plan = montage(*sources(binaries, make))
    by_cpu, by_card = tmp_path / "cpu.mp4", tmp_path / "placa.mp4"
    FFmpegRenderer(binaries.ffmpeg, fonts=fonts_folder(), max_inputs=1).render(
        plan, by_cpu, lambda f: None, lambda: None
    )
    card.render(plan, by_card, lambda f: None, lambda: None)
    frame = float(1 / plan.frame_rate.as_fraction())
    cpu, gpu = timing(binaries, by_cpu), timing(binaries, by_card)
    for a, b in zip(cpu[:3], gpu[:3], strict=True):
        assert abs(a - b) < frame, (cpu[:3], gpu[:3])
    assert len(gpu[3]) == 89 and all(abs(step - frame) < 0.002 for step in gpu[3]), gpu[3]
