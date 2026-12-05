$ErrorActionPreference = "Stop"
if (!(Test-Path ".\.venv\Scripts\python.exe")) { throw "Execute scripts\setup_dev.ps1 primeiro." }
& .\.venv\Scripts\python.exe main.py
