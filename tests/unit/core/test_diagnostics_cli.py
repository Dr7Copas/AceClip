from app.application.services.environment_report import (
    CheckStatus,
    EnvironmentCheck,
    EnvironmentReport,
)
from app.core.diagnostics_cli import main


def _run(status):
    report = EnvironmentReport((EnvironmentCheck("Teste", status, "detalhe"),))
    lines = []
    code = main(collect=lambda: report, write=lines.append)
    return code, lines


def test_exit_code_zero_without_errors():
    code, lines = _run(CheckStatus.WARNING)
    assert code == 0
    assert "AVISO" in lines[-1]


def test_exit_code_one_with_errors():
    code, _ = _run(CheckStatus.ERROR)
    assert code == 1
