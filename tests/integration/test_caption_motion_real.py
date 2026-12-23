"""Legendas animadas gravadas pelo libass: o mesmo quadro na exportação, no trecho do preview e
no quadro pausado, com a legenda atravessando divisas; quebra de linha e empilhamento firmes."""

from dataclasses import replace
from fractions import Fraction

import pytest
from PySide6.QtGui import QImage
from tests.integration.test_effect_preview_real import difference, gray
from tests.integration.test_render_real import binaries, make

from app.application.commands.timeline import AddMediaToTimeline, SplitClip, execute
from app.application.use_cases import ExportService, build_render_plan, build_still_plan
from app.application.use_cases.caption_sample import caption_sample_plan, sample_pictures
from app.application.use_cases.effect_preview import chunk_plan, effect_chunks
from app.core.bootstrap import fonts_folder
from app.domain.captions import (
    Caption,
    CaptionAnimation,
    CaptionBackground,
    CaptionPosition,
    CaptionStyle,
    CaptionWord,
    new_caption_id,
)
from app.domain.export.plan import CaptionCue, CueWord, RenderPlan, VideoSegment
from app.domain.project import AceClipProject, FrameRate, Resolution
from app.infrastructure.ffmpeg import FFmpegRenderer, FFprobeMediaProber

__all__ = ["binaries", "make"]
pytestmark = pytest.mark.integration
MOVING = [kind for kind in CaptionAnimation if kind is not CaptionAnimation.NONE]
START = 105  # a 0,5 s da divisa do primeiro trecho do preview (4 s)


def renderer(binaries, **kwargs):
    return FFmpegRenderer(binaries.ffmpeg, fonts=fonts_folder(), **kwargs)


def talking(binaries, make, resolution=Resolution.HD_720, rate=FrameRate.FPS_30):
    path = make("cinza.mp4", "-f", "lavfi", "-i", "color=c=0x303030:s=640x360:d=8:r=30",
                "-c:v", "libx264", "-pix_fmt", "yuv420p")  # fmt: skip
    project = AceClipProject.create("P", frame_rate=rate, resolution=resolution)
    source = FFprobeMediaProber(binaries.ffprobe).probe(path)
    project.add_media(source)
    execute(project, AddMediaToTimeline(source.media_id))
    spoken = enumerate(("Olha", "que", "jogada", "incrível", "essa", "aí"))
    words = tuple(CaptionWord(3500 + 250 * n, 3750 + 250 * n, word) for n, word in spoken)
    text = "Olha que jogada incrível essa aí"
    project.replace_captions(
        {source.media_id}, (Caption(new_caption_id(), source.media_id, 3500, 5000, text, words),)
    )
    return project


def render(binaries, project, output, **kwargs):
    service = ExportService(renderer(binaries, **kwargs))
    plan, output = service.prepare(project, output)
    service.run(plan, output)
    return gray(binaries, output)


@pytest.mark.parametrize(
    ("resolution", "rate", "position"),
    [
        (Resolution.HD_720, FrameRate.FPS_30, CaptionPosition.BOTTOM),
        (Resolution.VERTICAL_FULL_HD, FrameRate.NTSC_29_97, CaptionPosition.MIDDLE),
    ],
)
def test_export_preview_and_paused_frame_agree(
    binaries, make, tmp_path, resolution, rate, position
):
    project = talking(binaries, make, resolution, rate)
    base = CaptionStyle(position=position, offset_y=5)
    project.set_caption_style(base)
    still = render(binaries, project, tmp_path / "parado.mp4")
    # o corte no meio da legenda obriga a exportação a dividi-la em duas partes
    execute(project, SplitClip(next(iter(project.timeline.clips())).clip_id, START + 12))
    for kind in MOVING:
        style = CaptionStyle(position=position, offset_y=5, animation=kind,
                             animation_intensity=100, animation_speed=60)  # fmt: skip
        project.set_caption_style(style)
        frames = render(binaries, project, tmp_path / f"{kind}.mp4", max_inputs=1)
        assert len(frames) == len(still)
        changed = [difference(a, b) for a, b in zip(frames, still, strict=True)]
        moving = max(range(START, START + 45), key=lambda n: changed[n])
        assert changed[moving] > 0.5, kind
        assert max(changed[: START - 1]) < 0.3  # fora da legenda, nada muda
        checked = 0
        for chunk in effect_chunks(project):
            shown = gray(binaries, renderer(binaries).render_preview(
                chunk_plan(project, chunk), tmp_path / "trechos"))  # fmt: skip
            for n in range(max(START, chunk.start), min(START + 45, chunk.end)):
                same_moment(shown[n - chunk.start], frames, n, kind)
                checked += 1
        assert checked == 45
        for n in (START + 2, START + 14, moving):  # antes e depois do corte
            picture = ExportService(renderer(binaries)).still(
                build_still_plan(project, n), tmp_path / "quadros"
            )
            (paused,) = gray(binaries, picture)
            same_moment(paused, frames, n, kind)


def drawing_difference(a, b):
    """Sem contar o fundo liso, que a compressão pode deixar um nível acima ou abaixo."""
    return sum(abs((x - a[0]) - (y - b[0])) for x, y in zip(a, b, strict=True)) / len(a)


def same_moment(picture, frames, number, kind):
    """O quadro é aquele, e não um vizinho (a compressão muda tudo em cerca de 1 nível
    e quase apaga uma palavra que ainda está surgindo)."""
    errors = [drawing_difference(picture, frames[number + step]) for step in (0, -1, 1)]
    assert errors[0] < 1 and errors[0] <= min(errors) + 0.1, (kind, number, errors)


def rows(frame, width=96):
    """Linhas da imagem pequena que têm texto."""
    lines = [frame[i : i + width] for i in range(0, len(frame), width)]
    return [n for n, line in enumerate(lines) if max(line) > 90]


def drawn(binaries, folder, cues, frames, **style):
    plan = RenderPlan(
        FrameRate.FPS_30, 1280, 720, frames, (VideoSegment(frames),), (), captions=tuple(cues),
        caption_style=CaptionStyle(**style),
    )  # fmt: skip
    return gray(binaries, renderer(binaries).render_preview(plan, folder))[:frames]


def test_growing_never_changes_the_line_breaks(binaries, tmp_path):
    """Textos perto da largura da tela: uma linha a mais ou a menos mudaria a altura."""
    text = "Uma legenda comprida o bastante para chegar bem perto da borda da tela"
    for cut in range(40, len(text), 7):
        cue = CaptionCue(0, 30, text[:cut].strip())
        frames = drawn(binaries, tmp_path, [cue], 30, animation=CaptionAnimation.BEAT,
                       animation_intensity=100, highlight=None)  # fmt: skip
        heights = {len(rows(frame)) for frame in frames}
        assert max(heights) - min(heights) <= 2, (cut, heights)  # 24% de uma ou duas linhas


@pytest.mark.parametrize("style", [
    {"animation": CaptionAnimation.SHAKE},
    {"animation": CaptionAnimation.SHAKE, "glow": "#00E5FF"},
    {"animation": CaptionAnimation.ZOOM, "background": CaptionBackground.BOX, "shadow": 60},
    {"animation": CaptionAnimation.SHAKE, "position": CaptionPosition.MIDDLE},
])  # fmt: skip
def test_two_captions_at_once_stay_apart_and_never_trade_places(binaries, tmp_path, style):
    long, short = CaptionCue(0, 60, "COMPRIDA COMPRIDA COMPRIDA"), CaptionCue(10, 60, "SEGUNDA")
    both = drawn(binaries, tmp_path, [long, short], 60, highlight=None, **style)
    alone = drawn(binaries, tmp_path, [long], 60, highlight=None, **(style | {"glow": None}))

    def wide(frame):
        """Linhas da imagem em que está a legenda comprida."""
        lines = [frame[i : i + 96] for i in range(0, len(frame), 96)]
        return [n for n, line in enumerate(lines) if sum(v > 90 for v in line) > 18]

    places = [wide(frame) for frame in both[10:]]
    assert all(places) and max(p[0] for p in places) - min(p[0] for p in places) <= 2
    for frame, single in zip(both[20:], alone[20:], strict=True):
        lit = sum(v > 90 for v in frame)
        assert lit > 1.15 * sum(v > 90 for v in single)  # a curta aparece fora da comprida


def test_the_box_has_a_single_tone_while_typing(binaries, make, tmp_path):
    cue = CaptionCue(0, 60, "Uma frase para digitar", ())
    path = make("claro.mp4", "-f", "lavfi", "-i", "color=c=0xC0C0C0:s=1280x720:d=2:r=30",
                "-c:v", "libx264", "-pix_fmt", "yuv420p")  # fmt: skip
    source = FFprobeMediaProber(binaries.ffprobe).probe(path)
    style = CaptionStyle(background=CaptionBackground.BOX, animation=CaptionAnimation.TYPEWRITER)
    plan = RenderPlan(
        FrameRate.FPS_30, 1280, 720, 60, (VideoSegment(60, source, Fraction(0)),), (),
        captions=(cue,), caption_style=style, still_index=20,
    )  # fmt: skip
    image = QImage(str(renderer(binaries).render_still(plan, tmp_path / "q")))
    grays = [[image.pixelColor(x, y).green() for x in range(image.width())]
             for y in range(image.height())]  # fmt: skip
    box = next(row for row in grays if sum(v < 100 for v in row) > 200)  # 1ª linha da caixa
    inner = grays[grays.index(box) + 2]  # acima das letras
    dark = [v for v in inner if v < 100]
    assert len(dark) > 200 and max(dark[3:-3]) - min(dark[3:-3]) <= 6


def test_glow_box_and_fine_adjustments_are_drawn(binaries, tmp_path):
    cue = [CaptionCue(0, 2, "Texto de teste")]

    def light(**style):
        return sum(drawn(binaries, tmp_path, cue, 2, **style)[0])

    plain = light()
    assert light(glow="#FFFFFF") > 1.3 * plain
    assert light(scale=160) > 1.6 * plain
    wide, normal = (
        max(sum(v > 60 for v in frame[i : i + 96]) for i in range(0, len(frame), 96))
        for frame in (drawn(binaries, tmp_path, cue, 2, spacing=s)[0] for s in (40, 0))
    )
    assert wide > normal


def test_the_dialog_sample_moves(binaries, make, tmp_path):
    project = talking(binaries, make)
    style = CaptionStyle("Impact", animation=CaptionAnimation.TYPEWRITER,
                         background=CaptionBackground.BOX)  # fmt: skip
    plan = caption_sample_plan(project, style)
    assert plan.captions[0].text.startswith("Olha") and plan.video[0].media is not None
    assert plan.video[0].source_start == Fraction(7, 2)
    count = sample_pictures(plan)
    strip = ExportService(renderer(binaries)).strip(plan, count, tmp_path / "amostras")
    assert strip.is_file() and build_render_plan(project).captions


@pytest.mark.parametrize("position", list(CaptionPosition))
def test_a_marked_word_elsewhere_does_not_move_the_other_boxes(binaries, tmp_path, position):
    """Com uma palavra marcada, a caixa e as letras são desenhadas em separado. Quem não tem
    marca precisa sair igual, porque cada parte da exportação só conhece as suas legendas."""
    first, second = CaptionCue(0, 10, "Uma legenda sem marca"), CaptionCue(0, 10, "ao mesmo tempo")
    spoken = replace(first, words=tuple(
        CueWord(3 * n, 3 * n + 3, w) for n, w in enumerate(first.text.split())))  # fmt: skip
    marked = CaptionCue(15, 25, "outra com marca", emphasis=(0,))
    style = {"background": CaptionBackground.BOX, "position": position}
    for cues in ([first], [spoken], [first, second]):
        alone = drawn(binaries, tmp_path, cues, 30, **style)
        together = drawn(binaries, tmp_path, [*cues, marked], 30, **style)
        assert max(alone[5]) > 60
        assert difference(alone[5], together[5]) < 0.05
