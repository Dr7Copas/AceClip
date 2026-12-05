# Arquitetura

- `app/ui`: interface Qt; sem regras de negócio.
- `app/application`: casos de uso, orquestração e tarefas.
- `app/domain`: projeto, timeline, mídia, efeitos, áudio, legendas e exportação.
- `app/infrastructure`: FFmpeg, decodificação, GPU, banco, arquivos, cache e logs.
- `app/modules`: Gameplay Clips, Music Edits, Manual Editor, legendas, reframe, biblioteca e exportação.
- `app/ai`: engine, providers, serviços e gerenciador de modelos.

## Serviços centrais planejados
`MediaProbeService`, `PreviewService`, `TimelineEngine`, `EditingEngine`, `RenderManager`, `HardwareDetectionService`, `AIEngine` e `ProjectRepository`.

## Regras
Timeline independente da UI. Preview separado da renderização final. Render em processo/tarefa de background. Toda tarefa longa deve ter progresso, cancelamento e logs. Salvar projeto atomicamente. Validar codecs e encoders disponíveis em vez de confiar apenas no modelo da GPU.
