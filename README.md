# AceClip

Editor de vídeo desktop para Windows 10/11 x64. Esta é a fundação inicial do projeto, não um editor completo.

## Identidade oficial
- Aplicativo/interface: **AceClip**
- Executável: `AceClip.exe`
- Instalador: `AceClip_Setup.exe`
- Projeto: `.aceclip`
- Pasta raiz e repositório: `AceClip`

## Desenvolvimento
Requisitos: Python 3.11+, Git e Windows 10/11 x64.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe main.py
```

Leia `CLAUDE.md` e `docs/` antes de implementar. Os recursos do roadmap ainda não estão implementados só por estarem documentados.
