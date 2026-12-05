"""Configuração global dos testes do AceClip."""

import os

# Precisa ser definido antes de qualquer import do Qt: permite rodar testes de UI
# sem abrir janelas (CI, terminal sem desktop). Pode ser sobrescrito pelo ambiente.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
