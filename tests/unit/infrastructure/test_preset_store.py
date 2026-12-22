"""Arquivos ``.acepreset`` (9.15): ida e volta, sem caminhos ao sair, e nada de fora confiável."""

import json
from pathlib import Path

import pytest

from app.domain.captions import CaptionStyle
from app.domain.motion import MotionSettings
from app.domain.presets import (
    BUILTIN_PRESETS,
    ColorLook,
    Preset,
    PresetError,
    TransitionLook,
    new_preset_id,
)
from app.domain.timeline import AnimatedValue, ClipEffect, Direction, EffectKind, TransitionKind
from app.infrastructure.presets import JsonPresetStore


@pytest.fixture
def store(tmp_path):
    return JsonPresetStore(tmp_path / "dados" / "presets")


def full(folder):
    return Preset(
        new_preset_id(), "Ação “já”", "Descrição",
        (ClipEffect(EffectKind.LUT, AnimatedValue(80), file=folder / "cor.cube"),
         ClipEffect(EffectKind.SHAKE, AnimatedValue(30), 150)),
        ColorLook(1, -2, 3), MotionSettings(20, 3, 600),
        TransitionLook(TransitionKind.WIPE, 400, Direction.UP),
        CaptionStyle("Minha", font_path=folder / "minha.ttf", glow="#00E5FF", shadow=0),
    )  # fmt: skip


def test_round_trip_and_delete(store, tmp_path):
    preset = full(tmp_path)
    assert store.load() == []
    store.save(preset)
    assert store.load() == [preset]
    store.delete(preset.preset_id)
    assert store.load() == []


@pytest.mark.parametrize("preset", BUILTIN_PRESETS, ids=lambda p: p.preset_id)
def test_builtins_survive_exporting(store, tmp_path, preset):
    target = tmp_path / "x.acepreset"
    store.export(preset, target)
    back = store.read(target)
    for name in ("name", "description", "effects", "color", "motion", "transition"):
        assert getattr(back, name) == getattr(preset, name)
    assert back.caption_style == preset.caption_style and not back.builtin


def test_what_goes_out_has_no_folders(store, tmp_path):
    target = tmp_path / "x.acepreset"
    preset = full(tmp_path / "Users" / "fulano")
    store.export(preset, target)
    text = target.read_text(encoding="utf-8")
    assert "fulano" not in text and preset.preset_id not in text
    back = store.read(target)
    assert back.lut == Path("cor.cube") and back.font_file == Path("minha.ttf")
    assert back.preset_id != preset.preset_id


def edited(store, tmp_path, **values):
    target = tmp_path / "x.acepreset"
    store.export(full(tmp_path), target)
    document = json.loads(target.read_text(encoding="utf-8"))
    document.update(values)
    target.write_text(json.dumps(document), encoding="utf-8")
    return target


def test_network_paths_from_outside_are_ignored(store, tmp_path):
    for text in (r"\\servidor\pasta\cor.cube", "//servidor/pasta/cor.cube", "../../cor.cube"):
        effect = {"kind": "lut", "amount": 50, "speed": 100, "file": text}
        assert store.read(edited(store, tmp_path, effects=[effect])).lut == Path("cor.cube")
    effect["file"] = "cor.cube:oculto.cube"
    with pytest.raises(PresetError):
        store.read(edited(store, tmp_path, effects=[effect]))


@pytest.mark.parametrize(
    "values",
    [{"format_name": "Outro"}, {"extra": 1}, {"color": {"brightness": 500}}, {"name": ""},
     {"format_version": "1"}, {"effects": "x"}, {"motion": {"zoom_percent": 999, "shake": 0,
                                                             "duration_ms": 500}}],
)  # fmt: skip
def test_invalid_files_are_refused(store, tmp_path, values):
    with pytest.raises(PresetError, match="não é um preset"):
        store.read(edited(store, tmp_path, **values))


def test_newer_big_and_broken_files(store, tmp_path):
    with pytest.raises(PresetError, match="mais nova"):
        store.read(edited(store, tmp_path, format_version=2, novidade=1))
    path = tmp_path / "x.acepreset"
    for data in (b"", b"\xff\xfe", b"[" * 100_000, b"[]", b" " * 300_000):
        path.write_bytes(data)
        with pytest.raises(PresetError):
            store.read(path)
    with pytest.raises(PresetError, match="ler"):
        store.read(tmp_path / "nada.acepreset")


def test_a_broken_file_does_not_hide_the_others_nor_disappear(store, tmp_path):
    preset = full(tmp_path)
    store.save(preset)
    broken = tmp_path / "dados" / "presets" / f"{'0' * 32}.acepreset"
    broken.write_text("{", encoding="utf-8")
    assert store.load() == [preset] and broken.is_file()
    with pytest.raises(PresetError):
        store.delete("../../x")
