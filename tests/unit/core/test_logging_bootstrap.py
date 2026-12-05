import logging
from pathlib import Path

from app.core.logging_bootstrap import LOG_LEVEL_ENV, default_log_dir, setup_logging


def test_default_log_dir_uses_localappdata():
    assert default_log_dir({"LOCALAPPDATA": r"C:\Dados"}) == Path(r"C:\Dados") / "AceClip" / "logs"


def test_setup_logging_uses_env_level(tmp_path, isolated_logging):
    log_file = setup_logging({LOG_LEVEL_ENV: "debug"}, log_dir=tmp_path)

    assert log_file is not None and log_file.parent == tmp_path
    assert isolated_logging.level == logging.DEBUG


def test_invalid_env_level_warns_and_uses_info(tmp_path, isolated_logging, caplog):
    # Sem caplog.at_level: ele restauraria o nível do logger raiz ao sair do bloco.
    setup_logging({LOG_LEVEL_ENV: "barulhento"}, log_dir=tmp_path)

    assert isolated_logging.level == logging.INFO
    assert any("barulhento" in r.getMessage() for r in caplog.records)


def test_unusable_dir_falls_back_to_console(tmp_path, isolated_logging, caplog):
    blocker = tmp_path / "arquivo"
    blocker.write_text("x", encoding="utf-8")

    with caplog.at_level(logging.ERROR):
        result = setup_logging({}, log_dir=blocker / "logs")

    assert result is None
    assert any("indisponíveis" in r.getMessage() for r in caplog.records)
