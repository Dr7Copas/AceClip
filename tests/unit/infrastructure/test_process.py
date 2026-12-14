import sys
import time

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


class Stop(Exception):
    pass


def test_cancel_kills_the_process_quickly(tmp_path):
    marker = tmp_path / "terminou"
    code = f"import time, pathlib; time.sleep(20); pathlib.Path(r'{marker}').write_text('x')"
    calls = []

    def check():
        calls.append(1)
        if len(calls) > 3:
            raise Stop

    started = time.monotonic()
    with pytest.raises(Stop):
        run_command([sys.executable, "-c", code], 60, check)

    assert time.monotonic() - started < 10
    assert not marker.exists()


def test_large_output_does_not_block():
    code = "import sys; sys.stdout.write('a'*2_000_000); sys.stderr.write('b'*2_000_000)"

    result = run_command([sys.executable, "-c", code], 30)

    assert (len(result.stdout), len(result.stderr)) == (2_000_000, 2_000_000)
