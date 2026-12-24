import logging

from app import __version__
from app.core.logging_bootstrap import LOG_LEVEL_ENV, setup_logging


def test_setup_logging_uses_env_level(tmp_path, isolated_logging):
    log_file = setup_logging(tmp_path, {LOG_LEVEL_ENV: "debug"})

    assert log_file is not None and log_file.parent == tmp_path
    assert isolated_logging.level == logging.DEBUG


def test_invalid_env_level_warns_and_uses_info(tmp_path, isolated_logging, caplog):
    # Sem caplog.at_level: ele restauraria o nível do logger raiz ao sair do bloco.
    setup_logging(tmp_path, {LOG_LEVEL_ENV: "barulhento"})

    assert isolated_logging.level == logging.INFO
    assert any("barulhento" in r.getMessage() for r in caplog.records)


def test_unusable_dir_falls_back_to_console(tmp_path, isolated_logging, caplog):
    blocker = tmp_path / "arquivo"
    blocker.write_text("x", encoding="utf-8")

    with caplog.at_level(logging.ERROR):
        result = setup_logging(blocker / "logs", {})

    assert result is None
    assert any("indisponíveis" in r.getMessage() for r in caplog.records)


def test_the_log_starts_with_the_version_of_the_program(tmp_path, isolated_logging, caplog):
    setup_logging(tmp_path, {})

    assert any(f"AceClip {__version__} iniciando" in r.getMessage() for r in caplog.records)
