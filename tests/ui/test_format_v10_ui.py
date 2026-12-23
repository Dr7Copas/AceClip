"""As janelas de hoje não apagam nem confundem o que o formato v10 guarda e elas não mostram."""

from dataclasses import replace
from fractions import Fraction

from tests.unit.domain.test_timeline import media

from app.application.commands.timeline import AddMediaToTimeline, execute
from app.domain.captions import CaptionAnimation, CaptionPosition, CaptionStyle
from app.domain.overlays import Overlay, OverlayKind, new_overlay_id
from app.domain.project import AceClipProject
from app.domain.timeline import Timeline, Transition, TransitionKind, split_clip
from app.ui.captions.style_dialog import CaptionStyleDialog
from app.ui.overlays.controller import describe
from app.ui.overlays.video_dialog import VideoOverlayDialog
from app.ui.screens.transition_section import TRANSITION_CHOICES, TransitionSection


def test_style_dialog_keeps_the_fields_it_does_not_show(qtbot):
    current = CaptionStyle(animation=CaptionAnimation.BOUNCE, scale=130, glow="#00E5FF", shadow=20)
    dialog = CaptionStyleDialog(current)
    qtbot.addWidget(dialog)
    assert dialog.style() == current and not dialog.apply_button.isEnabled()
    dialog.position_combo.setCurrentIndex(dialog.position_combo.findData(CaptionPosition.TOP))
    assert dialog.style() == replace(current, position=CaptionPosition.TOP)


def test_video_overlay_is_not_treated_as_text(qtbot):
    overlay = Overlay(new_overlay_id(), OverlayKind.VIDEO, 0, 30, media_id=new_overlay_id())
    assert describe(overlay, Fraction(30)).startswith("Vídeo")
    overlay = replace(overlay, source_in=Fraction(1, 3), loop=True)
    dialog = VideoOverlayDialog(overlay, Fraction(30), media(20), 300)
    qtbot.addWidget(dialog)
    assert dialog.windowTitle() == "Vídeo por cima" and dialog.overlay() == overlay


def test_a_transition_missing_from_the_list_is_left_alone(qtbot, monkeypatch):
    known = tuple(c for c in TRANSITION_CHOICES if c[1] is not TransitionKind.DISTORT)
    monkeypatch.setattr("app.ui.screens.transition_section.TRANSITION_CHOICES", known)
    source = media(20)
    project = AceClipProject.create("P")
    project.add_media(source)
    execute(project, AddMediaToTimeline(source.media_id))
    clip = project.timeline.tracks[0].clips[0]
    project.set_timeline(split_clip(project.timeline, clip.clip_id, 60, project.frame_rate))
    video, *others = project.timeline.tracks
    first, second = video.clips
    first = replace(first, transition_out=Transition(TransitionKind.DISTORT, 6))
    project.set_timeline(Timeline((replace(video, clips=(first, second)), *others)))
    section = TransitionSection()
    qtbot.addWidget(section)
    sent = []
    section.changed.connect(lambda *args: sent.append(args))
    section.show_clip(project, first)
    assert section.kind.currentIndex() == -1 and not section.kind.isEnabled()
    assert not section.length.isEnabled() and not section.apply_all_button.isEnabled()
    section.show_clip(project, second)  # o seguinte não herda nada
    assert section.kind.currentIndex() == 0 and sent == []


def test_every_transition_is_offered_once_with_its_own_name():
    kinds = [kind for _text, kind in TRANSITION_CHOICES if kind is not None]
    assert sorted(kinds) == sorted(TransitionKind) and len(kinds) == 43
    assert len({text for text, _kind in TRANSITION_CHOICES}) == len(TRANSITION_CHOICES)
