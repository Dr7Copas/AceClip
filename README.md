# AceClip

Editor de vídeo desktop para Windows 10/11 x64. Versão atual: 1.0.0 (`docs/NOTAS_1.0.0.md`). É possível criar, salvar e reabrir projetos `.aceclip`, importar vídeo e áudio, montar uma timeline (mover, aparar, dividir e apagar clipes; volume, fades, velocidade, cor, transições, keyframes, trilhas silenciadas ou travadas e marcadores; formas de onda e quadros nos clipes) com preview, exportar em MP4 (pela placa NVIDIA, se houver, ou pelo processador) e ajustar os padrões de novos projetos. Há desfazer e refazer, biblioteca de efeitos sonoros, imagens e fontes, textos e imagens por cima do vídeo, e recuperação do projeto depois de uma queda. Para gameplays: projetos verticais (1080×1920) com zoom e foco por clipe, sugestões de destaques pela fala transcrita no próprio computador (modelo Whisper baixado com autorização), legendas geradas da fala, editáveis e gravadas na exportação, e o fluxo **Gameplay Clips** na tela inicial, de uma gravação longa a um clipe vertical legendado. Para edits musicais: análise de andamento e batidas, batidas na timeline, montagem automática nas batidas com estilos e variações, e o fluxo **Music Edits** na tela inicial, de uma música e dos seus clipes a um edit 9:16 ou 16:9.

## Identidade oficial
- Aplicativo/interface: **AceClip**
- Executável: `AceClip.exe`
- Instalador: `AceClip_Setup.exe`
- Projeto: `.aceclip`
- Pasta raiz e repositório: `AceClip`

## Desenvolvimento
Requisitos: Windows 10/11 x64, Git, Python 3.11+ (3.12 recomendado) e FFmpeg no PATH (8 ou mais novo, com o filtro `whisper`, para destaques e legendas).

```powershell
winget install --id Python.Python.3.12 -e
winget install --id Gyan.FFmpeg -e
.\scripts\setup_dev.ps1
.\.venv\Scripts\python.exe -m pytest
.\scripts\run_dev.ps1
```

### Variáveis de ambiente
- `ACECLIP_LOG_LEVEL`: `DEBUG`, `INFO` (padrão), `WARNING`, `ERROR` ou `CRITICAL`.
- `ACECLIP_HOME`: caminho absoluto para guardar configuração, dados, cache e logs numa única pasta.
- `ACECLIP_FFMPEG_DIR`: pasta com `ffmpeg.exe` e `ffprobe.exe`, usada no lugar do PATH.

### Diagnóstico do ambiente

```powershell
.\scripts\check_environment.ps1
.\.venv\Scripts\python.exe -m app.core.diagnostics_cli
```

### Testes e qualidade

```powershell
.\.venv\Scripts\python.exe -m pytest            # todos os testes
.\.venv\Scripts\python.exe -m pytest -m "not ui" # sem testes de interface
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\ruff.exe format --check .
```

- `tests/unit`: domínio e aplicação, sem Qt nem ferramentas externas.
- `tests/ui`: widgets Qt (marcador `ui`), executados em modo `offscreen` via `tests/conftest.py`.
- `tests/integration`: dependem de ferramentas externas, como FFmpeg (marcador `integration`).
- Mídias de teste devem ser geradas durante o teste, não versionadas (`.gitignore` bloqueia vídeo/áudio).
- Gravações reais para conferência manual vão em `amostras/`, que o Git ignora. Nenhum teste automatizado depende delas.

O build FFmpeg do Gyan é GPL; o executável leva essa mesma build como programa separado (ver `docs/DECISIONS.md`). Para gerar `dist\AceClip\AceClip.exe` com o FFmpeg ao lado: `.\scripts\build.ps1`; o instalador: `docs/INSTALLATION.md`.

Leia `CLAUDE.md` e `docs/` antes de implementar. As fases (0 a 8) do `docs/ROADMAP.md` estão concluídas; cada uma lista o que não inclui e o que não foi conferido à mão.
