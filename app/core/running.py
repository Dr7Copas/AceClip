"""Avisa o Windows de que o AceClip está aberto (Etapa 8.3).

O instalador e o desinstalador procuram este mutex (``AppMutex`` em
``installer/aceclip.iss``) e pedem para fechar o app antes de mexer nos arquivos.
"""

import ctypes
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from ctypes import wintypes

RUNNING_MUTEX = "AceClipEmExecucao"


@contextmanager
def running_mark(name: str = RUNNING_MUTEX) -> Iterator[None]:
    """Mantém o mutex enquanto o app roda. Não impede uma segunda janela do AceClip."""
    if sys.platform != "win32":
        yield
        return
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = kernel32.CreateMutexW(None, False, name)
    try:
        yield
    finally:
        if handle:
            kernel32.CloseHandle(handle)
