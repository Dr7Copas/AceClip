$ErrorActionPreference = "Stop"
& .\.venv\Scripts\pyinstaller.exe --noconfirm --clean --windowed --name AceClip `
    --add-data "resources\subtitles\fonts;resources\subtitles\fonts" main.py
Write-Host "Build preliminar em dist. Validar antes de distribuir."
