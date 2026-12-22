# Gera dist\AceClip (AceClip.exe + FFmpeg). Detalhes em scripts\build.py.
# Sem $ErrorActionPreference = "Stop": no Windows PowerShell 5.1 ele transformava as
# mensagens do PyInstaller (stderr) em erro quando a saida era redirecionada.
# Arquivo so com ASCII: o PowerShell 5.1 le .ps1 sem BOM na pagina de codigo do sistema.
& .\.venv\Scripts\python.exe scripts\build.py
if ($LASTEXITCODE -ne 0) {
    Write-Error "Build falhou (codigo $LASTEXITCODE)."
    exit $LASTEXITCODE
}
