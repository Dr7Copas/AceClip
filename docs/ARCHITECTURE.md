# Arquitetura

- `app/ui`: interface Qt; sem regras de negócio.
- `app/application`: casos de uso, orquestração e tarefas.
- `app/domain`: projeto, timeline, mídia, efeitos, áudio, legendas e exportação.
- `app/infrastructure`: FFmpeg, decodificação, GPU, banco, arquivos, cache e logs.
- `app/modules`: Gameplay Clips, Music Edits, Manual Editor, legendas, reframe, biblioteca e exportação.
- `app/ai`: engine, providers, serviços e gerenciador de modelos.

## Serviços centrais planejados
`MediaProbeService`, `PreviewService`, `TimelineEngine`, `EditingEngine`, `RenderManager`, `HardwareDetectionService`, `AIEngine` e `ProjectRepository`.

## Logs (implementado na Fase 0.3)
- `app/infrastructure/logging`: `configure_logging` (arquivo rotativo `aceclip.log`, 5 MB × 5, UTF-8, mais console), `install_exception_hooks` (exceções não tratadas da thread principal e de threads) e `qt_messages` (mensagens do Qt → `logging`, logger `app.qt`).
- `app/core/logging_bootstrap.py` liga tudo na inicialização, antes de criar o `QApplication`.
- Nível via variável de ambiente `ACECLIP_LOG_LEVEL` (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`); valor inválido usa `INFO` e registra aviso. O arquivo `.env` **não** é carregado automaticamente.
- Destino padrão: `%LOCALAPPDATA%\AceClip\logs\aceclip.log`. Se a pasta não puder ser criada, o app continua só com console.
- Módulos usam `logging.getLogger(__name__)`; não configure handlers fora da infraestrutura.

## Regras
Timeline independente da UI. Preview separado da renderização final. Render em processo/tarefa de background. Toda tarefa longa deve ter progresso, cancelamento e logs. Salvar projeto atomicamente. Validar codecs e encoders disponíveis em vez de confiar apenas no modelo da GPU.
