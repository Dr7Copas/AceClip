"""Exporta de verdade mídias geradas no teste e confere o resultado com o ffprobe."""

import json
import subprocess
from fractions import Fraction
from itertools import pairwise

import pytest

from app.application.commands.timeline import (
    AddAudioAtCursor,
    AddMediaToTimeline,
    SetAnimation,
    SetColor,
    SetFades,
    SetSpeed,
    SetTransition,
    SetVolume,
    execute,
)
from app.application.use_cases import ExportService, build_still_plan
from app.domain.project import AceClipProject, FrameRate, Resolution
from app.domain.timeline import (
    AnimatedValue,
    Direction,
    Interpolation,
    Keyframe,
    Transition,
    TransitionKind,
)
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


def export(binaries, project, output, progress=None, check=lambda: None, engine=None):
    service = ExportService(engine or FFmpegRenderer(binaries.ffmpeg))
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


def mean_volume(binaries, path, start, length):
    command = [
        str(binaries.ffmpeg), "-hide_banner", "-ss", str(start), "-t", str(length),
        "-i", str(path), "-af", "volumedetect", "-vn", "-f", "null", "-",
    ]  # fmt: skip
    text = subprocess.run(command, capture_output=True, text=True, check=True).stderr
    return float(text.split("mean_volume:")[1].split("dB")[0])


def test_volume_and_fades_change_the_exported_sound_and_picture(binaries, make, tmp_path):
    source = make(
        "tom.mp4", *lavfi("color=c=white:size=320x240:rate=30"), *lavfi("sine=frequency=440"),
        "-t", "4", "-c:v", "libx264", "-c:a", "aac",
    )  # fmt: skip
    project = project_with(
        binaries, [(source, 120)], rate=FrameRate.FPS_30, resolution=Resolution.HD_720
    )
    plain = export(binaries, project, tmp_path / "igual.mp4")
    clip = next(c for c in project.timeline.clips() if c.kind == "audio")
    execute(project, SetVolume(clip.clip_id, 50))
    video = next(c for c in project.timeline.clips() if c.kind == "video")
    execute(project, SetFades(video.clip_id, 30, 30))  # pelo vídeo: imagem e som

    changed = export(binaries, project, tmp_path / "mudado.mp4")

    # metade do volume ≈ -6 dB no meio do clipe
    assert mean_volume(binaries, plain, 1.5, 1) - mean_volume(binaries, changed, 1.5, 1) == (
        pytest.approx(6.0, abs=0.7)
    )
    assert mean_volume(binaries, changed, 0, 0.2) < mean_volume(binaries, changed, 1.5, 1) - 10
    brightness = [
        subprocess.run(
            [str(binaries.ffmpeg), "-v", "error", "-ss", str(at), "-i", str(changed),
             "-frames:v", "1", "-vf", "crop=8:8:600:300,format=gray", "-f", "rawvideo", "-"],
            check=True, capture_output=True,
        ).stdout[0]
        for at in (0, 2, 3.95)
    ]  # fmt: skip
    assert brightness[0] < 30 and brightness[1] > 200 and brightness[2] < 60


@pytest.mark.parametrize("speed", [Fraction(1, 4), Fraction(2)])
def test_export_with_speed_has_exact_length_and_keeps_the_pitch(binaries, make, tmp_path, speed):
    source = make(
        "tom.mp4", *lavfi("testsrc2=size=320x240:rate=30"), *lavfi("sine=frequency=440"),
        "-t", "4", "-c:v", "libx264", "-c:a", "aac",
    )  # fmt: skip
    project = project_with(
        binaries, [(source, 60)], rate=FrameRate.FPS_30, resolution=Resolution.HD_720
    )
    execute(project, SetSpeed(next(project.timeline.clips()).clip_id, speed))
    expected = project.timeline.duration
    assert expected == int(60 / speed)

    output = export(binaries, project, tmp_path / "rapido.mp4")

    streams, file_format = probe(binaries, output)
    assert int(streams["video"]["nb_read_frames"]) == expected
    assert abs(float(file_format["duration"]) - expected / 30) < 0.1
    # o tom continua em 440 Hz (atempo muda o ritmo, não a altura): conta cruzamentos por zero
    raw = subprocess.run(
        [str(binaries.ffmpeg), "-v", "error", "-ss", "0.25", "-t", "0.5", "-i", str(output),
         "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
        check=True, capture_output=True,
    ).stdout  # fmt: skip
    samples = memoryview(raw).cast("h")
    crossings = sum((a < 0) != (b < 0) for a, b in pairwise(samples))
    assert crossings == pytest.approx(440, rel=0.05)  # 440 Hz em meio segundo


def yuv(binaries, path, at=0.5):
    """Médias de Y, U e V de um quadro (vídeo ou imagem)."""
    raw = subprocess.run(
        [str(binaries.ffmpeg), "-v", "error", "-ss", str(at), "-i", str(path), "-frames:v", "1",
         "-vf", "crop=16:16:600:300,format=yuv444p", "-f", "rawvideo", "-"],
        check=True, capture_output=True,
    ).stdout  # fmt: skip
    size = len(raw) // 3
    return [sum(raw[i * size : (i + 1) * size]) / size for i in range(3)]


def test_color_changes_the_export_and_the_paused_frame_matches(binaries, make, tmp_path):
    source = make(
        "cor.mp4", *lavfi("color=c=0x806040:size=1280x720:rate=30"), "-t", "2",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
    )  # fmt: skip
    project = project_with(
        binaries, [(source, 60)], rate=FrameRate.FPS_30, resolution=Resolution.HD_720
    )
    plain = yuv(binaries, export(binaries, project, tmp_path / "a.mp4"))
    clip = next(project.timeline.clips())

    execute(project, SetColor(clip.clip_id, 60, 0, -100))
    changed = yuv(binaries, export(binaries, project, tmp_path / "b.mp4"))
    still = FFmpegRenderer(binaries.ffmpeg).render_still(
        build_still_plan(project, 15), tmp_path / "quadros"
    )

    assert changed[0] > plain[0] + 30  # mais claro
    assert changed[1] == pytest.approx(128, abs=2) and changed[2] == pytest.approx(128, abs=2)
    assert abs(plain[1] - 128) > 8  # a fonte era colorida
    shown = subprocess.run(
        [str(binaries.ffmpeg), "-v", "error", "-i", str(still), "-vf",
         "crop=8:8:450:220,format=rgb24", "-f", "rawvideo", "-"],
        check=True, capture_output=True,
    ).stdout  # fmt: skip
    red, green, blue = shown[0], shown[1], shown[2]
    assert max(red, green, blue) - min(red, green, blue) <= 4  # cinza, como na exportação


def still_gray(binaries, path, x, y):
    """Brilho de um ponto da imagem do preview pausado (menor que a exportação: volta a
    1280x720 para usar os mesmos pontos)."""
    raw = subprocess.run(
        [str(binaries.ffmpeg), "-v", "error", "-i", str(path), "-vf",
         f"scale=1280:720,crop=4:4:{x}:{y},format=gray", "-f", "rawvideo", "-"],
        check=True, capture_output=True,
    ).stdout  # fmt: skip
    return sum(raw) / len(raw)


def gray_at(binaries, path, frame, x, y):
    """Brilho de um ponto num quadro exato do vídeo exportado (30 fps)."""
    raw = subprocess.run(
        [str(binaries.ffmpeg), "-v", "error", "-i", str(path), "-vf",
         f"select=eq(n\\,{frame}),crop=4:4:{x}:{y},format=gray", "-frames:v", "1",
         "-f", "rawvideo", "-"],
        check=True, capture_output=True,
    ).stdout  # fmt: skip
    return sum(raw) / len(raw)


@pytest.mark.parametrize(
    ("kind", "direction", "check"),
    [
        (TransitionKind.FADE, Direction.LEFT, "middle_gray"),
        (TransitionKind.WIPE, Direction.LEFT, "new_on_the_right"),
        (TransitionKind.SLIDE, Direction.UP, "new_at_the_bottom"),
        (TransitionKind.FADE_BLACK, Direction.LEFT, "dark_longer"),
        (TransitionKind.FLASH, Direction.LEFT, "middle_bright"),
        (TransitionKind.CIRCLE, Direction.LEFT, "center_first"),
        (TransitionKind.ZOOM, Direction.LEFT, "dark_longer"),
        (TransitionKind.PIXELATE, Direction.LEFT, "blend"),
        (TransitionKind.BLUR, Direction.LEFT, "blend"),
    ],
)
def test_transition_between_black_and_white(binaries, make, tmp_path, kind, direction, check):
    black = make(
        "preto.mp4", *lavfi("color=c=black:size=1280x720:rate=30"), "-t", "4",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
    )  # fmt: skip
    white = make(
        "branco.mp4", *lavfi("color=c=white:size=1280x720:rate=30"), "-t", "4",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
    )  # fmt: skip
    project = AceClipProject.create("P", frame_rate=FrameRate.FPS_30, resolution=Resolution.HD_720)
    prober = FFprobeMediaProber(binaries.ffprobe)
    for path, start in ((black, 0), (white, 30)):
        source = prober.probe(path)
        project.add_media(source)
        execute(project, AddMediaToTimeline(source.media_id, start=start, duration=30, source_in=1))
    first = next(project.timeline.clips())
    execute(project, SetTransition(first.clip_id, Transition(kind, 20, direction)))

    output = export(binaries, project, tmp_path / "t.mp4")

    streams, _ = probe(binaries, output)
    assert int(streams["video"]["nb_read_frames"]) == 60  # duração não muda
    assert gray_at(binaries, output, 5, 640, 360) < 30  # antes da janela: preto
    assert gray_at(binaries, output, 55, 640, 360) > 220  # depois: branco
    middle = 30  # metade da janela [20, 40)
    if check == "middle_gray":
        assert 80 < gray_at(binaries, output, middle, 640, 360) < 180
    elif check == "new_on_the_right":
        assert gray_at(binaries, output, middle, 1200, 360) > 200
        assert gray_at(binaries, output, middle, 60, 360) < 40
    elif check == "new_at_the_bottom":
        assert gray_at(binaries, output, middle, 640, 680) > 200
        assert gray_at(binaries, output, middle, 640, 40) < 40
    elif check == "dark_longer":  # segura o escuro bem mais que o esmaecer (que dá ~128)
        assert gray_at(binaries, output, 24, 640, 360) < 20
        assert gray_at(binaries, output, middle, 640, 360) < 100
        assert gray_at(binaries, output, 37, 640, 360) > 150  # e chega ao branco
    elif check == "middle_bright":  # passa pelo branco
        assert gray_at(binaries, output, middle, 640, 360) > 200
        assert gray_at(binaries, output, 24, 640, 360) > 60  # clareia antes do meio
    elif check == "center_first":  # o novo abre do centro
        assert gray_at(binaries, output, middle, 640, 360) > 200
        assert gray_at(binaries, output, middle, 20, 20) < 40
    else:  # mistura: nem o primeiro nem o segundo no meio da janela
        assert 30 < gray_at(binaries, output, middle, 640, 360) < 225
    # o preview pausado mostra o mesmo quadro da exportação (centro, canto e lado)
    still = FFmpegRenderer(binaries.ffmpeg).render_still(
        build_still_plan(project, middle), tmp_path / "quadros"
    )
    for x, y in ((640, 360), (20, 20), (1200, 360)):
        assert abs(still_gray(binaries, still, x, y) - gray_at(binaries, output, middle, x, y)) < 16


def test_fades_inside_a_transition_window_export_cleanly(binaries, make, tmp_path):
    clips = [
        make(
            f"{name}.mp4",
            *lavfi(f"color=c={name}:size=640x360:rate=30"),
            "-t",
            "4",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
        )
        for name in ("red", "blue")
    ]
    project = AceClipProject.create("P", frame_rate=FrameRate.FPS_30, resolution=Resolution.HD_720)
    prober = FFprobeMediaProber(binaries.ffprobe)
    for path, start in zip(clips, (0, 30), strict=True):
        source = prober.probe(path)
        project.add_media(source)
        execute(project, AddMediaToTimeline(source.media_id, start=start, duration=30, source_in=1))
    left, right = project.timeline.tracks[0].clips
    execute(project, SetFades(left.clip_id, 0, 10))
    execute(project, SetFades(right.clip_id, 10, 0))
    execute(project, SetTransition(left.clip_id, Transition(TransitionKind.FADE, 20)))

    output = export(binaries, project, tmp_path / "f.mp4")

    streams, _ = probe(binaries, output)
    assert int(streams["video"]["nb_read_frames"]) == 60
    assert gray_at(binaries, output, 30, 640, 360) < 25  # o corte passa pelo preto


def test_brightness_and_volume_keyframes_in_a_real_export(binaries, make, tmp_path):
    source = make(
        "base.mp4", *lavfi("color=c=0x606060:size=640x360:rate=30"), *lavfi("sine=frequency=440"),
        "-t", "4", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
    )  # fmt: skip
    project = project_with(
        binaries, [(source, 90)], rate=FrameRate.FPS_30, resolution=Resolution.HD_720
    )
    video_clip, audio_clip = (t.clips[0] for t in project.timeline.tracks)
    brightness = AnimatedValue(0, (Keyframe(Fraction(0), -60), Keyframe(Fraction(2), 60),
                                   Keyframe(Fraction(5, 2), 0, Interpolation.HOLD)))  # fmt: skip
    volume = AnimatedValue(100, (Keyframe(Fraction(0), 100), Keyframe(Fraction(1), 100),
                                 Keyframe(Fraction(2), 25)))  # fmt: skip
    execute(project, SetAnimation(video_clip.clip_id, "brightness", brightness))
    execute(project, SetAnimation(audio_clip.clip_id, "volume", volume))

    output = export(binaries, project, tmp_path / "k.mp4")

    levels = [gray_at(binaries, output, frame, 300, 160) for frame in (0, 30, 60, 80)]
    assert levels[0] < levels[1] < levels[2]  # rampa linear de -60 para +60
    untouched = gray_at(binaries, source, 30, 300, 160)
    assert levels[1] == pytest.approx(untouched, abs=3)  # no meio (valor 0): igual à fonte
    assert levels[3] == pytest.approx(untouched, abs=3)  # depois de 2,5 s: valor 0 (hold)
    drop = mean_volume(binaries, output, 0.2, 0.6) - mean_volume(binaries, output, 2.2, 0.6)
    assert drop == pytest.approx(12.0, abs=1.5)  # 25% = -12 dB


def test_speed_transition_and_keyframes_combined_follow_source_time(binaries, make, tmp_path):
    """Fase 3 junta: keyframes em tempo da origem num clipe 2× que entra por transição."""
    first = make(
        "a.mp4", *lavfi("color=c=0x404040:size=640x360:rate=30"), *lavfi("sine=frequency=330"),
        "-t", "3", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
    )  # fmt: skip
    second = make(
        "b.mp4", *lavfi("color=c=0x606060:size=640x360:rate=30"), *lavfi("sine=frequency=440"),
        "-t", "6", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
    )  # fmt: skip
    project = AceClipProject.create("P", frame_rate=FrameRate.FPS_30, resolution=Resolution.HD_720)
    prober = FFprobeMediaProber(binaries.ffprobe)
    sources = [prober.probe(path) for path in (first, second)]
    for source in sources:
        project.add_media(source)
    execute(project, AddMediaToTimeline(sources[0].media_id, start=0, duration=60))
    execute(project, AddMediaToTimeline(sources[1].media_id, start=60, duration=120, source_in=1))
    left, right = project.timeline.tracks[0].clips
    execute(project, SetSpeed(right.clip_id, Fraction(2)))
    right = project.timeline.tracks[0].clips[1]
    assert (right.start, right.duration) == (60, 60)  # origem 1 s a 5 s em 2 s
    execute(project, SetTransition(left.clip_id, Transition(TransitionKind.FADE, 20)))
    # origem 2 s → -60, 3 s → +60: zero em 2,5 s, que na timeline é 60 + 1,5 s / 2 = quadro 82,5
    ramp = AnimatedValue(0, (Keyframe(Fraction(2), -60), Keyframe(Fraction(3), 60)))
    execute(project, SetAnimation(right.clip_id, "brightness", ramp))
    # volume cai para 25% em 3,5 s da origem = 3,25 s da timeline
    drop = AnimatedValue(
        100, (Keyframe(Fraction(0), 100, Interpolation.HOLD), Keyframe(Fraction(7, 2), 25))
    )
    audio = next(c for c in project.timeline.clips() if c.kind == "audio" and c.start == 60)
    execute(project, SetAnimation(audio.clip_id, "volume", drop))

    output = export(binaries, project, tmp_path / "fase3.mp4")

    streams, _ = probe(binaries, output)
    assert int(streams["video"]["nb_read_frames"]) == 120
    level = {f: gray_at(binaries, output, f, 300, 160) for f in (72, 74, 76, 82, 83, 89, 91, 94)}
    # rampa de 75 a 90 (origem 2 s a 3 s em 2×), patamares antes e depois
    assert level[72] == pytest.approx(level[74], abs=2) and level[91] == level[94]
    assert level[74] < level[76] - 5 and level[89] < level[91] - 3
    low, high = level[74], level[94]
    middle = (level[82] + level[83]) / 2  # cruza a metade no quadro 82,5
    assert middle == pytest.approx((low + high) / 2, abs=4)
    loss = mean_volume(binaries, output, 2.5, 0.5) - mean_volume(binaries, output, 3.4, 0.5)
    assert loss == pytest.approx(12.0, abs=1.5)


def test_music_under_a_silent_video_starts_at_its_place(binaries, make, tmp_path):
    """A montagem da 5.3: vídeo sem som e música embaixo, começando em 1 s."""
    video = make(
        "jogo.mp4", *lavfi("color=c=gray:size=320x240:rate=30"), *lavfi("anullsrc=r=48000"),
        "-t", "3", "-c:v", "libx264", "-c:a", "aac",
    )  # fmt: skip
    song = make("musica.wav", *lavfi("sine=frequency=440:duration=2"))
    project = project_with(
        binaries, [(video, 90)], rate=FrameRate.FPS_30, resolution=Resolution.HD_720
    )
    music = FFprobeMediaProber(binaries.ffprobe).probe(song)
    project.add_media(music)
    execute(project, AddAudioAtCursor(music.media_id, 30))
    output = export(binaries, project, tmp_path / "edit.mp4")
    assert mean_volume(binaries, output, 0.1, 0.7) < -60  # antes da música: silêncio
    assert mean_volume(binaries, output, 1.3, 1.2) > -30  # a música toca
