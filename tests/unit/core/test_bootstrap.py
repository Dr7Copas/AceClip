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


def test_model_lookup_order_and_only_the_managed_copy_is_removable(tmp_path, monkeypatch):
    from app.core import bootstrap
    from app.domain.models import WHISPER_TURBO
    from app.infrastructure.filesystem import paths_under

    monkeypatch.setattr(bootstrap, "_SOURCE_ROOT", tmp_path / "fonte")
    paths = paths_under(tmp_path / "home")
    leftover = paths.data_dir / "models" / "whisper" / ".modelo.abc.part"
    leftover.parent.mkdir(parents=True)
    leftover.write_bytes(b"meio")
    manager = bootstrap.model_manager({}, paths)
    assert not leftover.exists()  # download interrompido: limpo na abertura
    assert not manager.state(WHISPER_TURBO).installed
    assert manager.location(WHISPER_TURBO) == (
        paths.data_dir / "models" / "whisper" / WHISPER_TURBO.file_name
    )
    dev = tmp_path / "fonte" / "models" / "whisper" / WHISPER_TURBO.file_name
    dev.parent.mkdir(parents=True)
    dev.write_bytes(b"m")
    state = manager.state(WHISPER_TURBO)
    assert state.path == dev and not state.managed

    override = bootstrap.model_manager({"ACECLIP_WHISPER_MODEL": str(dev)}, paths)
    assert override.state(WHISPER_TURBO).origin.startswith("Definido pela variável")
    missing = bootstrap.model_manager({"ACECLIP_WHISPER_MODEL": str(tmp_path / "x.bin")}, paths)
    assert missing.state(WHISPER_TURBO).path == dev  # variável inválida: segue a ordem


def test_ffmpeg_without_the_whisper_filter_disables_highlights(
    tmp_path, isolated_logging, monkeypatch
):
    from app.core import bootstrap

    monkeypatch.setattr(bootstrap, "has_filter", lambda ffmpeg, name: False)
    context = bootstrap_runtime({APP_HOME_ENV: str(tmp_path / "home")})
    context.tasks.shutdown()
    if context.media_import.available:  # sem FFmpeg a mensagem é outra
        assert not context.highlights.available and not context.highlights.needs_model
        assert "filtro de transcrição (whisper)" in context.highlights.unavailable_reason
