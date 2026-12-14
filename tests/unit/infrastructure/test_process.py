import sys
import time

import pytest

from app.infrastructure.ffmpeg import CommandError, run_command, run_streaming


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


def test_streaming_delivers_lines_and_keeps_only_the_end_of_stderr():
    code = (
        "import sys\n"
        "for i in range(3): print(f'frame={i}', flush=True)\n"
        "for i in range(20000): sys.stderr.write(f'erro {i}\\n')\n"
        "sys.exit(2)"
    )
    lines = []

    result = run_streaming([sys.executable, "-c", code], lines.append)

    assert lines == ["frame=0", "frame=1", "frame=2"]
    assert result.returncode == 2
    assert result.stderr.splitlines()[-1] == "erro 19999"
    assert len(result.stderr.splitlines()) == 200


def test_streaming_cancel_and_stall_kill_the_process():
    code = "import time; print('a', flush=True); time.sleep(30)"

    def check():
        if seen:
            raise Stop

    seen = []
    started = time.monotonic()
    with pytest.raises(Stop):
        run_streaming([sys.executable, "-c", code], seen.append, check)
    with pytest.raises(CommandError, match="Sem progresso"):
        run_streaming([sys.executable, "-c", code], lambda line: None, stall_timeout=1.0)
    assert time.monotonic() - started < 15
