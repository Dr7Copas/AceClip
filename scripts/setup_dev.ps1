$ErrorActionPreference = "Stop"
py -3.11 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -e ".[dev]"
Write-Host "Ambiente pronto. Execute scripts\run_dev.ps1"
