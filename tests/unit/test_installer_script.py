"""O instalador e o app combinam (Etapa 8.3): nomes fixos, AppId e o aviso de app aberto."""

import ctypes
import re
import sys
import uuid
from pathlib import Path

import pytest

from app.core.application import PROJECT_SUFFIX
from app.core.running import RUNNING_MUTEX, running_mark

ROOT = Path(__file__).resolve().parents[2]
RAW = (ROOT / "installer" / "aceclip.iss").read_bytes()
SCRIPT = RAW.decode("ascii")  # sem BOM, só ASCII: o Inno Setup lê igual em qualquer PC


def setting(name: str) -> str:
    match = re.search(rf"^{name}=(.*?)\r?$", SCRIPT, re.MULTILINE)
    assert match, name
    return match.group(1)


def test_app_id_is_the_released_guid_and_never_changes():
    app_id = setting("AppId")
    assert app_id == "{{6CDE03B5-56C5-4B0F-A6C7-6D2AE4A80B62}"
    uuid.UUID(app_id.strip("{}"))


def test_fixed_names_and_version_from_the_app():
    assert setting("OutputBaseFilename") == "AceClip_Setup"
    assert setting("AppVersion") == "{#MyAppVersion}"
    assert '#define MyAppExeName "AceClip.exe"' in SCRIPT
    assert f'"Software\\Classes\\{PROJECT_SUFFIX}"' in SCRIPT
    assert "[UninstallDelete]" not in SCRIPT  # os dados do usuário ficam


@pytest.mark.skipif(sys.platform != "win32", reason="mutex do Windows")
def test_the_installer_sees_the_running_app():
    assert setting("AppMutex") == RUNNING_MUTEX
    name = f"AceClipTeste-{uuid.uuid4()}"
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.OpenMutexW.restype = ctypes.c_void_p

    def exists() -> bool:
        handle = kernel32.OpenMutexW(0x00100000, False, name)
        if handle:
            kernel32.CloseHandle(ctypes.c_void_p(handle))
        return bool(handle)

    assert not exists()
    with running_mark(name):
        assert exists()
    assert not exists()
