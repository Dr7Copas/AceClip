"""Efeitos dos clipes no vídeo de verdade: força 0 não muda nada, dividir o clipe não faz o
movimento pular, a tabela de cores não pinta as bordas, e o preview mostra o que sai."""

import subprocess
from dataclasses import replace
from fractions import Fraction

import pytest
from PySide6.QtGui import QImage
from tests.integration.test_effect_preview_real import difference, gray, moving, videos
from tests.integration.test_render_real import binaries, export, make, project_with
from tests.unit.domain.test_cube import rows

from app.application.commands.timeline import (
    SetEffects,
    SetFraming,
    SetTransition,
    SplitClip,
    execute,
)
from app.application.use_cases import build_render_plan, build_still_plan
from app.application.use_cases.effect_preview import chunk_plan, effect_chunks
from app.domain.export.plan import RenderError
from app.domain.project import FrameRate, Resolution
from app.domain.timeline import (
    AnimatedValue,
    ClipEffect,
    EffectKind,
    Keyframe,
    Transition,
    TransitionKind,
)
from app.infrastructure.ffmpeg import FFmpegRenderer
from app.infrastructure.ffmpeg.render_graph import build_graph

__all__ = ["binaries", "make"]
pytestmark = pytest.mark.integration


@pytest.fixture
def red(tmp_path):
    """Tabela que troca tudo por vermelho, num caminho com espaço, acento e apóstrofo."""
    path = tmp_path / "copo d'água é.cube"
    table = "".join("1 0 0\n" for _line in rows(2).splitlines())
    path.write_text("LUT_3D_SIZE 2\n" + table, encoding="utf-8")
    return path


def effect(kind, amount=70, file=None):
    value = amount if isinstance(amount, AnimatedValue) else AnimatedValue(amount)
    return ClipEffect(kind, value, file=file if kind is EffectKind.LUT else None)


def frames(binaries, plan, folder, engine=None):
    """Os quadros do grafo, sem codificar, em tamanho cheio (yuv420p)."""
    folder.mkdir(exist_ok=True)
    plan = replace(plan, audio=())
    (engine or FFmpegRenderer(binaries.ffmpeg))._work_files(plan, folder)
    inputs, graph, _audio = build_graph(plan)
    (folder / "g.txt").write_text(graph, encoding="utf-8")
    raw = subprocess.run(
        [str(binaries.ffmpeg), "-v", "error", "-nostdin", *(a for one in inputs for a in one),
         "-/filter_complex", "g.txt", "-map", "[video]", "-frames:v", str(plan.total_frames),
         "-f", "rawvideo", "-"],
        check=True, capture_output=True, timeout=60, cwd=folder,
    ).stdout  # fmt: skip
    size = plan.width * plan.height * 3 // 2
    return [raw[i : i + size] for i in range(0, len(raw), size)]


@pytest.mark.parametrize("kind", list(EffectKind))
def test_zero_is_untouched_and_a_split_changes_nothing(binaries, make, tmp_path, red, kind):
    path = moving(make, "a.mp4", 3)
    project = project_with(
        binaries, [(path, 60)], rate=FrameRate.FPS_30, resolution=Resolution(320, 180)
    )
    clip_id = videos(project)[0].clip_id
    plain = frames(binaries, build_render_plan(project), tmp_path / "w")
    points = ((0, 0), ("0.5", 0), ("0.7", 90), ("1.2", 90), ("1.4", 0))
    window = AnimatedValue(0, tuple(Keyframe(Fraction(time), value) for time, value in points))
    execute(project, SetEffects(clip_id, (effect(kind, window, red),)))
    whole = frames(binaries, build_render_plan(project), tmp_path / "w")
    assert whole[:16] == plain[:16] and whole[42:] == plain[42:]
    assert any(a != b for a, b in zip(whole[16:42], plain[16:42], strict=True))

    execute(project, SplitClip(clip_id, 23))
    split = frames(binaries, build_render_plan(project), tmp_path / "w")
    assert len(split) == len(whole) == 60
    if kind is EffectKind.VHS:  # o grão recomeça; o resto é igual
        assert all(difference(a, b) < 8 for a, b in zip(whole, split, strict=True))
    else:  # só arredondamentos
        assert all(
            max(abs(x - y) for x, y in zip(a[::7], b[::7], strict=True)) <= 4
            for a, b in zip(whole, split, strict=True)
        )


def test_the_table_paints_the_image_and_not_the_borders(binaries, make, tmp_path, red):
    path = moving(make, "a.mp4", 2)
    project = project_with(
        binaries, [(path, 30)], rate=FrameRate.FPS_30, resolution=Resolution(360, 640)
    )
    clip_id = videos(project)[0].clip_id
    renderer = FFmpegRenderer(binaries.ffmpeg)

    def colors():
        image = QImage(str(renderer.render_still(build_still_plan(project, 5), tmp_path / "q")))
        width, height = image.width(), image.height()
        return image.pixelColor(width // 2, height // 2), image.pixelColor(width // 2, 5)

    for zoom in (100, 120):  # os dois caminhos do enquadramento
        execute(project, SetFraming(clip_id, zoom, 500, 500))
        execute(project, SetEffects(clip_id, (effect(EffectKind.LUT, 100, red),)))
        middle, border = colors()
        assert middle.red() > 235 and max(middle.green(), middle.blue()) < 25
        assert max(border.red(), border.green(), border.blue()) < 8
    execute(project, SetEffects(clip_id, (effect(EffectKind.LUT, 50, red),)))
    assert colors()[0].red() > 100  # metade do caminho
    red.write_text("LUT_3D_SIZE 2\n", encoding="utf-8")  # estragado depois de escolhido
    with pytest.raises(RenderError, match="incompleta"):
        colors()
    red.unlink()
    with pytest.raises(RenderError, match="A tabela de cores"):
        colors()


def test_preview_and_export_agree_with_zoom_transition_and_parts(binaries, make, tmp_path, red):
    path = moving(make, "a.mp4", 6)
    project = project_with(
        binaries, [(path, 90)], rate=FrameRate.NTSC_29_97, resolution=Resolution.HD_720
    )
    first = videos(project)[0].clip_id
    execute(project, SplitClip(first, 40))
    second = videos(project)[1].clip_id
    execute(project, SetFraming(second, 140, 400, 500))
    execute(project, SetEffects(first, (effect(EffectKind.SHAKE), effect(EffectKind.VIGNETTE))))
    everything = tuple(effect(kind, 60, red) for kind in EffectKind if kind is not EffectKind.VHS)
    execute(project, SetEffects(second, everything))
    execute(project, SetTransition(first, Transition(TransitionKind.FADE, 12)))
    result = gray(binaries, export(binaries, project, tmp_path / "f.mp4"))
    assert len(result) == 90
    renderer = FFmpegRenderer(binaries.ffmpeg)
    seen = 0
    for chunk in effect_chunks(project):
        path = renderer.render_preview(chunk_plan(project, chunk), tmp_path / "p")
        for offset, picture in enumerate(gray(binaries, path)[: chunk.end - chunk.start]):
            assert difference(picture, result[chunk.start + offset]) < 6, chunk.start + offset
            seen += 1
    assert seen == 90
    for frame in (10, 41, 70):
        still = renderer.render_still(build_still_plan(project, frame), tmp_path / "q")
        assert difference(gray(binaries, still)[0], result[frame]) < 6, frame
