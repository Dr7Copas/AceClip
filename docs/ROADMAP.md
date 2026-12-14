# Roadmap

- **Fase 0 — Fundação:** estrutura, identidade, ambiente, logs e testes. ✅ **Concluída em 2026-12-05** (ver CHANGELOG). Entregue: ambiente validado, git, lint/testes, logs, pastas do app, inicialização com `AppContext`, localização do FFmpeg, diagnóstico e testes de arquitetura. Não inclui: validação de encoders, detecção de GPU no app, CI.
- **Fase 1 — Aplicativo/projetos:** navegação, criar/abrir/salvar `.aceclip`, migrações, configurações e tarefas. ✅ **Concluída em 2026-12-14** (ver CHANGELOG). Entregue: 1.1 modelo de domínio ✅; 1.2 salvar/abrir ✅; 1.3 migrações ✅ (mecanismo; ainda não há versão 2); 1.4 casos de uso ✅; 1.5 tarefas em background ✅ (núcleo e ponte Qt; sem painel na interface); 1.6 configurações e recentes ✅ (armazenamento e casos de uso); 1.7 navegação na interface ✅ (tela inicial com recentes, novo/abrir/salvar/fechar, editor vazio honesto). 1.8 tela de configurações ✅. **Não inclui:** importação/timeline (Fase 2); painel de tarefas; abrir/salvar em background; abrir `.aceclip` pela linha de comando ou associação de arquivo; bloqueio entre instâncias (a última gravação vence); autosave/recuperação; aparência verificada na plataforma real.
- **Fase 2 — Mídia/timeline:** importação, metadados, thumbnails, preview, timeline básica e render inicial. 🚧 **Em andamento:** 2.1 modelo de tempo e mídia ✅; 2.2 leitura de metadados (ffprobe) ✅; 2.3 timeline no domínio ✅; próximas: 2.4 formato v2 e migração, 2.5 importação, 2.6 miniaturas, 2.7 widget da timeline, 2.8 preview, 2.9 primeira exportação, 2.10 fechamento. **Fora da fase:** efeitos, transições, velocidade, keyframes, desfazer na interface, formas de onda, proxies, codificação por GPU e legendas.
- **Fase 3 — Editor avançado:** keyframes, efeitos, transições, velocidade, áudio, snapping e undo/redo.
- **Fase 4 — Gameplay Clips:** análise, sugestões de highlights, legendas, smart reframe e exportação vertical.
- **Fase 5 — Music Edits:** análise musical, mapa de beats, montagem automática, estilos e variações.
- **Fase 6 — Biblioteca/IA:** assets com licença, AI Engine e gestão de modelos.
- **Fase 7 — Otimização:** cache, proxies, GPU, arquivos longos e recuperação.
- **Fase 8 — Distribuição:** PyInstaller, Inno Setup, testes em Windows limpo e release.

Uma fase só pode ser marcada como concluída após implementação real, testes e documentação.
