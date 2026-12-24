# Distribuição

## Gerar o instalador
1. `.\scripts\build.ps1` gera `dist\AceClip` (~50 s; precisa do FFmpeg no PATH ou em `ACECLIP_FFMPEG_DIR`).
2. `.\.venv\Scripts\python.exe scripts\build_installer.py` gera `dist\installer\AceClip_Setup.exe` e mostra o tamanho e o SHA-256 (~4 min, 116 MB). Precisa do Inno Setup 6 (`winget install --id JRSoftware.InnoSetup -e`).

A versão vem de `app/__init__.py`; o `.iss` não compila sem ela.

## O que o instalador faz
- Instala só para o usuário, sem pedir administrador (`%LOCALAPPDATA%\Programs\AceClip`); a janela, ou `/ALLUSERS`, permite instalar para todos. Windows 10 1809 ou mais novo, x64. Em português.
- Atalho no menu Iniciar; na área de trabalho só se o usuário marcar. A associação do `.aceclip` vem marcada e pode ser desmarcada.
- Com o AceClip aberto, instalar por cima ou desinstalar pede para fechá-lo antes; em modo silencioso, recusa.
- Atualizar por cima apaga `_internal` e `licenses` da versão anterior antes de copiar.
- Desinstalar tira o programa, os atalhos e o registro. Configurações, cópias de recuperação, biblioteca, modelos de IA e cache (`%APPDATA%\AceClip` e `%LOCALAPPDATA%\AceClip`) e os projetos ficam.
- Os modelos de IA não vão no instalador: o app baixa com confirmação.
- Sem assinatura digital: o SmartScreen avisa na primeira vez.

O `AppId` do `installer/aceclip.iss` **nunca muda**: é por ele que o Windows atualiza e desinstala.

## Testar
`$env:ACECLIP_TEST_INSTALLER = "1"` e `pytest tests/integration/test_installer_real.py` (~30 s): instala numa pasta temporária, abre um projeto pelo comando do dois cliques, atualiza e desinstala. É pulado se o AceClip já estiver instalado no PC (registro, pasta padrão ou atalho).

Num PC com o AceClip instalado, a 1.1.0 foi testada com um instalador gêmeo: a mesma receita e os mesmos arquivos, com `AppId`, nome, atalho e extensão próprios. O roteiro incluiu atualizar da 1.0.0 com a lista de projetos recentes e um projeto do formato 9 (a leitura das configurações antigas é coberta pelos testes de unidade).

## Pendente
- Exportar e gerar legendas num PC confirmado sem placa NVIDIA (o teste da 8.4 funcionou, mas sem detalhes do PC: `TESTE_EM_OUTRO_PC.md`).
- As telas do instalador vistas à mão, a instalação para todos os usuários e a escolha do app padrão pelo Windows quando outro programa já abre `.aceclip`.
