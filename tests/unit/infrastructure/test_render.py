import re
from fractions import Fraction
from pathlib import Path

import pytest

from app.domain.export.plan import (
    AudioPiece,
    RenderError,
    RenderPlan,
    TransitionSegment,
    VideoSegment,
)
from app.domain.media import (
    AudioStreamInfo,
    MediaFingerprint,
    MediaInfo,
    MediaSource,
    VideoStreamInfo,
    new_media_id,
)
from app.domain.project import FrameRate
from app.domain.timeline import AnimatedValue, Interpolation, Keyframe
from app.infrastructure.ffmpeg import CommandResult, FFmpegRenderer
from app.infrastructure.ffmpeg.render import _seconds, _tempo, build_args, build_graph
from app.infrastructure.ffmpeg.render_graph import _expression

NTSC = FrameRate.NTSC_29_97


def media(name="a.mp4"):
    return MediaSource(
        new_media_id(),
        Path(rf"C:\m\{name}"),
        MediaFingerprint(1, 1),
        MediaInfo(
            Fraction(60),
            VideoStreamInfo(0, "h264", 1920, 1080),
            (AudioStreamInfo(1, "aac", 48000, 2),),
        ),
    )


def plan(audio_pieces=1, segments=None):
    source = media()
    video = segments or (VideoSegment(30), VideoSegment(60, source, Fraction(2)))
    audio = tuple(
        AudioPiece(source, 1, Fraction(2), Fraction(1001, 1000), Fraction(2002, 1000))
        for _ in range(audio_pieces)
    )
    return RenderPlan(NTSC, 1280, 720, 90, video, audio)


def test_graph_and_arguments(tmp_path):
    inputs, graph, has_audio = build_graph(plan(audio_pieces=2))

    assert has_audio and len(inputs) == 3
    assert inputs[0][inputs[0].index("-ss") + 1] == "2.000000"
    assert "color=c=black:s=1280x720:r=30000/1001" in graph
    assert "trim=end_frame=30" in graph and "trim=end_frame=60" in graph
    assert "fps=30000/1001" in graph and "out_range=tv" in graph
    assert "adelay=delays=48048S:all=1" in graph  # 1,001 s em amostras
    assert "amix=inputs=2:normalize=0" in graph
    assert "atrim=end_sample=144144" in graph  # 90 quadros NTSC a 48 kHz
    args = build_args(
        Path("ffmpeg.exe"), plan(), inputs, tmp_path / "g.txt", True, tmp_path / "o.mp4"
    )
    assert args[args.index("-frames:v") + 1] == "90"
    assert args[args.index("-c:v") + 1] == "libx264"
    assert args[args.index("-progress") + 1] == "pipe:1"
    assert "-movflags" not in args


def test_no_audio_means_no_audio_output(tmp_path):
    inputs, graph, has_audio = build_graph(plan(audio_pieces=0))
    args = build_args(
        Path("ffmpeg.exe"), plan(0), inputs, tmp_path / "g", has_audio, tmp_path / "o"
    )

    assert not has_audio and "amix" not in graph
    assert "-c:a" not in args and "[audio]" not in args


class Streamer:
    def __init__(self, returncode=0, error=None, lines=("frame=45", "frame=200")):
        self.returncode, self.error, self.lines = returncode, error, lines
        self.calls = []

    def __call__(self, args, on_line, check_cancelled=None, cwd=None):
        self.calls.append(args)
        assert cwd is not None  # legendas e listas são relativas à pasta de trabalho
        Path(args[-1]).write_bytes(b"video")
        for line in self.lines:
            on_line(line)
        if self.error:
            raise self.error
        return CommandResult(self.returncode, "", "linha\nfalhou feio")


def ok_runner(args, timeout, check_cancelled=None):
    return CommandResult(0, "", "")


def renderer(streamer, runner=ok_runner):
    return FFmpegRenderer(Path("ffmpeg.exe"), runner=runner, streamer=streamer)


def test_success_replaces_target_and_reports_progress(tmp_path):
    output = tmp_path / "saida.mp4"
    output.write_bytes(b"antigo")
    seen = []

    renderer(Streamer()).render(plan(), output, seen.append, lambda: None)

    assert output.read_bytes() == b"video"
    assert seen == [42, 85, 87, 90]  # partes até 95%, junção até o total; nunca passa
    assert [p.name for p in tmp_path.iterdir()] == ["saida.mp4"]


@pytest.mark.parametrize("streamer", [Streamer(returncode=1), Streamer(error=KeyboardInterrupt())])
def test_failure_or_cancel_keeps_previous_file_and_no_leftovers(tmp_path, streamer):
    output = tmp_path / "saida.mp4"
    output.write_bytes(b"antigo")

    with pytest.raises((RenderError, KeyboardInterrupt)):
        renderer(streamer).render(plan(), output, lambda f: None, lambda: None)

    assert output.read_bytes() == b"antigo"
    assert [p.name for p in tmp_path.iterdir()] == ["saida.mp4"]


def test_encoder_is_tested_once_and_failure_stops_export(tmp_path):
    calls = []

    def runner(args, timeout, check_cancelled=None, **_kwargs):
        calls.append(args)
        return CommandResult(1, "", "Unknown encoder 'libx264'")

    with pytest.raises(RenderError, match="libx264"):
        renderer(Streamer(), runner).render(plan(), tmp_path / "x.mp4", print, lambda: None)
    assert not (tmp_path / "x.mp4").exists()

    good = renderer(Streamer(), ok_runner)
    good.check_encoder()
    good.check_encoder()


def test_many_clips_are_exported_in_parts_and_joined(tmp_path):
    many = tuple(VideoSegment(1, media(), Fraction(0)) for _ in range(90))
    streamer = Streamer(lines=("frame=1",))
    seen = []
    renderer(streamer).render(plan(segments=many), tmp_path / "x.mp4", seen.append, lambda: None)
    videos = [a for a in streamer.calls if a[-1].endswith(".mp4") and "concat" not in a]
    assert len(videos) == 4  # 24 + 24 + 24 + 18 entradas
    assert all(a.count("-i") <= 24 for a in streamer.calls)
    assert seen == [0, 23, 46, 69, 85]  # somado entre as partes (95%), depois a junção
    final = streamer.calls[-1]
    assert final[final.index("-c:v") + 1] == "copy" and "aac" in final
    assert final.count("concat") == 2 and (tmp_path / "x.mp4").read_bytes() == b"video"


@pytest.mark.parametrize("frames", [1, 2, 7, 1001, 108_000])
def test_seek_time_never_lands_after_the_frame(frames):
    exact = Fraction(frames * 1001, 30000)

    text = _seconds(exact)

    assert exact - Fraction(1, 1_000_000) < Fraction(text) <= exact


def test_encoder_check_uses_the_same_features_as_export():
    seen = {}

    def runner(args, timeout, check_cancelled=None, **_kwargs):
        seen["args"] = args
        seen["graph"] = Path(args[args.index("-/filter_complex") + 1]).read_text(encoding="utf-8")
        return CommandResult(0, "", "")

    renderer(Streamer(), runner).check_encoder()

    assert "libx264" in seen["args"] and "aac" in seen["args"]
    assert "[v]" in seen["graph"] and "[a]" in seen["graph"]


def test_volume_fades_and_limiter_in_the_graph():
    source = media()
    audio = (
        AudioPiece(
            source, 1, Fraction(0), Fraction(0), Fraction(4), volume=150, fade_in=Fraction(1),
            fade_out=Fraction(2),
        ),
    )  # fmt: skip
    video = (VideoSegment(60, source, offset=30, clip_frames=120, fade_in=45, fade_out=30),)
    built = build_graph(RenderPlan(NTSC, 640, 360, 60, video, audio))[1]

    assert "volume=1.50," in built
    assert "afade=t=in:st=0:d=1.000000" in built
    assert "afade=t=out:st=2.000000:d=2.000000" in built
    assert "alimiter=limit=0.97:level=false:latency=true" in built  # volume acima de 100%
    assert "setpts=(N+30)*1001/30000/TB,fade=t=in:st=0:d=1.501500" in built
    assert "fade=t=out:st=3.003000:d=1.001000" in built


def test_untouched_audio_has_no_effects_or_limiter():
    built = build_graph(plan(audio_pieces=1))[1]
    assert "alimiter" not in built and "volume=" not in built and "fade" not in built


def test_speed_reads_more_source_and_keeps_exact_output():
    source = media()
    audio = (AudioPiece(source, 1, Fraction(2), Fraction(0), Fraction(2), speed=Fraction(2)),)
    video = (VideoSegment(60, source, Fraction(2), speed=Fraction(2)),)
    inputs, built, _ = build_graph(RenderPlan(FrameRate.FPS_30, 640, 360, 60, video, audio))

    assert inputs[0][inputs[0].index("-t") + 1] == "5.000000"  # 2 s na tela = 4 s + margem
    # o som começa 0,2 s antes, para compensar o adiantamento do atempo
    assert inputs[1][inputs[1].index("-ss") + 1] == "1.800000"
    assert inputs[1][inputs[1].index("-t") + 1] == "5.200000"
    assert "setpts=(PTS-STARTPTS)*1/2,fps=30/1" in built
    assert "atrim=end_sample=201600," in built  # 4,2 s do arquivo
    assert "atempo=2.000000,atrim=start_sample=4332," in built  # (0,1 - 0,00975) s
    assert "apad,atrim=end_sample=96000" in built  # exatamente 2 s


@pytest.mark.parametrize(
    ("speed", "chain"),
    [
        (Fraction(1), ""),
        (Fraction(1, 2), "atempo=0.500000,"),
        (Fraction(1, 4), "atempo=0.500000,atempo=0.500000,"),
        (Fraction(4), "atempo=4.000000,"),
    ],
)
def test_tempo_is_chained_below_half(speed, chain):
    assert _tempo(speed) == chain


def test_color_is_applied_before_padding_and_fades():
    video = (
        VideoSegment(
            30, media(), clip_frames=30, fade_in=10, brightness=100, contrast=-100, saturation=-100
        ),
    )
    built = build_graph(RenderPlan(NTSC, 640, 360, 30, video, ()))[1]

    eq = "eq=brightness='(100)/300':contrast='1+(-100)/200':saturation='1+(-100)/100',"
    assert built.index(eq) < built.index("pad=640:360") < built.index("fade=t=in")
    assert "eq=" not in build_graph(plan())[1]


def test_still_is_cached_and_failures_leave_nothing(tmp_path):
    calls = []

    def runner(args, timeout, check_cancelled=None, **_kwargs):
        calls.append(args)
        Path(args[-1]).write_bytes(b"png")
        return CommandResult(0, "", "")

    engine = renderer(Streamer(), runner)
    original = tmp_path / "a.mp4"
    original.write_bytes(b"x")
    source = media()
    source = MediaSource(source.media_id, original, source.fingerprint, source.info)
    still = plan(audio_pieces=0, segments=(VideoSegment(1, source, saturation=10),))

    first = engine.render_still(still, tmp_path / "q")
    assert engine.render_still(still, tmp_path / "q") == first and len(calls) == 1
    assert [p.name for p in (tmp_path / "q").iterdir()] == [first.name]
    original.write_bytes(b"regravado")  # mesmo MediaSource, arquivo novo
    assert engine.render_still(still, tmp_path / "q") != first

    def failing(args, timeout, check_cancelled=None, **_kwargs):
        Path(args[-1]).write_bytes(b"meio")
        return CommandResult(1, "", "erro")

    with pytest.raises(RenderError):
        renderer(Streamer(), failing).render_still(still, tmp_path / "f")
    assert list((tmp_path / "f").iterdir()) == []


def test_transition_window_uses_xfade_and_negative_offset_for_fades():
    source = media()
    left = VideoSegment(10, source, Fraction(5), offset=20, clip_frames=25, fade_out=3)
    right = VideoSegment(10, source, Fraction(1), offset=-5, clip_frames=30, fade_in=8)
    window = TransitionSegment(10, left, right, "slide", "down")
    built = build_graph(RenderPlan(FrameRate.FPS_30, 640, 360, 10, (window,), ()))[1]

    assert "[v0a][v0b]xfade=transition=slidedown:duration=0.333333:offset=0" in built
    assert "trim=end_frame=10,setpts=PTS-STARTPTS[v0]" in built
    assert "setpts=(N-5)*1/30/TB" in built and "setpts=(N+20)*1/30/TB" in built
    assert "concat=n=1" in built


def test_still_selects_the_requested_frame(tmp_path):
    seen = {}

    def runner(args, timeout, check_cancelled=None, **_kwargs):
        seen["graph"] = Path(args[args.index("-/filter_complex") + 1]).read_text(encoding="utf-8")
        Path(args[-1]).write_bytes(b"png")
        return CommandResult(0, "", "")

    original = tmp_path / "a.mp4"
    original.write_bytes(b"x")
    base = media()
    source = MediaSource(base.media_id, original, base.fingerprint, base.info)
    plan_ = RenderPlan(FrameRate.FPS_30, 64, 64, 4, (VideoSegment(4, source),), (), 3)

    renderer(Streamer(), runner).render_still(plan_, tmp_path / "q")

    assert r"select=eq(n\,3)" in seen["graph"]


def test_keyframes_become_per_frame_expressions_in_source_time():
    keys = (Keyframe(Fraction(1), 0), Keyframe(Fraction(3), 60, Interpolation.HOLD),
            Keyframe(Fraction(4), 30))  # fmt: skip
    video = (VideoSegment(30, media(), Fraction(2), speed=Fraction(2), brightness_keys=keys),)
    audio = (AudioPiece(media(), 1, Fraction(2), Fraction(0), Fraction(1), volume_keys=keys),)
    built = build_graph(RenderPlan(FrameRate.FPS_30, 640, 360, 30, video, audio))[1]

    source = "(2.000000+t*2.000000)"
    assert "eq=eval=frame:brightness='(if(lt(" + source in built
    assert f"if(lt({source},1.000000),0," in built
    assert f"(0+(60)*({source}-1.000000)/2.000000)" in built  # linear de 1 s a 3 s
    assert f"if(lt({source},4.000000),60,30)" in built  # hold entre 3 s e 4 s
    assert "volume=volume='(if(lt((2.000000+t*1.000000)" in built and ":eval=frame," in built


@pytest.mark.parametrize("count", [1, 2, 3, 100, 3000])
def test_expression_follows_value_at_without_deep_nesting(count):
    """O FFmpeg recusa cerca de 100 níveis de ``if``: a expressão é uma árvore."""
    keys = tuple(
        Keyframe(Fraction(i, 2), i * 37 % 201, Interpolation.HOLD if i % 5 == 0 else
                 Interpolation.LINEAR)
        for i in range(count)
    )  # fmt: skip
    value = AnimatedValue(100, keys)
    built = _expression(value, "t")
    depth = deepest = 0
    for sign in re.findall(r"[()]", built):
        depth += 1 if sign == "(" else -1
        deepest = max(deepest, depth)
    assert deepest < 20
    code = compile(built.replace("if(", "choose("), "expressão", "eval")
    names = {"choose": lambda test, yes, no: yes if test else no, "lt": lambda a, b: a < b}
    last = float(keys[-1].time)
    for time in (-1.0, 0.0, 0.25, 0.5, last / 2, last - 0.125, last, last + 5):
        expected = float(value.value_at(Fraction(time)))
        assert eval(code, {**names, "t": time}) == pytest.approx(expected)


def test_animated_volume_above_100_turns_on_the_limiter():
    keys = (Keyframe(Fraction(0), 50), Keyframe(Fraction(1), 180))
    audio = (AudioPiece(media(), 1, Fraction(0), Fraction(0), Fraction(1), volume_keys=keys),)
    built = build_graph(RenderPlan(NTSC, 640, 360, 30, (VideoSegment(30),), audio))[1]
    assert "alimiter" in built


def test_neutral_framing_keeps_the_fit_and_pad_chain():
    """Sem enquadramento, o grafo é o de sempre (escala que encaixa + bordas)."""
    built = build_graph(plan())[1]
    assert "force_original_aspect_ratio=decrease" in built and "pad=1280:720" in built
    assert "overlay" not in built


def test_framing_scales_the_fit_and_overlays_on_black_with_the_focus_centered():
    video = (VideoSegment(30, media(), Fraction(2), clip_frames=30, fade_in=5, zoom=317,
                          focus_x=250, brightness=10),)  # fmt: skip
    built = build_graph(RenderPlan(NTSC, 1080, 1920, 30, video, ()))[1]

    assert ",pad=" not in built and "force_original_aspect_ratio" not in built
    assert "scale=w='max(2,trunc(iw*min(1080/iw,1920/ih)*(317)/200)*2)'" in built
    assert "eval=frame" not in built  # sem keyframes: calcula uma vez
    assert "color=c=black:s=1080x1920:r=30000/1001" in built
    assert "overlay=x='(1080-w*(250)/500)/2':y='(1920-h*(500)/500)/2'" in built
    # cor antes da escala; fade depois da sobreposição (a tela inteira vai ao preto)
    assert built.index("eq=") < built.index("scale=w=") < built.index("overlay=")
    assert built.index("overlay=") < built.index("fade=t=in") < built.index("trim=end_frame=30")


def test_framing_keyframes_are_evaluated_per_frame_in_source_time():
    keys = (Keyframe(Fraction(2), 100), Keyframe(Fraction(4), 400, Interpolation.HOLD))
    video = (VideoSegment(30, media(), Fraction(2), speed=Fraction(2), zoom_keys=keys),)
    built = build_graph(RenderPlan(NTSC, 1080, 1920, 30, video, ()))[1]

    assert built.count("eval=frame") == 2  # escala e posição
    assert "(2.000000+t*2.000000)" in built
    assert "(100+(300)*((2.000000+t*2.000000)-2.000000)/2.000000)" in built


def test_framed_pieces_of_a_transition_get_their_own_labels():
    left = VideoSegment(10, media(), Fraction(1), zoom=200)
    right = VideoSegment(10, media("b.mp4"), Fraction(1), focus_x=0)
    window = TransitionSegment(10, left, right, "wipe", "left")
    built = build_graph(RenderPlan(NTSC, 1080, 1920, 10, (window,), ()))[1]

    assert "[bg0][fg0]overlay" in built and "[bg1][fg1]overlay" in built
    assert "xfade=transition=wipeleft" in built


def test_missing_caption_font_stops_before_any_part(tmp_path):
    from app.domain.export.plan import CaptionCue

    streamer = Streamer()
    captioned = RenderPlan(
        NTSC, 1280, 720, 90, plan().video, (), captions=(CaptionCue(60, 80, "Oi"),)
    )
    with pytest.raises(RenderError, match="fonte"):
        FFmpegRenderer(
            Path("ffmpeg.exe"), runner=ok_runner, streamer=streamer, fonts=tmp_path
        ).render(captioned, tmp_path / "x.mp4", lambda f: None, lambda: None)
    assert streamer.calls == []
