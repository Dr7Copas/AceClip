py --version
git --version
if (Get-Command ffmpeg -ErrorAction SilentlyContinue) { ffmpeg -version | Select-Object -First 1 } else { Write-Warning "FFmpeg não encontrado no PATH." }
