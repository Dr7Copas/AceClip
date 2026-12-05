$ErrorActionPreference = "Stop"
& .\.venv\Scripts\pyinstaller.exe --noconfirm --clean --windowed --name AceClip main.py
Write-Host "Build preliminar em dist. Validar antes de distribuir."
