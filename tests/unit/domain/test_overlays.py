"""Sobreposições no domínio: validação, lista do projeto, desfazer e as mudanças."""

from pathlib import Path

import pytest

from app.domain.errors import DomainValidationError
from app.domain.overlays import (
    Overlay,
    OverlayKind,
    OverlayPosition,
    default_window,
    new_overlay_id,
    with_added,
    with_replaced,
    without,
)
from app.domain.project import AceClipProject


def image(start=0, end=30, name="logo.png"):
    return Overlay(new_overlay_id(), OverlayKind.IMAGE, start, end, image=Path(name))


def test_validation():
    text = Overlay(new_overlay_id(), OverlayKind.TEXT, 0, 10, text="  Oi  ", color="#abcdef")
    assert (text.text, text.color, text.name) == ("Oi", "#ABCDEF", "Oi")
    for bad in (
        dict(kind=OverlayKind.IMAGE, image=Path("a.gif")),
        dict(kind=OverlayKind.IMAGE, image=None),
        dict(kind=OverlayKind.TEXT, text="   "),
        dict(kind=OverlayKind.TEXT, text="x" * 201),
        dict(kind=OverlayKind.TEXT, text="a", color="vermelho"),
        dict(kind=OverlayKind.TEXT, text="a", end=0),
        dict(kind=OverlayKind.TEXT, text="a", size=0),
        dict(kind=OverlayKind.TEXT, text="a", opacity=101),
        dict(kind=OverlayKind.TEXT, text="a", position="top"),
    ):
        fields = dict(overlay_id=new_overlay_id(), start=0, end=10) | bad
        with pytest.raises(DomainValidationError):
            Overlay(**fields)
    with pytest.raises(DomainValidationError):
        Overlay("abc", OverlayKind.TEXT, 0, 10, text="a")


def test_positions_map_to_rows_and_columns():
    assert (OverlayPosition.TOP_LEFT.row, OverlayPosition.TOP_LEFT.column) == (0, 0)
    assert (OverlayPosition.CENTER.row, OverlayPosition.CENTER.column) == (1, 1)
    assert (OverlayPosition.BOTTOM_RIGHT.row, OverlayPosition.BOTTOM_RIGHT.column) == (2, 2)


def test_project_keeps_the_list_and_undo_restores_it():
    project = AceClipProject.create("P")
    before = project.state()
    first, second = image(), image(10, 40, "b.png")
    project.set_overlays(with_added(with_added((), first), second))
    assert project.overlays == (first, second)
    moved = Overlay(first.overlay_id, OverlayKind.IMAGE, 3, 9, image=Path("logo.png"))
    project.set_overlays(with_replaced(project.overlays, moved))
    assert project.overlays == (moved, second)
    project.set_overlays(without(project.overlays, second.overlay_id))
    assert project.overlays == (moved,)
    project.restore(before)
    assert project.overlays == ()
    with pytest.raises(DomainValidationError):
        project.set_overlays((first, first))
    with pytest.raises(DomainValidationError):
        without((), first.overlay_id)
    with pytest.raises(DomainValidationError):
        with_replaced((), first)


def test_default_window_goes_from_the_cursor_to_the_end():
    assert default_window(30, 300, 30) == (30, 300)
    assert default_window(300, 300, 30) == (300, 450)  # no fim: 5 s
    assert default_window(-5, 0, 25) == (0, 125)


def test_frame_rate_is_locked_once_there_are_overlays():
    from app.domain.project import FrameRate

    project = AceClipProject.create("P", frame_rate=FrameRate.FPS_30)
    project.set_overlays((image(),))
    with pytest.raises(DomainValidationError, match="sobreposições"):
        project.change_frame_rate(FrameRate.FPS_60)
