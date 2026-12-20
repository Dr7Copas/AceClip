import logging

from app.core.bootstrap import bootstrap_runtime
from app.infrastructure.filesystem import APP_HOME_ENV, paths_under


def test_bootstrap_uses_aceclip_home_and_writes_log(tmp_path, isolated_logging):
    context = bootstrap_runtime({APP_HOME_ENV: str(tmp_path)})

    assert context.paths == paths_under(tmp_path)
    assert context.log_file == tmp_path / "logs" / "aceclip.log"
    assert context.log_file.is_file()


def test_bootstrap_logs_invalid_home_after_logging_is_ready(isolated_logging, caplog, tmp_path):
    environ = {APP_HOME_ENV: "relativo", "LOCALAPPDATA": str(tmp_path), "APPDATA": str(tmp_path)}

    context = bootstrap_runtime(environ)

    assert context.paths.logs_dir == tmp_path / "AceClip" / "logs"
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert any("relativo" in r.getMessage() for r in warnings)


def test_bootstrap_provides_project_use_cases(tmp_path, isolated_logging):
    from app.application.use_cases import ProjectUseCases

    context = bootstrap_runtime({APP_HOME_ENV: str(tmp_path)})

    assert isinstance(context.projects, ProjectUseCases)
    document = context.projects.create("Via contexto")
    result = context.projects.save_as(document, tmp_path / "ctx")
    assert context.projects.open(result.path).display_name == "Via contexto"


def test_bootstrap_provides_task_manager(tmp_path, isolated_logging):
    context = bootstrap_runtime({APP_HOME_ENV: str(tmp_path)})
    try:
        assert context.tasks.submit("contexto", lambda ctx: 42).result(5) == 42
    finally:
        assert context.tasks.shutdown(wait=True, timeout=5)


def test_bootstrap_writes_no_preferences_until_changed(tmp_path, isolated_logging):
    context = bootstrap_runtime({APP_HOME_ENV: str(tmp_path)})
    try:
        config = tmp_path / "config"
        assert not config.exists() or list(config.iterdir()) == []
        assert context.recent_projects.list() == []
    finally:
        context.tasks.shutdown()


def test_bootstrap_wires_settings_and_recent_projects(tmp_path, isolated_logging):
    from app.domain.project import FrameRate

    context = bootstrap_runtime({APP_HOME_ENV: str(tmp_path)})
    try:
        context.settings.update(new_project_frame_rate=FrameRate.FPS_60)
        document = context.projects.create("Recente")
        (tmp_path / "Área").mkdir()
        result = context.projects.save_as(document, tmp_path / "Área" / "recente")

        assert document.project.frame_rate == FrameRate.FPS_60
        entries = context.recent_projects.list()
        assert [(e.path, e.name, e.exists) for e in entries] == [(result.path, "Recente", True)]
    finally:
        context.tasks.shutdown()

    reloaded = bootstrap_runtime({APP_HOME_ENV: str(tmp_path)})
    try:
        assert reloaded.settings.current.new_project_frame_rate == FrameRate.FPS_60
        assert len(reloaded.recent_projects.list()) == 1
    finally:
        reloaded.tasks.shutdown()


def test_bootstrap_provides_media_import(tmp_path, isolated_logging):
    context = bootstrap_runtime({APP_HOME_ENV: str(tmp_path)})
    context.tasks.shutdown()
    assert context.media_import is not None


def test_bootstrap_without_ffmpeg_still_starts(tmp_path, isolated_logging):
    environ = {APP_HOME_ENV: str(tmp_path), "ACECLIP_FFMPEG_DIR": str(tmp_path / "vazio")}

    context = bootstrap_runtime(environ)
    context.tasks.shutdown()

    assert not context.media_import.available
    assert "Importação desabilitada" in context.media_import.unavailable_reason


def test_highlights_need_the_transcription_model(tmp_path, isolated_logging, monkeypatch):
    from app.core import bootstrap

    monkeypatch.setattr(bootstrap, "_SOURCE_ROOT", tmp_path / "fonte")
    context = bootstrap_runtime({APP_HOME_ENV: str(tmp_path / "home")})
    context.tasks.shutdown()
    assert not context.highlights.available
    assert "modelo de transcrição não está instalado" in context.highlights.unavailable_reason


def test_whisper_model_lookup_order(tmp_path, monkeypatch):
    from app.core import bootstrap

    monkeypatch.setattr(bootstrap, "_SOURCE_ROOT", tmp_path / "fonte")
    data = tmp_path / "dados"
    assert bootstrap.whisper_model({}, data) is None
    dev = tmp_path / "fonte" / "models" / "whisper" / bootstrap.WHISPER_MODEL
    dev.parent.mkdir(parents=True)
    dev.write_bytes(b"m")
    assert bootstrap.whisper_model({}, data) == dev
    installed = data / "models" / "whisper" / bootstrap.WHISPER_MODEL
    installed.parent.mkdir(parents=True)
    installed.write_bytes(b"m")
    assert bootstrap.whisper_model({}, data) == installed
    assert bootstrap.whisper_model({"ACECLIP_WHISPER_MODEL": str(dev)}, data) == dev
    assert bootstrap.whisper_model({"ACECLIP_WHISPER_MODEL": str(tmp_path / "x.bin")}, data) is None
