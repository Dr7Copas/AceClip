# Verifica o ambiente de desenvolvimento do AceClip. Codigo de saida 1 se faltar algo obrigatorio.
$ErrorActionPreference = "Continue"
$failed = $false

function Write-Check([string]$Status, [string]$Name, [string]$Detail) {
    $color = @{ "OK" = "Green"; "AVISO" = "Yellow"; "ERRO" = "Red" }[$Status]
    Write-Host ("[{0,-5}] {1,-16} {2}" -f $Status, $Name, $Detail) -ForegroundColor $color
}

Write-Host "AceClip - ferramentas de desenvolvimento"

if ([Environment]::Is64BitOperatingSystem) {
    Write-Check "OK" "Windows" ([Environment]::OSVersion.VersionString + " x64")
} else {
    Write-Check "ERRO" "Windows" "AceClip exige Windows x64"; $failed = $true
}

if (Get-Command git -ErrorAction SilentlyContinue) {
    Write-Check "OK" "Git" ((git --version) -replace "^git version ", "")
} else {
    Write-Check "ERRO" "Git" "nao encontrado no PATH"; $failed = $true
}

if (Get-Command py -ErrorAction SilentlyContinue) {
    $versions = (& py --list 2>$null | Select-String -Pattern "-V:(3\.\d+)" -AllMatches |
        ForEach-Object { $_.Matches.Groups[1].Value }) -join ", "
    Write-Check "OK" "Launcher py" "versoes: $versions"
} else {
    Write-Check "ERRO" "Launcher py" "nao encontrado (winget install --id Python.Python.3.12 -e)"
    $failed = $true
}

if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
    $gpu = & nvidia-smi --query-gpu=name,driver_version --format=csv,noheader 2>$null
    Write-Check "OK" "GPU NVIDIA" "$gpu (suporte a encoder nao validado aqui)"
} else {
    $gpus = (Get-CimInstance Win32_VideoController | ForEach-Object Name) -join "; "
    Write-Check "AVISO" "GPU" "$gpus (sem nvidia-smi; suporte a encoder nao validado aqui)"
}

$python = ".\.venv\Scripts\python.exe"
if (Test-Path $python) {
    Write-Host ""
    & $python -m app.core.diagnostics_cli
    if ($LASTEXITCODE -ne 0) { $failed = $true }
} else {
    Write-Check "ERRO" ".venv" "nao existe; execute scripts\setup_dev.ps1"
    $failed = $true
}

if ($failed) { exit 1 }
exit 0
