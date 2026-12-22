"""Sobreposições no plano: exportação (cortadas no fim do vídeo), quadro pausado (que passa
a precisar da imagem exata), partes e entradas contadas."""

from fractions import Fraction
from pathlib import Path

from tests.unit.application.test_caption_render_plan import media

from app.application.commands.timeline import AddMediaToTimeline, execute
from app.application.use_cases import build_render_plan, build_still_plan
from app.domain.export.plan import OverlayCue, RenderPlan, VideoSegment
from app.domain.overlays import Overlay, OverlayKind, new_overlay_id
from app.domain.project import AceClipProject, FrameRate
from app.infrastructure.ffmpeg.captions_ass import ass_document
from app.infrastructure.ffmpeg.render_graph import build_graph
from app.infrastructure.ffmpeg.render_parts import part_plan, split_video


def logo(start, end, name="logo.png"):
    return Overlay(new_overlay_id(), OverlayKind.IMAGE, start, end, image=Path(rf"C:\i\{name}"))


def project_with(*overlays):
    source = media()
    project = AceClipProject.create("P", frame_rate=FrameRate.FPS_30)
    project.add_media(source)
    execute(project, AddMediaToTimeline(source.media_id))  # 20 s = 600 quadros
    project.set_overlays(overlays)
    return project


def test_export_plan_cuts_overlays_at_the_end():
    inside, past, after = logo(0, 90), logo(500, 900), logo(700, 800)
    plan = build_render_plan(project_with(inside, past, after))
    assert plan.overlays == (OverlayCue(0, 90, inside), OverlayCue(500, 600, past))
    assert plan.user_files() == (Path(r"C:\i\logo.png"),) and not plan.burns_text


def test_paused_frame_with_an_overlay_needs_the_exact_image():
    overlay = logo(100, 200)
    project = project_with(overlay)
    assert build_still_plan(project, 99) is None
    still = build_still_plan(project, 150)
    assert still.overlays == (OverlayCue(0, 1, overlay),)


def test_parts_shift_overlays_and_count_their_inputs():
    a = media()
    segments = tuple(VideoSegment(30, a, Fraction(i)) for i in range(6))
    overlay = logo(45, 120)
    plan = RenderPlan(
        FrameRate.FPS_30, 640, 360, 180, segments, (), overlays=(OverlayCue(45, 120, overlay),)
    )
    plain = RenderPlan(FrameRate.FPS_30, 640, 360, 180, segments, ())
    assert len(split_video(plain, 2)) == 3
    parts = split_video(plan, 2)
    # onde a imagem aparece, ela ocupa uma das duas entradas
    assert [len(segs) for _o, segs in parts] == [1, 1, 1, 1, 2]
    shifted = [part_plan(plan, origin, segs).overlays for origin, segs in parts]
    assert shifted[0] == () and shifted[1] == (OverlayCue(15, 30, overlay),)
    assert shifted[2] == shifted[3] == (OverlayCue(0, 30, overlay),) and shifted[4] == ()


def test_graph_puts_images_by_frame_number_under_the_text():
    text = Overlay(new_overlay_id(), OverlayKind.TEXT, 10, 40, text="Oi {x}", opacity=50)
    plan = RenderPlan(
        FrameRate.FPS_30, 640, 360, 60, (VideoSegment(60, media()),), (),
        overlays=(OverlayCue(10, 40, logo(10, 40)), OverlayCue(10, 40, text)),
    )  # fmt: skip
    inputs, graph, _ = build_graph(plan)
    assert inputs[1][:6] == ["-protocol_whitelist", "file", "-f", "image2", "-pattern_type", "none"]
    assert "[1:v]format=rgba,scale=-1:54[i0]" in graph
    assert "[base][i0]overlay=x=W-w-14:y=14:enable=between(n\\,10\\,39)[pics]" in graph
    assert graph.endswith("[pics]ass=filename=legendas.ass:fontsdir=fontes[video]")
    ass = ass_document(plan)
    assert "Style: Sobre0,Anton,54,&H80FFFFFF,&H80FFFFFF,&H80000000,&H80000000," in ass
    assert ",9,14,14,14,1" in ass  # em cima à direita: 9 no teclado numérico
    assert "Dialogue: 0,0:00:00.33,0:00:01.33,Sobre0,,0,0,0,,{\\pos(626,14)}Oi \\{x\\}" in ass


def video(source, start, end, **kwargs):
    return Overlay(
        new_overlay_id(), OverlayKind.VIDEO, start, end, media_id=source.media_id, **kwargs
    )


def test_a_video_ends_with_its_file_unless_it_repeats():
    project = project_with()
    source = project.media[0]  # 20 s
    once = video(source, 30, 590, source_in=Fraction(15))
    again = video(source, 30, 590, source_in=Fraction(15), loop=True)
    project.set_overlays((once, again))
    plan = build_render_plan(project)
    assert [(c.start, c.end, c.media) for c in plan.overlays] == [
        (30, 180, source), (30, 590, source)
    ]  # fmt: skip
    assert [c.overlay for c in build_still_plan(project, 200).overlays] == [again]
    # quanto do arquivo já passou antes do quadro ou da parte
    assert build_still_plan(project, 200).overlays[0].skipped == 170
    part = plan.overlays[0].shifted(100, 50)
    assert (part.start, part.end, part.skipped) == (0, 50, 70)
    assert part.shifted(20, 10).skipped == 90


def test_images_and_videos_keep_the_order_of_the_list():
    project = project_with()
    source = project.media[0]
    top = logo(0, 60)
    project.set_overlays((logo(0, 60, "a.png"), video(source, 0, 60), top))
    plan = build_render_plan(project)
    inputs, graph, _ = build_graph(plan)
    files = [args[-1] for args in inputs]
    assert files[1].endswith("a.png") and files[2] == str(source.path)
    assert files[3].endswith("logo.png")
    assert graph.index("[i0]overlay") < graph.index("[i1]overlay") < graph.index("[i2]overlay")
    assert len(split_video(plan, 2)) == 1  # um trecho sozinho nunca é dividido
