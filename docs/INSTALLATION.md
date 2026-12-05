# Distribuição

Instalador oficial: `AceClip_Setup.exe`. `installer/aceclip.iss` é apenas uma base. Antes de distribuir, validar PyInstaller em Windows limpo, plugins Qt, dependências nativas, licença/configuração do FFmpeg, instalação, atalhos, atualização e desinstalação. Testar sem Python instalado. Modelos grandes não devem ser incluídos por padrão.

## Pendências conhecidas (para a Fase 8)
- `installer/aceclip.iss`: `AppId` usa `ACECLIP000001`, que não é um GUID válido. Gerar um GUID real **antes do primeiro release** e nunca mais alterá-lo (o Windows usa o AppId para atualizar e desinstalar).
- `ArchitecturesInstallIn64BitMode=x64` está obsoleto no Inno Setup 6.3+; usar `x64compatible`.
- `scripts/build.ps1` não define ícone, informações de versão do executável nem arquivo `.spec` versionado (o `.gitignore` atual ignora `*.spec`).
- Inno Setup não está instalado no ambiente de desenvolvimento; nada disso foi validado.
- Licença da build FFmpeg a distribuir ainda não decidida (ver `DECISIONS.md`); o código do AceClip é proprietário.
