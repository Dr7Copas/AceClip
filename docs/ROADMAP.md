# Roadmap

- **Fase 0 — Fundação:** estrutura, identidade, ambiente, logs e testes. ✅ **Concluída em 2026-12-05** (ver CHANGELOG). Entregue: ambiente validado, git, lint/testes, logs, pastas do app, inicialização com `AppContext`, localização do FFmpeg, diagnóstico e testes de arquitetura. Não inclui: validação de encoders, detecção de GPU no app, CI.
- **Fase 1 — Aplicativo/projetos:** navegação, criar/abrir/salvar `.aceclip`, migrações, configurações e tarefas. 🚧 **Em andamento:** 1.1 modelo de domínio ✅; 1.2 salvar/abrir ✅; 1.3 migrações ✅ (mecanismo; ainda não há versão 2); 1.4 casos de uso ✅; 1.5 tarefas em background ✅ (núcleo e ponte Qt; sem painel na interface); 1.6 configurações e recentes ✅ (armazenamento e casos de uso); 1.7 navegação na interface ✅ (tela inicial com recentes, novo/abrir/salvar/fechar, editor vazio honesto). **Pendente para fechar a Fase 1:** tela de configurações (os padrões de novos projetos e o limite de recentes ainda não podem ser alterados pela interface).
- **Fase 2 — Mídia/timeline:** importação, metadados, thumbnails, preview, timeline básica e render inicial.
- **Fase 3 — Editor avançado:** keyframes, efeitos, transições, velocidade, áudio, snapping e undo/redo.
- **Fase 4 — Gameplay Clips:** análise, sugestões de highlights, legendas, smart reframe e exportação vertical.
- **Fase 5 — Music Edits:** análise musical, mapa de beats, montagem automática, estilos e variações.
- **Fase 6 — Biblioteca/IA:** assets com licença, AI Engine e gestão de modelos.
- **Fase 7 — Otimização:** cache, proxies, GPU, arquivos longos e recuperação.
- **Fase 8 — Distribuição:** PyInstaller, Inno Setup, testes em Windows limpo e release.

Uma fase só pode ser marcada como concluída após implementação real, testes e documentação.
