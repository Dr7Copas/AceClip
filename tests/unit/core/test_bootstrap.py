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
