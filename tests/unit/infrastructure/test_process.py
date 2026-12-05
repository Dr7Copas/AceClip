import sys

import pytest

from app.infrastructure.ffmpeg import CommandError, run_command


def test_captures_output_and_exit_code():
    result = run_command([sys.executable, "-c", "print('olá'); raise SystemExit(3)"], 10)

    assert result.returncode == 3
    assert "olá" in result.stdout


def test_missing_executable_raises_command_error(tmp_path):
    with pytest.raises(CommandError, match="Não foi possível executar"):
        run_command([str(tmp_path / "inexistente.exe")], 5)


def test_timeout_raises_command_error():
    with pytest.raises(CommandError, match="Tempo limite"):
        run_command([sys.executable, "-c", "import time; time.sleep(5)"], 0.5)
