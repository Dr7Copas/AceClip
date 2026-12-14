"""O ``.gitignore`` não pode esconder código (regras como ``media/`` já esconderam pacotes)."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def test_no_source_file_is_ignored_by_git():
    if shutil.which("git") is None or not (ROOT / ".git").exists():
        pytest.skip("sem git ou fora de um repositório")
    sources = [
        path.relative_to(ROOT).as_posix()
        for folder in ("app", "tests", "scripts")
        for path in (ROOT / folder).rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    ]
    result = subprocess.run(
        ["git", "check-ignore", "--no-index", "--stdin", "-z"],
        cwd=ROOT,
        # -z: separado por NUL; sem isso o Windows envia "\r" junto de cada caminho.
        input="".join(f"{source}\0" for source in sources),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    # Código de saída 1 = nenhum caminho ignorado.
    assert result.returncode == 1, f"Arquivos ignorados pelo git:\n{result.stdout}{result.stderr}"
