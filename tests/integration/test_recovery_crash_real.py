"""Queda de verdade (Etapa 7.4): um processo do AceClip edita um projeto salvo, faz a cópia
de recuperação e morre sem fechar; a próxima abertura recupera as alterações, como não
salvas, sem ter tocado na pasta do projeto."""

import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from app.application.use_cases import ProjectUseCases, Workspace
from app.application.use_cases.recovery import AutoRecovery
from app.infrastructure.filesystem import APP_HOME_ENV
from app.infrastructure.project_files import JsonProjectRepository
from app.infrastructure.project_files.recovery import RECOVERY_FOLDER, FileRecoveryStore

pytestmark = pytest.mark.integration
ROOT = Path(__file__).parents[2]

CHILD = textwrap.dedent(
    """
    import os, sys
    sys.path.insert(0, sys.argv[1])
    from pathlib import Path
    from app.core.bootstrap import bootstrap_runtime
    from app.application.use_cases import Workspace
    from app.application.use_cases.recovery import AutoRecovery

    class Prompts:
        def show_error(self, title, message):
            raise SystemExit(message)

    context = bootstrap_runtime(os.environ)
    workspace = Workspace(context.projects, Prompts())
    auto = AutoRecovery(workspace, context.recovery, Prompts())
    assert workspace.open_project(Path(sys.argv[2]))
    workspace.add_marker(42, "feito antes da queda")
    assert auto.write(auto.snapshot())
    os._exit(1)  # sem fechar: nada de apagar a cópia
    """
)


def test_a_real_crash_is_recovered(tmp_path, prompts):
    home, projects = tmp_path / "home", tmp_path / "projetos"
    projects.mkdir()
    original = projects / "live.aceclip"
    first = Workspace(ProjectUseCases(JsonProjectRepository()), prompts)
    from app.domain.project import FrameRate, Resolution

    first.new_project("Live", FrameRate.FPS_30, Resolution.FULL_HD)
    prompts.save_paths.append(original)
    assert first.save()
    saved = original.read_bytes()

    env = {**os.environ, APP_HOME_ENV: str(home)}
    result = subprocess.run(
        [sys.executable, "-c", CHILD, str(ROOT), str(original)],
        env=env, capture_output=True, timeout=120,
    )  # fmt: skip
    assert result.returncode == 1, result.stderr.decode(errors="replace")[-2000:]
    assert original.read_bytes() == saved and sorted(os.listdir(projects)) == ["live.aceclip"]

    store = FileRecoveryStore(home / "data" / RECOVERY_FOLDER)
    (entry,) = store.leftovers()  # o processo que gravou morreu
    assert entry.name == "Live" and entry.original == original
    after = Workspace(ProjectUseCases(JsonProjectRepository()), prompts)
    assert AutoRecovery(after, store, prompts).recover(entry)
    document = after.document
    assert document.path == original and document.has_unsaved_changes
    assert [m.label for m in document.project.markers] == ["feito antes da queda"]
    assert original.read_bytes() == saved  # só muda quando o usuário salvar
