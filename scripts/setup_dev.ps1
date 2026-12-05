$ErrorActionPreference = "Stop"
# Usa a versao mais recente suportada encontrada pelo launcher `py` (3.12 recomendada; minimo 3.11).
if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
    throw "Launcher 'py' nao encontrado. Instale com: winget install --id Python.Python.3.12 -e (e reabra o terminal)"
}
$selected = $null
foreach ($version in "3.12", "3.11") {
    & py "-$version" -c "import sys" 2>$null
    if ($LASTEXITCODE -eq 0) { $selected = $version; break }
}
if (-not $selected) {
    throw "Python 3.12 ou 3.11 nao encontrado. Instale com: winget install --id Python.Python.3.12 -e"
}
Write-Host "Usando Python $selected"
& py "-$selected" -m venv .venv
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -e ".[dev]"
Write-Host "Ambiente pronto. Execute scripts\run_dev.ps1"
