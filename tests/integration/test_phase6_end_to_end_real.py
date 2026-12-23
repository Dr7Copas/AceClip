"""Fechamento da Fase 6: cada recurso da fase pelo caminho da interface, com os serviços
reais do app (FFprobe, biblioteca, exportação pelo FFmpeg). Clipes, imagem e fonte
sintéticos (a fonte é uma cópia da Anton do AceClip).

Importar não põe nada sozinho; depois, por cliques: efeito sonoro da biblioteca no
cursor, clarão em todos os cortes, legenda em cima com destaque verde, uma fonte e uma
imagem do usuário pela biblioteca, um logo e um texto por cima. Salvar, fechar, reabrir e
exportar: tudo é conferido no arquivo final.
"""

import array
import json
import os
import shutil
import subprocess
from dataclasses import replace
from fractions import Fraction

import pytest
from PySide6.QtGui import QColor, QImage
from tests.integration.test_render_parts_real import gray_means
from tests.integration.test_render_real import binaries, make

from app.application.commands.timeline import AddMediaToTimeline
from app.application.ports import CloseDecision
from app.core.bootstrap import bootstrap_runtime, fonts_folder
from app.domain.captions import (
    DEFAULT_CAPTION_STYLE,
    Caption,
    CaptionPosition,
    CaptionStyle,
    new_caption_id,
)
from app.domain.frame_rate import FrameRate
from app.domain.overlays import OverlayKind, OverlayPosition
from app.domain.project import Resolution
from app.domain.timeline import TrackKind
from app.infrastructure.filesystem import APP_HOME_ENV
from app.ui.main_window import MainWindow

__all__ = ["binaries", "make"]

pytestmark = pytest.mark.integration
WAIT_MS = 180_000
W, H, FPS = 640, 360, 30
EFFECT_AT = 75  # quadro do efeito sonoro (2,5 s)
CLICK_AT = 150
LOGO_FROM = 20  # o logo vai do cursor (quadro 20) até o fim


def rgb_frames(binaries, video):
    raw = subprocess.run(
        [str(binaries.ffmpeg), "-v", "error", "-i", str(video), "-f", "rawvideo",
         "-pix_fmt", "rgb24", "-"],
        check=True, capture_output=True, timeout=120,
    ).stdout  # fmt: skip
    size = W * H * 3
    return [raw[i : i + size] for i in range(0, len(raw), size)]


def pixel(frame, x, y):
    i = (y * W + x) * 3
    return tuple(frame[i : i + 3])


def reddish(rgb):
    return rgb[0] > rgb[1] + 60 and rgb[0] > rgb[2] + 60


def first_sound(binaries, video):
    """Começo do primeiro som do arquivo, em segundos."""
    raw = subprocess.run(
        [str(binaries.ffmpeg), "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar",
         "48000", "-f", "s16le", "-"],
        check=True, capture_output=True, timeout=120,
    ).stdout  # fmt: skip
    samples = array.array("h", raw)
    peak = max(abs(v) for v in samples)
    return next(i for i, v in enumerate(samples) if abs(v) > peak / 10) / 48_000


def test_phase6_features_by_clicks_survive_reopening_and_reach_the_export(
    binaries, make, qtbot, tmp_path, prompts, preview_player, isolated_logging
):
    context = bootstrap_runtime({**os.environ, APP_HOME_ENV: str(tmp_path / "home")})
    managers = (context.tasks, context.thumbnail_tasks, context.visual_tasks,
                context.analysis_tasks, context.export_tasks, context.model_tasks)  # fmt: skip
    try:
        clips = [
            make(f"{name}.mp4", "-f", "lavfi", "-i", f"color={color}:s=320x180:d=3:r=30",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p")
            for name, color in (("a", "black"), ("b", "0x505050"), ("c", "0x282828"))
        ]  # fmt: skip
        window = MainWindow(
            context.projects, context.recent_projects, context.settings, context.tasks,
            context.media_import, prompts=prompts, preview_player=preview_player,
            export=context.export, export_tasks=context.export_tasks, library=context.library,
        )  # fmt: skip
        qtbot.addWidget(window, before_close_func=lambda _w: setattr(
            prompts, "default_unsaved_answer", CloseDecision.DISCARD))  # fmt: skip
        workspace, screen = window.workspace, window.editor_screen
        view = screen.timeline_panel.view
        assert workspace.new_project("Fase 6", FrameRate.FPS_30, Resolution(W, H))

        # 1. importar não põe nada sozinho
        done = []
        assert window.import_paths(clips, done.append)
        qtbot.waitUntil(lambda: bool(done), timeout=WAIT_MS)
        project = workspace.document.project
        assert project.overlays == () and project.caption_style == DEFAULT_CAPTION_STYLE
        assert not project.timeline.has_clips
        ids = [project.media[i].media_id for i in range(3)]
        for number, media_id in enumerate(ids):
            # 2 s do meio de cada clipe de 3 s: sobra vídeo para as transições
            workspace.run_timeline(
                AddMediaToTimeline(media_id, start=number * 60, source_in=Fraction(1, 2),
                                   duration=60)
            )  # fmt: skip
        videos = [c for c in project.timeline.clips() if c.kind is TrackKind.VIDEO]
        assert len(videos) == 3 and not any(c.transition_out for c in videos)
        steps = len(workspace.history._undo)

        # 2. efeito da biblioteca no cursor (gerado pelo AceClip ao usar)
        library = screen.library_panel
        row = next(i for i in range(library.list.count())
                   if library.list.item(i).text().startswith("Impacto"))  # fmt: skip
        library.list.setCurrentRow(row)
        view.set_playhead(EFFECT_AT)
        library.place_button.click()
        qtbot.waitUntil(lambda: any(c.kind is TrackKind.AUDIO
                                    for c in workspace.document.project.timeline.clips()),
                        timeout=WAIT_MS)  # fmt: skip
        effect = next(c for c in project.timeline.clips() if c.kind is TrackKind.AUDIO)
        assert effect.start == EFFECT_AT

        # 2b. um clique de 12 ms que vem com o AceClip, em OGG, pelo mesmo botão
        library.search.setText("Clique de botão 2 kenney")
        assert library.list.item(0).text().startswith("Clique de botão 2  ")
        library.list.setCurrentRow(0)
        view.set_playhead(CLICK_AT)
        library.place_button.click()

        def at_click():
            clips = project.timeline.clips()
            return [c for c in clips if c.start == CLICK_AT and c.kind is TrackKind.AUDIO]

        qtbot.waitUntil(lambda: bool(at_click()), timeout=WAIT_MS)
        (click,) = at_click()
        path = project.media_by_id[click.media_id].path
        assert click.duration >= 1 and path.suffix == ".ogg" and "pacotes" in path.parts
        assert workspace.undo() and workspace.undo()  # tira o clique e a importação dele
        library.search.clear()

        # 3. clarão em todos os cortes
        view.select(videos[0].clip_id)
        section = screen.inspector.transition
        section.kind.setCurrentIndex(section.kind.findText("Clarão (passa pelo branco)"))
        section.apply_all_button.click()
        outs = [c.transition_out for c in project.timeline.clips() if c.kind is TrackKind.VIDEO]
        assert [o.kind if o else None for o in outs] == ["flash", "flash", None]

        # 4. legenda em cima, com destaque verde (pelo botão Estilo…)
        assert workspace.replace_captions(
            {ids[0]},
            (Caption(new_caption_id(), ids[0], 500, 2000, "OI"),),  # quadros 0 a 45
        )
        top = CaptionStyle(position=CaptionPosition.TOP, highlight="#00E676")
        window.captions._ask_style = lambda current, parent, fonts: top
        screen.captions_panel.style_button.click()
        assert project.caption_style == top

        # 5. fonte e imagem do usuário pela biblioteca; logo e texto por cima
        font = tmp_path / "minhas fontes" / "titulo.ttf"
        font.parent.mkdir()
        shutil.copyfile(fonts_folder() / "Anton-Regular.ttf", font)
        image = QImage(80, 80, QImage.Format.Format_ARGB32)
        image.fill(QColor(255, 0, 0, 128))
        logo = tmp_path / "logo.png"
        assert image.save(str(logo))
        library.kind_combo.setCurrentIndex(library.kind_combo.findData("fonte"))
        prompts.media_paths.append([font])
        library.add_button.click()
        assert ("Anton", font) in window.library.fonts()  # junto com as que vêm no AceClip
        library.kind_combo.setCurrentIndex(library.kind_combo.findData("imagem"))
        prompts.media_paths.append([logo])
        library.add_button.click()
        library.list.setCurrentRow(0)
        view.set_playhead(LOGO_FROM)
        window.overlays._ask = lambda overlay, rate, fonts, parent: replace(overlay, size=20)
        library.place_button.click()
        offered = []

        def text_answer(overlay, rate, fonts, parent):
            offered.extend(fonts)
            return replace(
                overlay, text="SIGA", font="Anton", font_path=font,
                position=OverlayPosition.BOTTOM_LEFT, color="#00FF00", size=12,
            )  # fmt: skip

        window.overlays._ask = text_answer
        screen.overlays_panel.text_button.click()
        assert ("Anton", font) in offered
        assert [o.kind for o in project.overlays] == [OverlayKind.IMAGE, OverlayKind.TEXT]
        assert project.overlays[0].start == LOGO_FROM and project.overlays[0].end == 180
        labels = [entry.label for entry in workspace.history._undo[steps:]]
        assert labels == [
            "importar mídia", "adicionar áudio no cursor", "ajustar transição",
            "transição em todos os cortes", "gerar legendas", "estilo das legendas",
            "pôr imagem por cima", "pôr texto por cima",
        ]  # fmt: skip

        # 6. salvar, fechar e reabrir
        saved = tmp_path / "projeto" / "fase6.aceclip"
        saved.parent.mkdir()
        prompts.save_paths.append(saved)
        assert workspace.save_as()
        before = (project.timeline, project.caption_style, project.overlays, project.captions)
        assert workspace.close_project()
        prompts.open_paths.append(saved)
        assert workspace.open_project()
        assert json.loads(saved.read_text(encoding="utf-8"))["format_version"] == 11
        project = workspace.document.project
        assert (project.timeline, project.caption_style, project.overlays,
                project.captions) == before  # fmt: skip

        # 7. exportar o projeto reaberto e conferir no arquivo
        output = tmp_path / "saida" / "fase 6.mp4"
        output.parent.mkdir()
        prompts.export_paths.append(output)
        window.export_video()
        qtbot.waitUntil(lambda: output.is_file() and window._export_task is None,
                        timeout=WAIT_MS)  # fmt: skip
        frames = rgb_frames(binaries, output)
        assert len(frames) == 180
        corner = (W - 14 - 36, 14 + 36)  # logo de 20% em cima à direita
        assert not reddish(pixel(frames[LOGO_FROM - 1], *corner))
        assert all(reddish(pixel(frames[f], *corner)) for f in (LOGO_FROM, 100, 179))
        # quadro 30: legenda branca no terço de cima; texto verde (desde o 20) embaixo à esquerda
        white = [(x, y) for y in range(0, H, 2) for x in range(0, W, 2)
                 if min(pixel(frames[30], x, y)) > 220]  # fmt: skip
        assert white and all(y < H // 3 for _x, y in white)
        green = [(x, y) for y in range(0, H, 2) for x in range(0, W, 2)
                 if (p := pixel(frames[30], x, y))[1] > 200 and p[0] < 80]  # fmt: skip
        assert green and all(x < W // 2 and y > H // 2 for x, y in green)
        # clarão nos dois cortes (os clipes são escuros)
        means = gray_means(binaries, output)
        for cut in (60, 120):
            assert max(means[cut - 10 : cut + 10]) > 200, cut
        assert max(means[30:45]) < 120
        # o impacto começa no quadro em que foi posto
        assert abs(first_sound(binaries, output) - EFFECT_AT / FPS) <= 0.02
    finally:
        for manager in managers:
            manager.shutdown(wait=True, timeout=10)
