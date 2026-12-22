"""Arquivo › Limpar cache…: mostra os dois tamanhos e só apaga o que o usuário escolheu."""

import pytest
from tests.ui.test_main_window import services, wait_recent_loaded

from app.infrastructure.filesystem.cache_store import FileCacheStore
from app.ui.cache_controller import ClearChoice, describe_bytes
from app.ui.main_window import MainWindow

__all__ = ["services"]


@pytest.fixture
def cache_dir(tmp_path):
    folder = tmp_path / "cache"
    for relative, size in (("thumbnails/a.jpg", 2_500_000), ("transcripts/b.json", 700)):
        path = folder / relative
        path.parent.mkdir(parents=True)
        path.write_bytes(b"x" * size)
    return folder


def make_window(qtbot, services, prompts, cache_dir, answers, asked):
    def ask(usage, parent):
        asked.append(usage)
        return answers.pop(0)

    main = MainWindow(
        services.projects, services.recent, services.settings, services.tasks,
        services.media_import, prompts=prompts, cache=FileCacheStore(cache_dir),
        ask_clear_cache=ask,
    )  # fmt: skip
    qtbot.addWidget(main)
    wait_recent_loaded(qtbot, main)
    return main


@pytest.mark.parametrize(
    ("answer", "thumbnail", "transcript", "freed"),
    [
        (None, True, True, None),
        (ClearChoice.QUICK, False, True, "2,5 MB"),
        (ClearChoice.EVERYTHING, False, False, "2,5 MB"),
    ],
)
def test_clear_cache_asks_and_removes_only_the_choice(
    qtbot, services, prompts, cache_dir, answer, thumbnail, transcript, freed
):
    asked = []
    window = make_window(qtbot, services, prompts, cache_dir, [answer], asked)
    assert window.clear_cache_action.isEnabled()
    window.clear_cache_action.trigger()
    qtbot.waitUntil(lambda: bool(asked), timeout=5000)
    wait_recent_loaded(qtbot, window)
    assert (asked[0].quick, asked[0].slow) == (2_500_000, 700)
    assert (cache_dir / "thumbnails" / "a.jpg").exists() is thumbnail
    assert (cache_dir / "transcripts" / "b.json").exists() is transcript
    if freed:
        assert window.statusBar().currentMessage() == f"Cache limpo: {freed} liberados."


def test_without_a_cache_the_action_is_disabled(qtbot, services, prompts):
    main = MainWindow(
        services.projects, services.recent, services.settings, services.tasks,
        services.media_import, prompts=prompts,
    )  # fmt: skip
    qtbot.addWidget(main)
    wait_recent_loaded(qtbot, main)
    assert not main.clear_cache_action.isEnabled()


def test_sizes_read_in_portuguese():
    assert describe_bytes(700) == "1 KB" and describe_bytes(2_500_000) == "2,5 MB"
    assert describe_bytes(1_234_500_000) == "1.234,5 MB"
