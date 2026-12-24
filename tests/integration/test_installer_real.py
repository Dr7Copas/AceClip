"""O ``AceClip_Setup.exe`` de verdade (Etapa 8.3): instala, associa o ``.aceclip``, atualiza,
recusa mexer com o app aberto e desinstala sem tocar nos dados do usuário.

Só roda com ``ACECLIP_TEST_INSTALLER=1`` (instala ~585 MB e escreve no registro do usuário)
e nunca num PC em que o AceClip já está instalado: a desinstalação do teste o removeria.
"""

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from app.core.application import shutdown_services
from app.core.bootstrap import bootstrap_runtime
from app.domain.frame_rate import FrameRate
from app.domain.project import Resolution
from app.infrastructure.filesystem import APP_HOME_ENV

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(sys.platform != "win32", reason="Windows"),
    pytest.mark.skipif(
        os.environ.get("ACECLIP_TEST_INSTALLER") != "1", reason="defina ACECLIP_TEST_INSTALLER=1"
    ),
]
ROOT = Path(__file__).resolve().parents[2]
SETUP = ROOT / "dist" / "installer" / "AceClip_Setup.exe"
BUILT = ROOT / "dist" / "AceClip"
APP_ID = "{6CDE03B5-56C5-4B0F-A6C7-6D2AE4A80B62}"
UNINSTALL_KEY = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_ID}_is1"
DEFAULT_FOLDERS = [
    Path(os.environ.get("LOCALAPPDATA", "C:/")) / "Programs" / "AceClip",
    Path(os.environ.get("PROGRAMFILES", "C:/")) / "AceClip",
]
SILENT = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]


def registry(path: str, name: str = "") -> str | None:
    import winreg

    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(root, path) as key:
                return winreg.QueryValueEx(key, name)[0]
        except FileNotFoundError:
            continue
    return None


def files(folder: Path) -> dict[str, int]:
    return {str(p.relative_to(folder)): p.stat().st_size for p in folder.rglob("*") if p.is_file()}


def wait_for(condition, seconds: float = 60) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.2)
    return False


def test_install_open_upgrade_and_uninstall(tmp_path, isolated_logging):
    assert SETUP.is_file(), "gere com scripts\\build_installer.py"
    shortcut = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/AceClip.lnk"
    registered = registry(UNINSTALL_KEY, "UninstallString") or registry(
        r"Software\Classes\.aceclip"
    )
    # um aplicativo empacotado (MSIX) que rode o teste lê uma cópia do registro, sem a instalação
    # verdadeira: os arquivos também contam
    if registered or shortcut.exists() or any(path.exists() for path in DEFAULT_FOLDERS):
        pytest.skip("o AceClip já está instalado neste PC")
    target = tmp_path / "Meus Programas" / "AceClip"
    install = [str(SETUP), *SILENT, "/CURRENTUSER", f"/DIR={target}"]
    uninstaller = target / "unins000.exe"
    process = None
    try:
        # 1. instalar: os mesmos arquivos do build, atalho e associação
        assert subprocess.run(install, timeout=600).returncode == 0
        built, installed = files(BUILT), files(target)
        assert {k: v for k, v in installed.items() if not k.startswith("unins")} == built
        assert shortcut.is_file()
        progid = registry(r"Software\Classes\.aceclip")
        command = registry(rf"Software\Classes\{progid}\shell\open\command")
        assert command == f'"{target / "AceClip.exe"}" "%1"'

        # 2. o comando do dois cliques abre o projeto (nome com espaço e acento)
        project = tmp_path / "edição de férias.aceclip"
        context = bootstrap_runtime({APP_HOME_ENV: str(tmp_path / "fonte")})
        created = context.projects.create("Férias", FrameRate.FPS_30, Resolution.HD_720)
        context.projects.save_as(created, project)
        shutdown_services(context)
        home = tmp_path / "home"
        log = home / "logs" / "aceclip.log"
        env = {**os.environ, APP_HOME_ENV: str(home), "QT_QPA_PLATFORM": "offscreen"}
        env.pop("ACECLIP_FFMPEG_DIR", None)
        process = subprocess.Popen(command.replace("%1", str(project)), env=env)
        opened = f"Projeto aberto: {project}"
        assert wait_for(lambda: log.is_file() and opened in log.read_text(encoding="utf-8"))
        ffmpeg = target / "ffmpeg" / "ffmpeg.exe"
        assert f"FFmpeg: {ffmpeg} (origem: bundled)" in log.read_text(encoding="utf-8")

        # 3. com o app aberto, instalar por cima e desinstalar são recusados
        assert subprocess.run(install, timeout=120).returncode != 0
        assert subprocess.run([str(uninstaller), *SILENT], timeout=120).returncode != 0
        assert process.poll() is None and files(target) == installed
        process.kill()
        process.wait(10)

        # 4. atualizar: sobras do programa anterior saem
        stale = target / "_internal" / "versao_antiga.dll"
        stale.write_bytes(b"x")
        assert subprocess.run(install, timeout=600).returncode == 0
        assert not stale.exists()

        # 5. desinstalar: programa, atalho e registro saem; dados e projeto ficam
        assert subprocess.run([str(uninstaller), *SILENT], timeout=120).returncode == 0
        assert wait_for(lambda: not target.exists())  # o desinstalador se apaga por último
        assert not shortcut.exists()
        assert registry(UNINSTALL_KEY, "UninstallString") is None
        assert registry(r"Software\Classes\.aceclip") is None
        assert registry(rf"Software\Classes\{progid}\shell\open\command") is None
        assert project.is_file() and log.is_file()
    finally:
        if process is not None and process.poll() is None:
            process.kill()
            process.wait(10)
        if uninstaller.is_file():
            subprocess.run([str(uninstaller), *SILENT], timeout=120)
