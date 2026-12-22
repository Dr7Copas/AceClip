"""Achar no projeto a mídia de um arquivo (a biblioteca não importa duas vezes)."""

from pathlib import Path

from tests.unit.application.test_preview import media, project

from app.application.use_cases.library import media_at


def test_media_is_found_by_path_with_another_spelling():
    sound = media("som.mp3", video=False)
    assert media_at(project(sound), Path(str(sound.path).upper())) is sound
    assert media_at(project(sound), sound.path.with_name("outro.mp3")) is None
