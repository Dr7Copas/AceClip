# Arquitetura

- `app/ui`: interface Qt; sem regras de negócio.
- `app/application`: casos de uso, orquestração e tarefas.
- `app/domain`: projeto, timeline, mídia, efeitos, áudio, legendas e exportação.
- `app/infrastructure`: FFmpeg, decodificação, GPU, banco, arquivos, cache e logs.
- `app/modules`: Gameplay Clips, Music Edits, Manual Editor, legendas, reframe, biblioteca e exportação.
- `app/ai`: engine, providers, serviços e gerenciador de modelos.

## Serviços centrais planejados
`MediaProbeService`, `PreviewService`, `TimelineEngine`, `EditingEngine`, `RenderManager`, `HardwareDetectionService`, `AIEngine` e `ProjectRepository`.

## Inicialização (implementado na Fase 0.5)
`main.py` → `app.core.application.run()`:
1. `app/core/bootstrap.py::bootstrap_runtime` resolve as pastas, configura logs e hooks e devolve um `AppContext` (sem widgets). É a raiz de composição: serviços futuros (configurações, repositório de projetos, tarefas) são criados aqui e passados adiante, nunca instanciados por widgets.
2. `application.py` cria/reutiliza o `QApplication`, aplica identidade e estilo, abre a `MainWindow` e devolve o código de saída do `exec()`.

`run(argv, environ)` aceita ambiente injetado, o que permite testar o ciclo completo com `ACECLIP_HOME` temporário.

## Logs (implementado na Fase 0.3)
- `app/infrastructure/logging`: `configure_logging` (arquivo rotativo `aceclip.log`, 5 MB × 5, UTF-8, mais console), `install_exception_hooks` (exceções não tratadas da thread principal e de threads) e `qt_messages` (mensagens do Qt → `logging`, logger `app.qt`).
- `app/core/logging_bootstrap.py` liga tudo na inicialização, antes de criar o `QApplication`.
- Nível via variável de ambiente `ACECLIP_LOG_LEVEL` (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`); valor inválido usa `INFO` e registra aviso. O arquivo `.env` **não** é carregado automaticamente.
- Destino: `AppPaths.logs_dir` (ver abaixo). Se a pasta não puder ser criada, o app continua só com console.
- Módulos usam `logging.getLogger(__name__)`; não configure handlers fora da infraestrutura.

## Pastas do aplicativo (implementado na Fase 0.4)
`app/infrastructure/filesystem/app_paths.py` é a única fonte das pastas do AceClip (sem Qt). Nenhum outro módulo deve montar caminhos a partir de `APPDATA`/`LOCALAPPDATA`.

| Pasta | Padrão | Com `ACECLIP_HOME` |
|---|---|---|
| Configuração | `%APPDATA%\AceClip` | `<home>\config` |
| Dados (ex.: modelos) | `%LOCALAPPDATA%\AceClip\data` | `<home>\data` |
| Cache | `%LOCALAPPDATA%\AceClip\cache` | `<home>\cache` |
| Logs | `%LOCALAPPDATA%\AceClip\logs` | `<home>\logs` |

- `ACECLIP_HOME` precisa ser absoluto; valor inválido usa o padrão e registra aviso no log.
- `resolve_app_paths` só calcula; pastas são criadas sob demanda (`ensure_dirs`, ou pelo próprio serviço que as usa).
- Configuração fica no perfil roaming por ser pequena; dados, cache e logs ficam locais porque podem ser grandes.

## Regras
Timeline independente da UI. Preview separado da renderização final. Render em processo/tarefa de background. Toda tarefa longa deve ter progresso, cancelamento e logs. Salvar projeto atomicamente. Validar codecs e encoders disponíveis em vez de confiar apenas no modelo da GPU.
