# Arquitetura

- `app/ui`: interface Qt; sem regras de negócio.
- `app/application`: casos de uso, orquestração e tarefas.
- `app/domain`: projeto, timeline, mídia, legendas, fala, destaques, música, modelos, exportação e preferências.
- `app/infrastructure`: FFmpeg (leitura, análise, transcrição e exportação), arquivos de projeto, modelos, preferências, pastas do app e logs.
- Não há camadas `app/modules` nem `app/ai`: as pastas vazias criadas na Fase 0 saíram na Etapa 6.1. Cada análise de IA segue o padrão das outras (porta em `application/ports`, adaptador em `infrastructure`). O teste de arquitetura continua com regras para `app.modules` e `app.ai`, que valem se elas voltarem.

- `app/core`: raiz de composição (inicialização, `AppContext`, CLI de diagnóstico); pode importar todas as camadas.

## Dependências entre camadas (verificadas por `tests/unit/test_architecture.py`)

| Camada | Não pode importar |
|---|---|
| `domain` | nenhuma outra camada do app; só biblioteca padrão |
| `application` | `ui`, `modules`, `core` |
| `infrastructure` | `application`, `ui`, `modules`, `core` |
| `ui` | `infrastructure`, `core` |
| `modules` | `infrastructure`, `core` |
| `ai` | `ui`, `modules`, `core` |

Observação: `application` hoje usa tipos de `infrastructure` (ex.: relatório de ambiente recebe `FFmpegInstallation`), sempre com as implementações injetadas. Se esse acoplamento crescer, introduzir interfaces (`Protocol`) na aplicação.

## Serviços centrais
Já existem (com os nomes atuais): leitura de mídia (`MediaProber`), timeline e edição (`domain/timeline` + comandos), preview (`PreviewController`), exportação (`ExportService`/`RenderEngine`) e repositório de projetos (`ProjectStore`). Desde a Fase 4: transcrição e destaques (`HighlightFinder`, filtro `whisper` do FFmpeg) e gestão de modelos (`ModelManager`), ver `AI_SYSTEM.md`. Ainda planejados: detecção de hardware e um motor de IA geral (outros modelos além da transcrição).

## Inicialização (implementado na Fase 0.5)
`main.py` → `app.core.application.run()`:
1. `app/core/bootstrap.py::bootstrap_runtime` resolve as pastas, configura logs e hooks e devolve um `AppContext` (sem widgets). É a raiz de composição: serviços (configurações, recentes, projetos e tarefas) são criados aqui e passados adiante, nunca instanciados por widgets.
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

## FFmpeg e diagnóstico (implementado na Fase 0.6)
- `app/infrastructure/ffmpeg/process.py`: `run_command` executa processos com lista de argumentos (sem shell), timeout, UTF-8 e sem abrir console (`CREATE_NO_WINDOW`).
- `app/infrastructure/ffmpeg/locator.py`: localiza `ffmpeg`/`ffprobe` na ordem `ACECLIP_FFMPEG_DIR` → pasta `ffmpeg\` ao lado do `AceClip.exe` (`core/bootstrap.py::bundled_ffmpeg_dir`, só no executável; Etapa 8.1) → PATH; o log diz a origem usada; lê versão, `configuration` e licença (LGPL/GPL/nonfree). `ACECLIP_FFMPEG_DIR` inválido é erro, não é ignorado.
- `app/application/services/environment_report.py`: monta o relatório (Python, PySide6, FFmpeg, licença, pastas) com fontes injetadas.
- `python -m app.core.diagnostics_cli`: imprime o relatório; saída 1 se houver ERRO. `scripts/check_environment.ps1` acrescenta Windows, Git, launcher `py` e GPU.
- A exportação testa os codificadores com uma codificação de verdade (processador sempre; placa NVIDIA na resolução do vídeo, Etapa 7.2: ver RENDER_ENGINE.md). O diagnóstico ainda não mostra a placa; o script só a informa.

## Projetos `.aceclip` (implementado na Fase 1.2)
- `app/infrastructure/project_files/`: `schema_v1.py` (estrutura), `codec.py` (projeto ↔ documento, versão), `repository.py` (`JsonProjectRepository`), `errors.py`.
- `app/infrastructure/filesystem/atomic_write.py`: gravação atômica usada pelo repositório e disponível para configurações futuras.
- Detalhes do formato em `PROJECT_FORMAT.md`.

## Casos de uso de projeto (implementado na Fase 1.4)
- `app/application/ports/project_store.py`: porta `ProjectStore` (`open`, `save`, `backup`), implementada por `JsonProjectRepository`.
- `app/application/use_cases/project_document.py`: `ProjectDocument` — projeto aberto, caminho, `has_unsaved_changes` (compara `modified_at` com o último salvamento) e backup pendente.
- `app/application/use_cases/projects.py`: `ProjectUseCases.create/open/save/save_as`. Falhas chegam como `ProjectOperationError` (mensagem para o usuário + caminho). `save_as` torna o caminho absoluto e acrescenta `.aceclip` se faltar.
- Ligado em `core/bootstrap.py` como `AppContext.projects`. A interface (Etapa 1.7) usa só isso, nunca o repositório.
- Exceção documentada: `projects.py` importa `ProjectStorageError` da infraestrutura apenas para traduzir o erro.

## Tarefas em background (implementado na Fase 1.5)
- `app/application/task_manager/` (sem Qt): `TaskManager.submit(nome, função)` roda a função num `ThreadPoolExecutor` (2 threads por padrão) e devolve um `TaskHandle` (`status`, `snapshot()`, `cancel()`, `wait()`, `result()`).
- A função recebe um `TaskContext`: `report_progress(fração 0–1 ou None, mensagem)`, `raise_if_cancelled()`, `cancellation.wait(s)` e um logger `app.tasks.<nome>`.
- Cancelamento **cooperativo**: a tarefa precisa consultar o token; tarefa que nunca começou termina `CANCELLED` sem rodar. Estados: `PENDING → RUNNING → SUCCEEDED | FAILED | CANCELLED`, com transições atômicas e um único evento `FINISHED` por tarefa.
- Erros da função viram `FAILED`, são registrados no log com traceback e relançados por `result()`. Ouvinte com defeito é registrado e ignorado. `FINISHED` é entregue antes de `wait()`/`result()`/`shutdown()` retornarem; por isso um ouvinte nunca deve chamar `wait()`/`result()` da própria tarefa.
- Eventos (`STARTED`, `PROGRESS`, `FINISHED`, com `TaskSnapshot` imutável) chegam aos ouvintes **na thread da tarefa**. A interface usa `app/ui/tasks/QtTaskBridge`, que reemite como sinais Qt entregues na thread da interface.
- Ligado como `AppContext.tasks`; `run()` chama `shutdown_services()` ao sair (cancela tudo e espera até 5 s).
- Limitações: threads servem para E/S e para coordenar subprocessos; trabalho pesado de CPU (ex.: FFmpeg) deve rodar em subprocesso dentro da tarefa. Ainda não há fila com prioridades, retentativa nem painel de tarefas na interface.

## Configurações e projetos recentes (implementado na Fase 1.6)
- Tipos em `app/domain/preferences/`: `AppSettings` (taxa de quadros e resolução padrão de novos projetos; limite de recentes, 1–50, padrão 10) e `RecentProjects` (mais recente primeiro, sem caminhos repetidos ignorando maiúsculas, com limite). `path_key` é a chave única de comparação de caminhos, também usada por `same_file`.
- Arquivos em `config_dir` (`%APPDATA%\AceClip`): `settings.json` (`format_name` `AceClip.settings`, `format_version` 2 desde a Etapa 7.2, com `export.use_gpu`; um v1 é lido com a placa ligada e vira v2 ao salvar) e `recent_projects.json` (`AceClip.recent_projects`, `format_version` 1), JSON UTF-8, campos desconhecidos recusados, gravação atômica. Nada é gravado até algo mudar.
- `app/infrastructure/preferences/JsonPreferencesStore`: ler nunca derruba o app. Arquivo ausente ou ilegível → padrões. Arquivo inválido → preservado como `*.corrupt.json` (`-2`, `-3`... sem sobrescrever) e padrões. Versão mais nova → padrões, arquivo intacto e protegido contra gravação nesta sessão. Falha ao gravar → `PreferencesWriteError` (`OSError`).
- Aplicação (`use_cases/preferences.py`): `SettingsUseCases.current` / `update(**alterações)` (valida, grava e só então troca o valor; falha mantém o anterior). `RecentProjectsUseCases.list()` (entradas com `exists`; arquivos ausentes não são removidos sozinhos — disco desconectado é normal), `record`, `remove`, `clear`; relê o arquivo antes de cada alteração e serializa alterações entre threads.
- `ProjectUseCases` recebe `settings` (padrões de `create()` sem parâmetros) e `on_project_used`, chamado só depois de abrir ou salvar com sucesso. Falha ao registrar recentes vira aviso no log e nunca invalida a operação.
- Ligado em `core/bootstrap.py` como `AppContext.settings` e `AppContext.recent_projects`, carregados depois dos logs.
- Limitações: com duas instâncias abertas, a última gravação vence; o usuário não é avisado na interface quando um arquivo inválido é substituído pelos padrões (só no log). `RecentProjectsUseCases.list()` verifica a existência de cada arquivo (`os.path.exists`), o que pode travar segundos numa unidade de rede desconectada: a interface deve chamá-lo via `TaskManager`, nunca na thread da interface. `last_used_at` é atualizado ao abrir e ao salvar.

## Navegação na interface (implementado na Fase 1.7)
- `app/application/use_cases/workspace.py`: `Workspace` (sem Qt) guarda o projeto aberto e faz os fluxos novo/abrir/salvar/salvar como/fechar. Regra única: antes de substituir ou fechar um projeto com alterações não salvas — **inclusive um projeto novo nunca salvo** — pergunta Salvar/Não salvar/Cancelar. Escolher Salvar e cancelar o diálogo de arquivo cancela a operação. Erros chegam ao usuário por `UserPrompts.show_error`; os métodos devolvem `bool` e não levantam.
- `app/application/ports/user_prompts.py`: porta `UserPrompts` (perguntar sobre alterações, escolher arquivo para abrir/salvar, confirmar, mostrar erro). Implementação Qt em `app/ui/dialogs/qt_prompts.py`; testes usam respostas programadas (`prompts` em `tests/conftest.py`), sem diálogos modais.
- `app/ui/main_window.py`: uma única janela com `QStackedWidget` (tela inicial ↔ tela do projeto), sem janelas de topo extras. Menu Arquivo: Novo (Ctrl+N), Abrir (Ctrl+O), Salvar (Ctrl+S), Salvar como (Ctrl+Shift+S), Fechar projeto, Configurações (Ctrl+,), Sair (Ctrl+Q); Salvar/Salvar como/Fechar só habilitados com projeto aberto. Título `Nome[*] — AceClip` com indicador de alteração. `closeEvent` passa pela mesma pergunta (Cancelar mantém a janela aberta).
- A janela delega partes a controladores próprios (Etapa 4.11): `ui/export_controller.py` (verificação na abertura, destino, progresso na barra de status e cancelamento), `ui/media_import.py` (escolher e ler arquivos em background) e `ui/media_thumbnails.py` (miniaturas da lista de mídia). A janela só liga sinais e atualiza as ações.
- `app/ui/screens/start_screen.py`: Novo projeto, Abrir projeto e Projetos recentes. A lista é carregada em background (`app/ui/tasks/task_runner.py` sobre `TaskManager`), com estado “Carregando…”; respostas antigas são descartadas. Entradas de arquivos ausentes aparecem marcadas; ativá-las oferece removê-las da lista, sem tentar abrir. Menu de contexto “Remover da lista” e botão “Limpar lista” (com confirmação).
- `app/ui/screens/editor_screen.py`: a tela do projeto (ver “Interface em quatro áreas”, 3.1).
- `app/ui/dialogs/new_project_dialog.py`: nome, taxa de quadros e resolução, com padrões vindos das configurações.
- `core/application.py::create_main_window` entrega à janela só serviços da aplicação (a interface não importa `app.core`).
- Os cartões “Gameplay Clips / Music Edits / Manual Editor — Em desenvolvimento” saíram da tela inicial; voltam quando os módulos existirem. Gameplay Clips voltou na 4.10 e Music Edits na 5.8.
- Limitações: abrir e salvar rodam em background desde a 7.5 (o que ainda fica na thread da interface está em “Abrir e salvar sem travar a janela”); atalhos e textos ainda não revisados para acessibilidade; aparência só verificada em modo offscreen.

## Tela de configurações (implementada na Fase 1.8)
- `app/ui/dialogs/settings_dialog.py`: taxa de quadros e resolução padrão de novos projetos e limite de projetos recentes (1–50). Só coleta valores; `MainWindow.edit_settings` grava via `SettingsUseCases.update` e mostra `PreferencesOperationError` ao usuário (o valor anterior é mantido).
- `app/ui/dialogs/format_fields.py`: campos de taxa e resolução compartilhados com o diálogo de novo projeto.
- Mudar o limite com a tela inicial aberta recarrega os recentes em background. Reduzir o limite só esconde entradas até o próximo registro, que grava a lista já cortada.
- Nomes e caminhos do usuário são exibidos como texto puro na tela do projeto e na pergunta sobre alterações. Nomes reservados do Windows (`CON`, `COM1`...) recebem `_` na sugestão de arquivo.

## Tempo e mídia (implementado na Fase 2.1)
- `app/domain/timing.py`: `frames_to_seconds`, `seconds_to_frames` (`FLOOR`, `NEAREST`, `CEIL`) e `exact_seconds` (`Fraction`/inteiro, não negativo).
- `app/domain/media/`: `MediaSource` (UUID, caminho absoluto, `MediaFingerprint`, `MediaInfo`; igualdade por ID), `MediaInfo` (duração, vídeo opcional e zero ou mais faixas de áudio), `VideoStreamInfo` (tamanho gravado, rotação 0/90/180/270, `display_size`, taxa média e marca de taxa variável) e `AudioStreamInfo`.
- Leitura de metadados (2.2): porta `app/application/ports/media_prober.py::MediaProber`, implementada por `app/infrastructure/ffmpeg/probe.py::FFprobeMediaProber` (`ffprobe -of json`, só o protocolo `file`, timeout de 30 s). Devolve `MediaSource` ou `MediaProbeError` com mensagem para o usuário. Bloqueia: chamar fora da thread da interface.
- Critérios: taxa variável quando a média difere da nominal em mais de 0,1% ou não é informada (heurística por metadados; variações menores passam como constantes); rotação em graus anti-horários, como no ffprobe; capa de álbum não é vídeo; imagens (inclusive GIF) são recusadas; faixa de áudio incompleta é ignorada com aviso; nome da faixa vem só da tag `title`.
- Ligado ao `AppContext` pela importação (2.5); ver abaixo.

## Timeline (implementada na Fase 2.3)
- `app/domain/timeline/model.py`: `Timeline` → `Track` (vídeo/áudio) → `Clip`, todos imutáveis. `Clip`: ID, `media_id`, tipo, `stream_index`, `start` e `duration` em quadros (intervalo semiaberto), `source_in` (`Fraction`) e `link_id` opcional.
- Regras: sem sobreposição na mesma trilha; clipe só em trilha do mesmo tipo; clipes vinculados têm a mesma mídia, posição, duração e `source_in`; o clipe não passa do fim da mídia (apenas quadros completos) e a faixa usada precisa existir.
- `operations.py`: adicionar, mover, aparar início/fim (limitado à mídia e aos vizinhos), dividir e apagar, sempre no grupo vinculado. Sem edição em cascata (ripple).
- `AceClipProject` é dono de `media` e `timeline`: `add_media`, `remove_media` (recusa mídia em uso) e `set_timeline` (valida e marca a alteração). A taxa de quadros não muda com clipes na timeline.
- `app/application/commands/timeline.py`: um comando por edição e `execute(projeto, comando)`. `AddMediaToTimeline` cria vídeo e áudios vinculados e as trilhas que faltarem. Cada comando tem um rótulo, usado em desfazer/refazer (3.2).
- Gravação no `.aceclip` v2 (2.4): `project_files/schema_v2.py` e `codec_media.py`; ver `PROJECT_FORMAT.md`.

## Importação de mídia (implementada na Fase 2.5)
- Arquivo → Importar mídia (Ctrl+I) ou o botão na tela do projeto. `application/use_cases/media_import.py::MediaImporter` lê os arquivos numa tarefa de background, com progresso e cancelamento; um arquivo com erro não impede os outros (erros listados ao final).
- `Workspace.add_media`/`remove_media` alteram o projeto na thread da interface e avisam os ouvintes; o resultado de uma leitura é descartado se o projeto foi trocado. Arquivo já presente (mesmo caminho, sem diferenciar maiúsculas) é ignorado.
- `ui/screens/media_panel.py` lista as mídias; arquivos ausentes são verificados em background e marcados. "Remover do projeto" no menu de contexto (não apaga o arquivo).
- `core/bootstrap.py` localiza o `ffprobe`; sem FFmpeg o app abre normalmente e só a importação fica desabilitada, com o motivo na tela.
- Limitações: sem arrastar e soltar; abrir/salvar ainda na thread da interface. Cancelar também interrompe a leitura em andamento.

## Processos externos e miniaturas (implementado na Fase 2.6)
- `infrastructure/ffmpeg/process.py::run_command(args, timeout, check_cancelled)`: `Popen` sem shell; consulta o cancelamento a cada 50 ms enquanto esvazia stdout/stderr; ao cancelar ou estourar o tempo, `terminate()` e, se preciso, `kill()`. A função de cancelamento levanta a exceção de quem chamou.
- Porta `ThumbnailProvider`, implementada por `FFmpegThumbnailer`: um quadro do meio do vídeo (ou do início, se o meio não render), até 320×180, com rotação aplicada, em `cache_dir/thumbnails`. Chave: caminho, tamanho, data e instante; gravação por arquivo temporário e `replace`.
- A interface usa um `TaskManager` próprio (1 thread), para não disputar com importação e recentes. Sem vídeo, arquivo ausente ou falha: espaço reservado (a falha só vai para o log). Fechar ou trocar de projeto cancela as pendentes.
- Limitações: tiras de quadros nos clipes desde a 3.10. Limite e limpeza do cache desde a 7.3 (ver “Cache: limite e limpeza”).

## Timeline na interface (implementada na Fase 2.7)
- `app/ui/timeline/`: `geometry.py` (quadros ↔ pixels, sem Qt; posições sempre a partir do quadro inteiro), `widget.py` (desenho e gestos) e `panel.py` (botões, posição e rolagem).
- O widget não decide regras: cada gesto emite um comando, e `Workspace.run_timeline` aplica no projeto, mostra a mensagem do domínio se recusar e avisa os ouvintes. A prévia do arraste é o próprio comando calculado sem alterar o projeto.
- Gestos: clique seleciona (realça os vinculados); clique na régua ou no vazio move o cursor; arrastar o corpo move; arrastar as bordas apara; S divide no cursor; Del apaga; Esc cancela o arraste; setas/Home/End movem o cursor; Ctrl+rolagem ou −/+ faz zoom. Mídia entra por "Adicionar à timeline" (ou duplo clique), sempre depois do último clipe.
- Vídeo aparece em cima (a última trilha de vídeo primeiro), áudio embaixo. Soltar onde o domínio não permite devolve o clipe e mostra o motivo na barra. Uma timeline longa entra com o zoom ajustado à largura. Editar a timeline não reconstrói a lista de mídia nem consulta o disco de novo.
- Seleção e cursor são estado só da interface; o preview (2.8) vai usar o mesmo cursor.
- Limitações: sem criar/remover trilhas; sem arrastar mídia da lista.

## Preview (implementado na Fase 2.8)
- `application/use_cases/preview.py` (sem Qt): `preview_at(projeto, quadro)` diz que arquivo, instante exato e faixa de áudio mostrar. Vale o clipe da última trilha de vídeo; o som é o do áudio vinculado; sem vídeo, o primeiro clipe de áudio; sem nada, tela preta.
- `ui/preview/`: `player.py` (adaptador do `QMediaPlayer`), `controller.py` e `panel.py`. **O tempo é de um relógio próprio**, não da posição do player: não há realimentação, vazios funcionam sozinhos e o player só é reposicionado se se afastar mais de 250 ms (no máximo a cada 0,7 s). Mudanças seguidas do cursor viram um único seek.
- O botão toca/pausa (ou Espaço, no editor inteiro desde a 9.1); a timeline segue o cursor. Arquivo ausente, só áudio ou que o player não consegue abrir mostra aviso (o erro do Qt vai para o log). H.264, HEVC e AV1 (gerado por NVENC) foram abertos pelo player. Fechar, trocar de projeto ou fechar o app para e solta o arquivo.
- Medido em gravações reais 1080p: posicionar leva ~60–120 ms no mesmo arquivo e ~370 ms ao trocar; a troca durante a reprodução pausa ~300 ms.
- Limitações: aproximado (o quadro exato é o da exportação); até dois áudios ao mesmo tempo desde a 5.3 (o do vídeo e um extra; um terceiro só na exportação); pré-carrega o próximo trecho num segundo player de vídeo desde a 5.7b (volume e fades desde a 3.5); a verificação de arquivo ausente usa o resultado da checagem em background.

## Exportação (implementada na Fase 2.9)
Ver `RENDER_ENGINE.md`. Na abertura, uma tarefa testa de verdade o codificador (`ExportService.check`); se falhar, Exportar fica desabilitado com o motivo. `domain/export/plan.py` (plano), `application/use_cases/render_plan.py` e `export.py`, porta `RenderEngine`, `infrastructure/ffmpeg/render.py` (roda as partes), `render_graph.py` (grafo de filtros e argumentos, sem rodar nada), `render_parts.py` (divisão em partes de no máximo 24 entradas, desde a 5.5) e `process.py::run_streaming`. Arquivo → Exportar vídeo (Ctrl+E), com barra de progresso e cancelar; fechar durante a exportação pede confirmação. Roda num `TaskManager` próprio.

## Interface em quatro áreas (implementada na Fase 3.1)
- Tela do projeto: mídia (grade de miniaturas) à esquerda, preview com controles (início, tocar, fim, tempo) no centro, propriedades à direita e timeline embaixo; botão Exportar no canto do menu. Áreas redimensionáveis.
- Propriedades (`ui/screens/inspector.py`): dados do projeto, ou do clipe selecionado (tipo, início, duração e trecho do original; volume e fades desde a 3.5).
- Tema em `ui/style.py`: cinza escuro com laranja dourado; texto escuro sobre o dourado. Fonte do sistema na interface, sem ícones de terceiros (a única fonte empacotada é a das legendas gravadas no vídeo, Fase 4.9).
- Só aparecem controles de funções que existem.

## Desfazer e refazer (implementado na Fase 3.2)
- `domain/project/state.py::ProjectState`: cópia imutável do que o usuário edita (nome, formato, mídia, timeline). `AceClipProject.state()` / `restore()` (valida antes de aplicar).
- `application/use_cases/history.py`: pilhas com o estado anterior de cada ação, até 200. O `Workspace` registra uma entrada por ação (um lote de importação é uma só; comando recusado ou sem efeito não registra) e limpa o histórico ao criar, abrir ou fechar; salvar não apaga.
- “Alterações não salvas” compara o **conteúdo** com o do último salvamento: desfazer até lá volta a contar como salvo. Projeto nunca salvo continua não salvo.
- Menu Editar e botões na timeline, com o nome da ação; Ctrl+Z, Ctrl+Y e Ctrl+Shift+Z.
- Limitações: o histórico não é gravado no arquivo; mudar o zoom, a seleção ou o cursor não é uma ação.

## Encaixe magnético (implementado na Fase 3.3)
- `ui/timeline/snapping.py` (puro): ao arrastar, a borda gruda no início da timeline, no cursor ou na borda de outro clipe a até 8 px (igual em qualquer zoom). Ao mover vale a borda mais próxima (início ou fim); ao aparar, só a arrastada. O grupo vinculado arrastado não conta.
- É aplicado antes de montar o comando: as regras continuam no domínio. A linha-guia só aparece se o clipe realmente ficar no ponto.
- Botão “Encaixe” na timeline (ligado por padrão, vale só na sessão); Alt ignora durante um arraste. O cursor (playhead) não gruda ao ser arrastado.

## Modelo v3 (implementado na Fase 3.4; interface nas etapas 3.5 a 3.9)
- `domain/timeline/adjustments.py` (velocidade, valores animáveis, keyframes, transições), campos novos em `Clip`/`Track`, `domain/project/marker.py`; `codec` v3 e migração v2→v3 (`PROJECT_FORMAT.md`).
- Trilha travada recusa adicionar, mover, aparar, dividir e apagar (vale para o grupo vinculado). Edições que desfazem um corte removem a transição dele.
- Até a 3.8 a exportação recusava o que ainda não aplicava; desde a 3.9 aplica tudo.

## Propriedades, trilhas e marcadores (implementado na Fase 3.5)
- Painel do clipe: volume (0–200%, só se houver áudio) e fade de entrada/saída. Com um clipe de áudio selecionado, muda só ele; com o de vídeo, a imagem e todo o som vinculado (“vários” quando os volumes diferem). Arrastar o controle só mostra o número; o comando sai ao soltar, como uma ação de desfazer. Trilha travada desabilita.
- Cabeçalho das trilhas: silenciar (áudio) ou ocultar (vídeo) e travar. Marcadores: botão ou M no cursor; clicar leva o cursor; botão direito renomeia, troca a cor ou remove; entram no encaixe.
- Comandos `SetVolume`, `SetFades`, `SetTrackFlags` e, para marcadores, `Workspace.add/update/remove_marker`.
- Preview: aplica volume e fades de áudio até 100%. Volume acima de 100% só se ouve na exportação; o fade da imagem aparece com o vídeo pausado (3.7).

## Velocidade (implementada na Fase 3.6)
- Constante, de 0,25× a 4× (painel do clipe). `set_speed` mantém o início e o trecho usado: duração = trecho ÷ velocidade, limitada pelo próximo clipe e pelo fim da mídia; vale para o grupo vinculado, encurta fades e remove transições ligadas. Um passo de desfazer.
- Exportação: `setpts` antes do `fps` no vídeo; `atempo` (encadeado abaixo de 0,5) no áudio, mantendo o tom, com a contagem de amostras completada e cortada no tamanho da timeline.
- Preview: `setPlaybackRate` com compensação de tom quando disponível. O clipe na timeline mostra a velocidade. Medido em gravação 1080p HEVC de taxa variável: de 0,25× a 4× sem reposicionamentos. A roda do mouse sobre um controle do painel sem foco rola o painel em vez de alterar o clipe.

## Cor e quadro exato (implementado na Fase 3.7)
- Painel do clipe de vídeo: brilho, contraste e saturação (-100 a 100) e “Redefinir cor”; um passo de desfazer por ajuste. Selecionar o áudio não mostra cor (o comando `SetColor` sempre age nos clipes de vídeo do grupo).
- Com o vídeo pausado, se o quadro tem cor ou está num fade, `ui/preview/exact.py` pede ao motor de exportação (`render_still`, mesmo grafo de filtros) a imagem e a mostra sobre o vídeo. Roda em background, com atraso de 150 ms, cache em `cache_dir/preview_frames` (100 imagens). Medido em 1080p: cerca de 0,4–0,5 s.
- Tocando, o preview mostra o vídeo sem cor nem fade de imagem.
- Limitações: ao mover o cursor pausado aparece primeiro a imagem sem cor e, cerca de meio segundo depois, a exata; o pedido divide a fila de uma thread com as miniaturas e, depois de importar muitos arquivos, espera por elas (formas de onda e tiras têm fila própria desde a 3.10); o cache pode chegar a cerca de 100 MB.

## Transições (implementadas na Fase 3.8)
- Painel do clipe de vídeo: “Transição para o próximo” (nenhuma, esmaecer, limpar, deslizar), direção e duração. Exige um clipe encostado depois e sobra no arquivo; se não couber, o domínio explica (inclusive quantos quadros aparar) e o controle volta ao valor atual. Um passo de desfazer.
- Na timeline: losango dourado no corte e uma barra do tamanho da janela da transição.
- Exportação: `video_segments` (aplicação) cria um `TransitionSegment` para a janela `[corte − ⌊d/2⌋, corte + ⌈d/2⌉)`, com o clipe da esquerda passando do fim e o da direita começando antes do início, cada um pela mesma cadeia (velocidade, cor, escala, fades); `xfade` mistura os dois. A duração da timeline não muda.
- Só há transição se os dois clipes do corte forem os visíveis ali; coberto por uma trilha de cima, o corte fica seco. O áudio corta seco.
- Fades no fim do primeiro clipe e no começo do segundo continuam valendo dentro da janela: a transição passa pelo preto. Edições depois (aparar, mover, dividir perto do corte, mudar a velocidade) podem remover a transição sem aviso; desfazer a traz de volta.
- **Fase 6.4:** seis tipos novos (escurecer, clarão, zoom, desfoque, pixelizar, círculo; `TransitionKind.directional` diz quais usam direção, só limpar e deslizar). `render_graph._xfade_name` usa uma tabela tipo → nome do `xfade` conferida no FFmpeg 9.1; um tipo desconhecido vira `RenderError`. A seção mora em `ui/screens/transition_section.py` (o painel de propriedades só a encaixa).
- **Em todos os cortes / Tirar de todos** (6.4): botões da seção. `domain/timeline/track_transitions.py::set_track_transitions` percorre os cortes da trilha de vídeo do clipe da esquerda para a direita e aplica onde cabe (mesmas regras do corte a corte: espaço nos clipes, já contando a transição que entra, e sobra do arquivo); os outros cortes ficam como estavam. Comando `SetTrackTransitions` (um passo de desfazer; `result()` conta cortes mudados e pulados para a linha de status, via `ui/track_transitions.py`). Nada é aplicado sozinho; os fades curtos dos estilos da montagem (Fase 5) continuam como estavam. Uma transição antiga num corte pulado que deixa de caber (pela que entra no clipe) sai e é contada à parte na mensagem. Limite: o botão usa a transição já aceita no corte do clipe selecionado; se esse corte a recusa, o seletor volta ao que o projeto tem e o botão fica desabilitado.
- Preview pausado dentro da janela mostra o quadro exato (cerca de 0,6 s em 1080p); tocando, mostra o corte seco.

## Keyframes (implementados na Fase 3.9)
- Volume, brilho, contraste e saturação. Botão ◆ ao lado de cada controle: marca ou remove um keyframe no cursor (instante do arquivo de origem). Com o ajuste animado, mexer no controle grava o keyframe no cursor e o controle mostra o valor interpolado ao mover o cursor; fora do clipe, fica desabilitado. Um passo de desfazer por mudança.
- Regra única em `AnimatedValue.value_at` (domínio), usada pelo painel, pelo volume do preview e, traduzida em expressão `if(lt(...))`, pela exportação (`eq` e `volume` com `eval=frame`, tempo da origem = início do trecho + t × velocidade).
- Na timeline, losangos brancos marcam os keyframes dentro do trecho visível do clipe.
- Comando `SetAnimation`; “Redefinir cor” substitui a animação de cor por valores fixos.
- Limitações: interpolação só linear ou “hold” (a escolha do hold ainda não tem controle; vem de arquivo); sem arrastar keyframes; no preview tocando, a cor animada não aparece (pausado, sim).

## Formas de onda e tiras de miniaturas (implementadas na Fase 3.10)
- `FFmpegWaveforms` (infra, porta `WaveformProvider`): mistura cada faixa em mono, retifica na taxa original (assim agudos não somem na reamostragem) e guarda 100 níveis por segundo, em decibéis (0 = abaixo de -48 dB, 255 = máximo; nível aproximado, ~4 dB abaixo do pico), em `cache/waveforms`. Chave: caminho, tamanho e data atuais e a faixa. Uma hora de áudio: ~5 s na primeira vez, ~350 kB, ~10 ms do cache.
- `FFmpegThumbnailer.frame_at`: quadro 160×90 num segundo inteiro da origem, no mesmo cache das miniaturas (chave separada); segundos inteiros fazem o mesmo quadro servir em vários zooms.
- `ClipVisuals` (UI): guarda em memória, pede em background numa fila própria (`visual_tasks`, uma thread, encerrada com as outras) e avisa a timeline para redesenhar. Falhas e arquivos ausentes não são repetidos; no máximo 48 pedidos pendentes e 400 quadros em memória (os mais antigos voltam do disco); troca de projeto cancela tudo.
- O desenho nunca espera: sem dado, mostra o fundo do clipe. A onda segue o trecho, a velocidade, o zoom e o volume (inclusive keyframes); no vídeo, no máximo 12 quadros por clipe em qualquer zoom. O nome do clipe ganha um fundo escuro para continuar legível. Medido com gravações reais: ~3 ms por pintura da área visível, em qualquer zoom.
- Limitações: a onda não mostra fades; com muitos clipes visíveis, os quadros chegam aos poucos; o cache em disco não tem limite de tamanho ainda.

## Destaques (Fases 4.2, 4.3 e 4.3b)
- **Pela fala (em uso desde a 4.3b).** `domain/speech/` (`Transcript`, `TranscriptSegment` com suas `TranscriptWord`: frases e palavras com tempos em segundos, base também para as legendas da 4.8). `domain/highlights/reactions.py::score_speech` (puro): procura reações ditas em voz alta (lista em português do Brasil: “boa”, “nossa”, “não acredito”, “que isso”, palavrões, “kkk”, “haha”…), sem acento e sem diferenciar maiúsculas. Cada palavra vale `log(trechos / trechos em que aparece)`, nunca menos de 0,5: os bordões da própria gravação pesam pouco. Soma por janelas de 15 s (passo de 5 s); as melhores, a pelo menos 30 s uma da outra, até 40 **candidatos para revisar**. O trecho vai de 6 s antes da primeira reação a 4 s depois da última, sem cortar frase e sem passar do fim da mídia. Nota 40–100 relativa à janela mais forte. Cada candidato traz as reações e a frase dita (`Highlight.quote`).
- `infrastructure/ffmpeg/transcription.py::FFmpegTranscriber` (porta `Transcriber`), desde a Etapa 4.7, em duas passadas com as faixas de áudio misturadas (`amix`): (1) mede o nível do som a cada 0,1 s (`astats`, só decodifica o áudio); (2) `speech_chunks.py` corta em trechos de até 28 s no ponto mais baixo, pula trechos em silêncio, começa cada um 0,3 s antes do primeiro som e completa com silêncio até 30 s (`asegment` + `apad` + `concat`); com `queue=30` o filtro `whisper` recebe exatamente um trecho por vez (sem palavra cortada no meio nem janela fixa) e `max_len=1` devolve cada palavra com início e fim. Os tempos voltam para a gravação pela posição de cada trecho; o que cai no enchimento é descartado. `whisper_words.py` junta pontuação solta, tira laços (a mesma sequência curta 5+ vezes; 3 é reação de verdade, como "vai, vai, vai"), limita o início de cada palavra pelo tamanho dela e descarta frases inventadas; `domain/speech/grouping.py::group_words` forma as frases (pontuação final, pausa de 1,5 s nos tempos do modelo, até 8 s ou 24 palavras), cada uma com suas palavras (`TranscriptWord`). Até 40 trechos por processo (cada um carrega o modelo, ≈4 s). Tenta a GPU; se o grupo falhar na GPU e funcionar no processador, segue no processador; se falhar nos dois, o problema é o arquivo. O whisper.cpp não abre caminho com acento no Windows (testado): o FFmpeg roda na pasta do modelo e recebe só o nome do arquivo. Progresso: 5% da medição, o resto pelos trechos; cancelável. Cache (versão 2) por arquivo, tamanho, data e modelo em `cache/transcripts` — **guarda o texto das conversas da gravação**. Na abertura, `has_filter` confere se o FFmpeg tem o filtro `whisper`; sem ele os destaques ficam desabilitados com o motivo.
- Modelo: `ggml-large-v3-turbo-q5_0.bin` (MIT), instalado pela janela Modelos de IA (Etapa 4.6). `HighlightFinder(resolve=…)` monta o transcritor a cada uso, então instalar ou remover vale na hora.
- `application/use_cases/highlights.py::HighlightFinder` (transcreve e pontua), no `AppContext` como `highlights`, na fila `analysis_tasks`.
- Medido com uma live de 114 min (jogo e voz numa faixa, com supressão): 5,6 min na GPU (RTX 5060), 0,03 s do cache (0,15 MB). Contra os trechos que o usuário marcou: 6 de 12 bons entre os 40 candidatos, e 3 de 5 trechos reprovados também entram. Medida otimista: a lista de reações foi escrita depois de ler esses mesmos trechos.
- **Pelo volume (4.2, fora de uso).** `score_highlights` e `infrastructure/ffmpeg/analysis.py::FFmpegMediaAnalyzer` (volume EBU R128, silêncios e cenas numa passada) continuam no código e testados, mas não estão ligados ao app: nas lives do usuário, nenhum dos 5 primeiros trechos era destaque (ver `DECISIONS.md`).
- Painel (4.3): aba **Destaques** ao lado de **Mídia** (`ui/highlights/panel.py`, só exibe e emite sinais). `HighlightsController` analisa a mídia selecionada em `analysis_tasks`, com progresso e cancelamento, uma análise por vez; guarda os candidatos em memória por mídia enquanto o projeto estiver aberto (não vão para o `.aceclip`; refazer usa o cache). Marcar e **Adicionar à timeline** executa `AddHighlights`: os trechos vão para o fim da timeline em ordem da gravação, com o áudio vinculado, num só passo de desfazer. **Ver** leva o cursor ao clipe que contém o início do trecho e **Marcar** cria um marcador no pico — os dois só quando o trecho já está na timeline (`locate_in_timeline`), porque o preview mostra a timeline, não a mídia solta. **Descartar** tira da lista até fechar o projeto.
- Limitações: só português (idioma fixo e lista de reações pt-BR); não entende o assunto, então conversa animada comum também aparece; o início de uma palavra depois de pausa ainda pode vir adiantado (medido: mediana 0,3 s, 10% passam de 0,7 s); sem GPU, a transcrição de uma live leva mais de uma hora; ver um candidato exige adicioná-lo antes.

## Enquadramento (Fase 4.4)
- Domínio: `Clip.zoom`, `Clip.focus_x`, `Clip.focus_y` (`AnimatedValue`, só vídeo; `Clip.framed` diz se saiu do padrão). `cover_zoom` (puro) calcula o zoom que cobre a tela a partir do tamanho de exibição da fonte. `set_framing` fixa os três valores no vídeo do grupo (como `set_color`); os keyframes usam `set_animated` (`ANIMATABLE` ganhou as três propriedades), presos ao tempo da origem como os de cor.
- Comandos: `SetFraming` ("ajustar enquadramento") e `SetAnimation`. Formato v4 (`schema_v4.py`, migração `_v3_to_v4`).
- Exportação: `VideoSegment` leva o enquadramento; `render.py::_framed_chain` faz escala + sobreposição numa tela preta. `build_still_plan` gera o quadro exato também para clipes enquadrados.
- Interface: `ui/screens/framing_section.py` (seção do inspetor, só exibe e emite sinais): Zoom, Foco horizontal e Foco vertical com ◆, **Preencher a tela** (zoom de cobertura, mantém o foco) e **Redefinir**. Losangos dos keyframes na timeline.
- Formato do projeto (4.5): `domain/timeline/canvas.py::fill_canvas` (puro) dá o zoom de cobertura da nova tela aos clipes de vídeo com zoom 100% ou de cobertura da tela antiga, sem animação; zoom escolhido à mão ou animado, foco e trilhas travadas ficam como estão. `Workspace.change_format(resolução, preencher)` troca a resolução e aplica isso num passo de desfazer ("mudar formato"). Interface: `ui/dialogs/format_dialog.py` (Arquivo → Formato do projeto…). `build_still_plan` também gera o quadro exato quando a proporção da gravação difere da tela.
- Limitações: tocando, o player mostra o vídeo original (sem enquadramento, como a cor); o enquadramento aparece com o vídeo pausado (quadro exato) e na exportação. Sem arrastar a imagem no preview e sem acompanhamento automático (fora da Fase 4). Presets verticais na 4.5.

## Modelos de IA (Fase 4.6)
- Domínio: `domain/models/catalog.py` (`ModelSpec`: arquivo só ASCII, URL HTTPS, tamanho, SHA-256, licença; `CATALOG`).
- Porta `ModelStore`. Implementação `infrastructure/models/store.py::FileModelStore` (só a biblioteca padrão: `urllib`, `hashlib`): download e instalação de arquivo conferidos antes do nome final, espaço livre, limpeza de `.part`, remoção. User-Agent genérico.
- Aplicação: `use_cases/models.py::ModelManager` (estado e origem: variável de ambiente → instalado pelo app → pasta de desenvolvimento; só o instalado pelo app é removível). No `AppContext` como `models`, com a fila `model_tasks`.
- Interface: `ui/models/` (`ModelsDialog` só exibe; `ModelsController` pede o consentimento, roda as tarefas e mostra erros). Janela não modal: o download segue com ela fechada e é cancelado ao sair do app.
- Testes de download contra um servidor HTTP local (127.0.0.1), sem internet.

## Legendas no projeto (Fase 4.8)
- Domínio `domain/captions/`: `Caption` e `CaptionWord` em milissegundos inteiros **da gravação** (como os keyframes, que também ficam no tempo da fonte), guardadas em `AceClipProject.captions` e em `ProjectState` (desfazer). `sorted_captions` recusa ids repetidos e sobreposição na mesma gravação.
- `build.py`: `captions_from_transcript` monta legendas curtas (até 32 caracteres e 3,5 s, quebrando em pausas de 0,7 s e no fim de frase) só com as palavras dentro dos trechos pedidos; `edit_text` mantém o tempo por palavra só se as palavras continuarem as mesmas; `retime` corta as palavras ao novo intervalo (ou as descarta).
- `placement.py::captions_on_timeline`: passa cada legenda pelos clipes da gravação (`Clip.frame_at`, também usado por `locate_in_timeline`), com a velocidade, cortando nas bordas; pedaços de menos de 0,3 s somem; vínculos vídeo/áudio contam uma vez. Será a entrada da queima na tela (4.9).
- Aplicação: `use_cases/captions.py` (`caption_requests`: gravações com áudio na timeline e os trechos usados, unidos; `CaptionGenerator`, que usa a transcrição dos destaques via `HighlightFinder.transcribe`). `Workspace.replace_captions/edit_caption_text/retime_caption/remove_caption`, cada um um passo de desfazer.
- Interface: aba **Legendas** (`ui/captions/`): `CaptionsPanel` só exibe; `CaptionsController` gera em segundo plano na mesma fila dos destaques (`analysis_tasks`: nunca duas transcrições ao mesmo tempo), pergunta antes de substituir, converte os tempos de tela para os da gravação pelo clipe onde a legenda aparece.
- Formato v5 (`schema_v5.py`, migração `_v4_to_v5`).
- Desempenho (medido com uma live de 6.800 s inteira na timeline, 3.000 legendas e 100 clipes): posicionar 40 ms e refazer a lista 40 ms por edição (busca binária por clipe e contas inteiras em `_Mapper`; a lista não é refeita se nada mudou); salvar e abrir ~0,1–0,2 s; arquivo de 2,1 MB.
- Legendas de trechos que saíram da timeline continuam no projeto (guardam texto da conversa): a aba avisa quantas são e oferece **Remover** (`Workspace.remove_captions`).
- Limitações: só os trechos que estavam na timeline ao gerar têm legenda (estender um corte depois mostra um trecho sem legenda até gerar de novo); com a live inteira na timeline, a conversa inteira vai para o `.aceclip`; clipes de música ou outro áudio na timeline também são transcritos; não há trilha de legendas desenhada na timeline, a lista da aba é a forma de ver e editar.
- A quebra de linha manual existe só em `caption.text` (as palavras com tempo não a guardam): a 4.9 monta as linhas pelo texto. Dois usos sobrepostos do mesmo trecho em trilhas diferentes mostram duas legendas ao mesmo tempo (o libass as empilha).

## Legendas na tela (Fase 4.9)
- Plano: `RenderPlan.captions` (`CaptionCue`/`CueWord`, quadros do plano), montado por `caption_cues` (aplicação) a partir de `captions_on_timeline`. `build_still_plan` corta as legendas para o quadro pedido (`CaptionCue.shifted`) e passa a gerar o quadro exato sempre que há legenda nele (também sobre a tela preta, para gravações só de áudio).
- Infraestrutura: `ffmpeg/captions_ass.py` escreve o ASS (estilo único: fonte Anton, branca com contorno preto, palavra falada em laranja dourado `#f2a81d`; tamanho 7,5% do lado menor; margem de baixo 8% da altura, ou 22% em vídeo em pé). Tempos em centésimos para baixo: cobre exatamente os quadros [início, fim) até 99 quadros/s. Texto do usuário sempre literal (`{`/`}` escapados; depois de `\` vai um U+2060 invisível, para `\N` digitado não quebrar a linha).
- `FFmpegRenderer`: com legendas, grava `legendas.ass` e copia a fonte para a pasta de trabalho e roda o FFmpeg nela (`cwd`), com `ass=filename=legendas.ass:fontsdir=fontes` no fim do grafo: nomes relativos evitam os escapes do `C:` dentro do grafo. O cache do quadro exato inclui o texto do ASS. Sem o filtro `ass` (verificado na abertura com `has_filter`) ou sem a fonte, a exportação com legendas falha com mensagem clara; sem legendas, nada muda.
- Fonte: `resources/subtitles/fonts/Anton-Regular.ttf` com `OFL.txt` (SIL Open Font License 1.1), achada por `core/bootstrap.py::fonts_folder` (`bundle_root()`: ao lado do código ou em `sys._MEIPASS`); `scripts/build.py` a inclui no build. O libass do FFmpeg 9.1 usa DirectWrite no Windows (sem varredura de fontes do fontconfig).
- Preview: pausado, o quadro exato traz a legenda gravada como na exportação. Tocando, `ui/preview/captions.py::LiveCaptions` acha a legenda do quadro (busca binária, refeita só quando timeline ou legendas mudam) e o painel a mostra numa faixa **abaixo** do vídeo: no Windows o `QVideoWidget` é uma janela nativa e nada desenhado por cima aparece (conferido: um rótulo comum some; um rótulo nativo apaga o vídeo). A faixa só ocupa espaço em projetos com legendas.
- Desempenho: `placed_captions` e `caption_cues` guardam o resultado do último estado (chave: identidade de timeline, legendas e taxa, trocadas a cada edição), e a aba, a faixa do preview, o quadro exato e a exportação usam o mesmo. Com uma live inteira (3.000 legendas, 100 clipes): cada passo do cursor pausado leva menos de 1 ms (eram 51 ms) e uma edição soma 50 a 72 ms de legendas.
- Medido: 20 s de 1080p a 30 quadros/s exportam em ~5,5 s com ou sem 10 legendas (deitado e em pé). Uma palavra de 32 letras sem espaço cabe no vídeo em pé (o libass não quebra dentro da palavra).
- Limitações: não há como exportar sem as legendas a não ser removendo-as; o executável com a fonte foi conferido na 4.11 e na 8.1. O estilo fixo virou escolha na 6.5 (abaixo).

## Estilo das legendas (Fase 6.5)
- Um estilo por projeto, escolhido pelo usuário: `domain/captions/style.py::CaptionStyle` (fonte, tamanho, posição, cor do texto, cor da palavra falada ou nenhuma, contorno/caixa/sombra, maiúsculas), validado no domínio. `AceClipProject.caption_style` (e `ProjectState`, para desfazer); `Workspace.set_caption_style` é um passo de desfazer. Formato v8.
- O padrão (`DEFAULT_CAPTION_STYLE`) é o visual da Fase 4; `tests/fixtures/captions/padrao_*.ass` garante que ele gera exatamente o ASS de antes.
- Plano: `RenderPlan.caption_style`, levado por `build_render_plan`, `build_still_plan` e `render_parts.part_plan` (uma parte sem o estilo trocaria de visual no meio do vídeo; há teste). `captions_ass.py` monta a linha `Style:` (tamanhos 6%/7,5%/9,5% do lado menor; em cima: margem de 8% da altura, ou 15% em vídeo em pé, abaixo da barra do topo das redes; caixa: `BorderStyle=3`, preta com 25% de transparência; sem fundo: sombra) e os destaques `\c`; maiúsculas são aplicadas antes do escape, então o texto continua literal.
- Fontes: Anton vem com o AceClip; Impact, Arial Black, Segoe UI Black e Bahnschrift são fontes do Windows usadas pelo nome (conferido: o libass do FFmpeg 9.1 acha todas pelo DirectWrite e desenha cada uma diferente da Anton e da fonte reserva). Não são copiadas nem distribuídas. Num Windows sem uma delas, o libass usaria uma fonte reserva sem avisar.
- Interface: botão **Estilo…** na aba Legendas abre `ui/captions/style_dialog.py::CaptionStyleDialog` (modelos prontos que só preenchem os campos; mexer num campo vira "Personalizado"; cores numa lista curta, e uma cor de fora da lista aparece como "Outra"). Nada muda sem "Aplicar".
- Limites: o preview tocando continua mostrando só o texto na faixa abaixo do vídeo, sem o estilo; o preview pausado e a exportação mostram o estilo. Fontes do usuário chegaram na 6.6 (abaixo).

## Fluxo Gameplay Clips (Fase 4.10)
- Encadeia o que o editor já faz; não há assistente separado. Regras em `use_cases/gameplay_clips.py`: projeto 1080×1920 com o nome da gravação (`project_name_for`), `recording_in` (acha a gravação importada pelo caminho), `clip_command` (`AddHighlights(fill=True)`: os destaques em ordem e, no mesmo passo de desfazer, os clipes de vídeo novos cobrem a tela pelo `cover_clips` do domínio, foco no centro), `clip_output` (`<gravação> - clipe.mp4` ao lado do original) e `unavailable_reason` (importação, análise ou exportação indisponível).
- Interface: cartão **Gameplay Clips** na tela inicial (desligado com o motivo; **Instalar modelo…** quando falta só o modelo). `ui/gameplay/flow.py::GameplayFlow`: escolher a gravação → `Workspace.new_project` (com a pergunta sobre alterações não salvas, sem o diálogo de projeto; taxa padrão das configurações) → `MainWindow.import_paths` → seleciona a mídia, abre a aba Destaques e começa a análise. O botão **Criar clipe com os marcados** (painel Destaques, em qualquer projeto) roda `clip_command` e o fluxo segue: legendas da fala (`CaptionsController.generate(on_finished=…)`, que agora diz se começou) e a janela de exportação com o nome sugerido. Cada passo confere se o projeto ainda é o mesmo.
- O fluxo termina na janela de exportação: o usuário escolhe onde salvar (ou cancela) e o clipe é gravado com legendas, em 9:16. Sem legendas novas (sem modelo, sem fala nos trechos, ou "não" a substituir as atuais), a aba Destaques avisa antes.
- Limitações: a taxa do projeto é a padrão das configurações (30 quadros/s), não a da gravação; criar um segundo clipe da mesma gravação pergunta se substitui as legendas (sim apaga as edições feitas nas do primeiro); "Criar clipe" são dois passos de desfazer (clipe e legendas).
- Medido na live de teste (114 min, local, nada versionado): análise 149 s na GPU, legendas instantâneas (transcrição em cache), exportação de 59 s de clipe 1080×1920 em 32 s.

## Mapa da música (Fase 5.2)
- `domain/music`: `BandLevels` (dB por quadro de 11,6 ms nos graves, médios, agudos e faixa inteira) → `onset_envelope` → `best_period`/`local_periods` (andamento global e por janelas de 8 s) → `track_beats` (programação dinâmica) → `beat_loudness` e sugestões (`drop_suggestions`, `downbeat_phase`). `analyze_levels` monta o `MusicMap` (BPM, batidas em ms, volume por batida, curva de andamento, sugestões).
- `application/ports/music_analysis.py` (`MusicAnalyzer`) e `use_cases/music.py` (`MusicAnalysis`, com disponibilidade e motivo).
- `infrastructure/ffmpeg/music.py` (`FFmpegMusicAnalyzer`): uma passada do FFmpeg na primeira faixa de áudio (`aformat` mono 22 050 Hz → `asetnsamples` 256 → `asplit` → filtros de faixa → `astats` → `ametadata` em arquivos, com a pasta temporária como pasta de trabalho), progresso pelo `-progress` (75% da barra; o resto é a parte em Python, que também consulta o cancelamento), cache em `cache/music`. Até 60 min de áudio (1 h medida em ~47 s).
- Interface: "Analisar música (andamento e batidas)" no menu de cada mídia da lista (`ui/music/controller.py`, fila geral de tarefas, uma análise por vez, com "Cancelar análise"); o resultado aparece na linha de status do painel ("~120 BPM · 406 batidas") e fica guardado por mídia para a 5.4. Drops e início do compasso não aparecem.

## Áudio extra no preview (Fase 5.3)
- `use_cases/preview.py::preview_sources_at`: com dois players, um quadro sem vídeo toca o áudio no segundo player e o do vídeo só pausa (sem trocar de arquivo): a música não muda de player nos buracos do vídeo nem depois dele. Com um player só, nada muda.
- `use_cases/preview.py::extra_audio_at`: além do som principal (o áudio vinculado ao vídeo mostrado, no player do vídeo; sem vídeo, o primeiro clipe de áudio), escolhe um clipe de trilha de áudio audível no quadro: primeiro um de outro arquivo (música embaixo do vídeo), senão outra faixa da mesma gravação (microfone). Silenciar a trilha do jogo deixa só a música.
- `ui/preview/audio_lane.py` (`AudioLane`): segundo `QtPreviewPlayer(video=False)` no mesmo relógio do controlador, mirando o instante exato (não só o quadro). Só é reposicionado quando o próprio trecho muda (cortes do vídeo não mexem nele) ou quando a mediana das últimas 5 diferenças passa de 80 ms, no máximo uma vez a cada 3 s (se o arquivo ainda abria no último reposicionamento, a primeira correção não espera). Falha ou arquivo ausente deixam só esse som de fora, sem aviso sobre a imagem.
- `commands/timeline.py::AddAudioAtCursor`: "Adicionar à timeline" de um arquivo só de áudio, com a timeline já com clipes, põe o áudio no cursor numa trilha de áudio livre nesse trecho e sem som de gravação com vídeo (ou numa trilha nova), em vez de ir para o fim. A escolha do comando é `add_media_command`, na aplicação.


## Batidas na timeline (Fase 5.4)
- `domain/music/correction.py` (`BeatCorrection`): correção do usuário por música, no projeto (formato v6). `corrected_beats` aplica deslocamento ou grade de andamento fixo (âncora absoluta, aritmética exata com `Fraction`); `half_beat`, `scaled_tempo` (×2, ÷2), `with_tempo` e `detected_tempo` montam as correções do diálogo.
- `use_cases/beats.py`: `beats_in_clip` leva as batidas (ms do arquivo) a quadros da timeline pelo corte, posição e velocidade de cada clipe (quadro mais próximo; só o trecho usado); `clip_beats` faz isso para cada clipe de áudio com mapa ou andamento fixo, por `clip_id`.
- Porta `MusicAnalyzer.cached`: lê só o cache, nunca roda o FFmpeg. `ui/music/beats.py` (`BeatsController`) traz do cache os mapas das mídias ao abrir o projeto (e das importadas depois), recalcula as batidas a cada mudança e abre "Ajustar batidas…" (menu da lista de mídia; `Workspace.set_beat_correction`, um passo de desfazer).
- `ui/timeline/beats_layer.py` (`BeatLayer`): desenha as batidas visíveis (marca na régua e linha fraca) e as oferece ao encaixe, sem as do clipe arrastado (a música não gruda nas próprias batidas). Batidas mais juntas que 4 px não são desenhadas; mais juntas que 16 px não entram no encaixe. Botão "Batidas" na barra da timeline liga e desliga as duas coisas.
- Nada disso entra no plano de exportação.

## Montagem nas batidas (Fase 5.6)
- `domain/music/montage.py`: `cut_points` (bordas dos cortes nas batidas, a cada N, juntando cortes com menos de `MIN_SHOT_FRAMES`) e `assign_shots` (que trecho de que clipe entra em cada corte: revezamento sem repetir o mesmo clipe seguido, usos espalhados pelo clipe, pontas evitadas; `seed` muda a ordem, para as variações da 5.7). Regra fixa, sem olhar o conteúdo.
- `use_cases/montage.py`: `plan_montage` pega o trecho da música na timeline e as batidas de `clip_beats` (com a correção, o corte e a velocidade) e devolve o comando já resolvido; erros como `MontageError` com mensagem pronta.
- `commands/montage.py` (`BuildMontage`): todos os cortes de uma vez, um passo de desfazer. Vídeo numa trilha livre acima de todo vídeo do trecho (índice maior desenha por cima); som em trilhas livres sem música; vídeo e som de cada corte vinculados; volume do som dos clipes; preencher a tela por `cover_clips`.
- `ui/music/montage.py` (`MontageController`) e `montage_dialog.py`: "Montar nas batidas…" no menu da lista de mídia; o diálogo só coleta o pedido.

## Fluxo Music Edits (Fase 5.8)
- Encadeia o que o editor já faz. Regras em `use_cases/music_edits.py`: nome do projeto a partir da música (`project_name_for`, com " - edit"), `media_at` (a mídia importada pelo caminho), `snap_excerpt` (o trecho escolhido encaixa nas batidas mais próximas, no mínimo 2 s; a música inteira por padrão) e `place_song` (`AddAudioAtCursor` com `source_in`, `duration` e `sound_only`: o trecho no quadro 0, só o som, mesmo de um .mp4).
- Interface: cartão **Music Edits** na tela inicial, com o formato (Vertical 9:16, padrão, ou Horizontal 16:9) e desligado com o motivo (sem importação, sem análise de música ou sem exportação). `ui/music/flow.py::MusicEditsFlow`: escolher a música → escolher os clipes (cancelar qualquer um não cria nada) → `Workspace.new_project` → importar → mapa do cache ou análise em background → diálogo da montagem com "Trecho da música" (aberto fora do retorno da tarefa) → trecho no quadro 0 → `MontageController.run` (a montagem fica lembrada para "Nova variação").
- Análise que falha, é cancelada ou é de outro projeto encerra a espera do fluxo (`MusicController.ended`): uma análise manual depois não abre o diálogo. Com outra análise em andamento, o fluxo espera ela terminar e então começa a da música. Mapa sem batidas: aviso antes do diálogo.
- O fluxo termina no editor, com o status apontando "Nova variação da montagem" e Exportar; não abre a exportação sozinho (falta o ajuste). Num projeto ainda não salvo, a exportação sugere a pasta das mídias, nunca com o nome de um original (e `ExportService.prepare` recusa gravar por cima de um).
- A janela não monta essas peças à mão: `ui/music/wiring.py::build_music_tools` cria batidas, montagem e o fluxo; `ui/gameplay/wiring.py::build_gameplay_tools` faz o mesmo com destaques, legendas e o fluxo Gameplay Clips (Fase 5.9).
- Limitações: dois passos de desfazer (música e montagem); a taxa do projeto é a padrão das configurações; o trecho é escolhido por tempo (mm:ss), sem ouvir dentro do diálogo.

## Biblioteca e efeitos sonoros (Fase 6.3)
- Aba **Biblioteca** à esquerda (ao lado de Mídia, Destaques e Legendas). Nada é gerado, importado ou posto sozinho: cada ação é um clique.
- Domínio: `domain/library` (`LibraryItem`, `Origin.ACECLIP`/`Origin.USER`, `LibraryKind.SOUND`; imagens e fontes entram nas etapas delas). `sounds.py` sintetiza os efeitos do AceClip em Python puro e determinístico (whoosh, impacto, subida, estalo): sem arquivos de terceiros nem licença.
- Aplicação: porta `LibraryStore`, caso de uso `LibraryUseCases` (`items`, `add`, `remove`, `missing`, `file_for`). Sons do usuário são **referenciados onde estão** (nada é copiado); tirar da lista nunca apaga o arquivo; um arquivo que saiu do lugar aparece como "arquivo não encontrado".
- Infraestrutura: `infrastructure/library/store.py::JsonLibraryStore` em `<dados>/library/`: `index.json` (gravação atômica; ilegível vira lista vazia com aviso no log) e `aceclip/<id>-v1.wav`, criado só no primeiro "Ouvir" ou "Pôr na timeline" (48 kHz estéreo; a versão no nome muda se a síntese mudar).
- Interface: `ui/library` (`LibraryPanel` só mostra e emite; `LibraryController`). "Pôr na timeline" importa o arquivo pelo caminho normal de importação (uma vez por projeto) e usa o mesmo "Adicionar à timeline" da mídia: som no cursor numa trilha livre, um passo de desfazer. Salvar, reabrir, mídia ausente, volume e exportação funcionam como para qualquer mídia; o projeto aponta para o arquivo (em outro computador, aparece como ausente). "Ouvir" toca o arquivo sozinho num `QMediaPlayer` próprio, fora do preview do projeto.
- Preview: toca no máximo dois sons (5.3). Sem vídeo, o som principal é o clipe de áudio mais longo; com vídeo, o segundo player prefere outro arquivo e, entre outros arquivos, o mais longo (`preview.py::main_audio_at`, `extra_audio_at`). Assim um efeito curto nunca tira a música do preview; ele só soa no preview onde não houver música junto. Na exportação, todos os sons são mixados.

## Sobreposições, imagens e fontes do usuário (Fase 6.6)
- Domínio: `domain/overlays/` (`Overlay`: imagem ou texto, quadros [início, fim) da timeline, um dos 9 pontos da tela, tamanho em % do lado menor, opacidade; texto com fonte pelo nome ou arquivo do usuário e cor). `AceClipProject.overlays` é uma lista na ordem de empilhamento (a última por cima), parte do `ProjectState` (desfazer). As sobreposições não acompanham os clipes quando eles mudam de lugar; como os marcadores, travam a taxa de quadros do projeto. `edits.py` tem as mudanças de lista e a janela padrão (do cursor até o fim do vídeo; no fim, 5 s).
- Nada é posto sozinho (regra do usuário): cada imagem ou texto entra pela aba **Sobreposições** (botões Imagem…/Texto…, janela com "Aplicar") ou pela Biblioteca (Imagens → "Pôr por cima do vídeo"). `Workspace.set_overlays(label, lista)` é um passo de desfazer.
- Plano: `RenderPlan.overlays` (`OverlayCue`), levado por `build_render_plan` (cortado no fim do vídeo), `build_still_plan` (o quadro pausado com uma sobreposição passa a usar a imagem exata) e `render_parts.part_plan` (no tempo da parte). `split_video` conta cada imagem que aparece na parte como uma entrada a mais (o teto de memória medido na 5.5 continua valendo).
- Grafo (`ffmpeg/overlay_graph.py`): cada imagem é uma entrada `image2` (`-pattern_type none`: um `%` no nome não vira sequência; `-loop 1` na taxa do projeto), `format=rgba`, escala pela altura e `colorchannelmixer` para a opacidade, e o filtro `overlay` com `enable=between(n,início,fim-1)`: por número de quadro, sem contas em segundos. Imagens ficam abaixo dos textos e das legendas (o `ass` continua sendo o último filtro). Textos por cima vão no mesmo ASS das legendas, um estilo por texto (`Sobre0`, `Sobre1`…), com o escape de sempre (texto literal) e preso no ponto com `\pos`: sem isso, o libass afastava a legenda de um texto que cruzasse com ela (conferido em exportação real; há teste). `tests/fixtures/graphs/` garante que planos sem sobreposições geram exatamente o grafo de antes.
- Fontes do usuário: `infrastructure/fonts/names.py` lê a família da tabela `name` do arquivo (nameID 1; Windows UTF-16 primeiro). Conferido: uma cópia da Anton com outro nome de arquivo, na pasta `fontsdir`, desenha igual à Anton do AceClip. Na exportação, as fontes usadas são copiadas para a pasta de trabalho (`fontes/usuarioN.ttf`). `CaptionStyle.font_path` permite fonte do usuário nas legendas.
- Arquivos que sumiram: `check_user_files` recusa a exportação e o quadro pausado antes de começar, com o nome do arquivo; nunca troca por outra imagem ou fonte em silêncio. A chave do cache do quadro pausado inclui tamanho e data das imagens e fontes.
- Biblioteca: `LibraryKind` ganhou `IMAGE` e `FONT`; a aba tem o seletor Sons/Imagens/Fontes. Os arquivos ficam onde estão (só o caminho é guardado). Fontes entram com o nome da família; um arquivo que não é fonte é recusado com o motivo.
- Limites: o preview tocando não mostra as sobreposições (o vídeo nativo fica por cima de qualquer desenho; o pausado e a exportação mostram), e cada quadro pausado sob uma sobreposição é gerado pelo FFmpeg (andar pelo vídeo com um logo do início ao fim fica mais lento). Um logo posto "até o fim" termina onde o vídeo terminava naquela hora. Pesos diferentes da mesma família de fonte aparecem com o mesmo nome. GIF animado não é aceito. Não há arrastar a imagem no preview nem animação de entrada. Uma imagem corrompida com extensão certa só falha na hora de gerar (mensagem do FFmpeg).

## Evitar telas escuras na montagem (Fase 6.2)
- Só quando o usuário marca **"Evitar telas escuras (e, quando der, menus e telas paradas)"** no diálogo da montagem (desmarcada por padrão; também no fluxo Music Edits). Nada é lido ao importar.
- Domínio: `domain/footage` (`footage_map`: brilho < 12 por 1 s ou mais vira trecho escuro, com 0,5 s de folga; variação < 1 por 2 s vira trecho parado; regras medidas na 6.1). `domain/music/montage.py`: `good_pieces` tira os trechos evitados de cada clipe e `assign_shots(..., avoid=)` espalha os usos pelo que sobra, cada trecho inteiro num pedaço bom; cada clipe continua com uma vez só no revezamento, por mais buracos que tenha.
- Aplicação: `MontageRequest.avoid_bad`; `plan_montage(..., footage=)` evita escuros sempre e parados só nos clipes em que sobra espaço (um clipe que ficaria de fora ou apertado volta a evitar só os escuros: jogos de câmera fixa parecem parados). `MontagePlan.dark_avoided` e `still_avoided` vão para a linha de status. Porta `FootageAnalyzer`, caso de uso `FootageAnalysis`.
- Infraestrutura: `ffmpeg/footage.py::FFmpegFootageAnalyzer` (`-skip_frame noref`, `fps=2,scale=64:36:flags=area,format=gray,signalstats,metadata=print`, saída num arquivo relativo à pasta de trabalho), cache em `cache/footage` por versão, caminho, tamanho, data e faixa de vídeo.
- Interface: `MontageController` lê os clipes sem mapa (o cache entra direto) numa fila própria (`footage_tasks`, um por vez, para não atrasar importação, música nem transcrição), com progresso por clipe e o botão de cancelar da lista de mídia; cancelar não monta nada, e os clipes já lidos ficam no cache. A montagem vem depois da leitura; o fluxo Music Edits espera por ela (`run(request, then)`). "Nova variação" usa os mapas já lidos.

## Pré-carregamento do preview (Fase 5.7b)
- `ui/preview/video_lane.py` (`VideoLane`): dois `QtPreviewPlayer` de vídeo empilhados (`QStackedLayout`, todos visíveis, o ativo por cima). Para o controlador é um `PreviewPlayer` comum (vale o ativo), com `preload` (abre o próximo trecho na reserva, parado no quadro certo, sem som, com a faixa e a velocidade dele) e `take` (troca os players se a reserva estiver pronta naquele arquivo e posição, até 50 ms de diferença).
- `PreviewController`: tocando, calcula o próximo corte (`next_boundary`) e o trecho dele, pré-carrega a reserva (também num corte dentro do mesmo arquivo, que pede uma busca; não quando o trecho só continua o atual) e marca um timer preciso para o quadro do corte, em vez de esperar o tique de 30 ms. No corte, `take`; se a reserva não estiver pronta, abre no player ativo como antes. Pausar, mover o cursor, mudar a timeline ou fechar descarta a reserva; o relógio não volta para antes de um corte já trocado.
- Erro na reserva não cobre o trecho atual com o aviso: só a descarta (o arquivo será aberto no ativo no corte, e aí o aviso vale para ele).
- Medido no controlador real, 24 cortes de meio segundo em posições distintas: atraso da imagem no corte de 178 para 13 ms (mediana; pior caso de 372 para 42 ms) em sintético 1080p60, e de 219 para 25 ms (pior caso de 369 para 47 ms) nas gravações reais. Numa janela real do Windows, a cor na tela troca direto no corte; com um player só, aparecia ~100 ms de preto em cada corte. Os testes rodam sem tela (offscreen) e conferem o quadro do player que está por cima na pilha. Preparar a reserva leva ~145 ms (pior caso 225 ms), então cabe em cortes de 0,4 s. Memória: ~190 MB a mais de conjunto de trabalho (389 → 578 MB) com dois decodificadores de 1080p.
- Limitações: a reserva é preparada logo depois do corte anterior; uma borda que não muda a imagem (ex.: início ou fim de uma música) atrasa esse preparo, e depois de um vazio na timeline o primeiro clipe ainda abre do zero. Montagens não caem em nenhum dos casos.
- Continuam fora do preview tocando: zoom, enquadramento, cor animada e transições (só pausado e na exportação). O quadro pausado de cada tipo de transição é conferido contra a exportação.

## Estilos e variações (Fase 5.7)
- `domain/music/styles.py`: três estilos fixos (`MontageStyle`): cortes secos, pulso e impacto. `pulse` dá ao zoom de um corte um pico de +8% em cada batida, de volta em 6 quadros (keyframes no tempo do arquivo, sempre em ordem: o retorno encurta quando a batida seguinte vem logo; "hold" entre os pulsos). `strong_cuts` escolhe os cortes nas 25% batidas mais altas do trecho da música na timeline (volume medido de cada batida; numa música aparada para um Short, o trecho mais alto pode estar fora), no máximo um a cada 3 cortes. `fade_fits` só aceita o fade de 6 quadros se couber nos dois cortes e houver sobra do arquivo além de cada borda (as mesmas regras da timeline), então um corte sem sobra fica seco em vez de recusar a montagem.
- `use_cases/montage.py`: `beat_loudness` leva o volume de cada batida ao quadro dela na timeline (com o deslocamento do usuário); com andamento fixo não há volume medido e o impacto fica sem fades (o aviso diz isso). O pulso usa o zoom depois do "preencher a tela", como base.
- Variação: `ReplaceMontage` tira os clipes da montagem anterior e monta de novo com outra `seed`, num passo de desfazer ("nova variação"). A `seed` embaralha a ordem dos clipes, desloca cada trecho dentro do espaço dele e troca quem fica com qual trecho; se ainda assim saírem os mesmos trechos, `plan_montage` tenta as seeds seguintes. Só a montagem da mesma música é trocada. O controlador lembra, na sessão, os clipes que cada montagem pôs na timeline; vale a mais recente que ainda está inteira (desfazer uma variação traz a anterior de volta). Montar de novo pelo diálogo também troca a montagem inteira. Se o usuário apagou ou dividiu um clipe dela, "Nova variação da montagem" fica desabilitada e uma montagem nova vai por cima.
- Exportação medida com 400 cortes em 1080p (3:20): cortes secos 233 s, pulso 224 s, impacto 260 s. O grafo vai por arquivo (`-/filter_complex`), então os keyframes não pesam na linha de comando.

## Regras
Timeline independente da UI. Preview separado da renderização final. Render em processo/tarefa de background. Toda tarefa longa deve ter progresso, cancelamento e logs. Salvar projeto atomicamente. Validar codecs e encoders disponíveis em vez de confiar apenas no modelo da GPU.

## Sobras de execuções interrompidas (Fase 7.1)
- `infrastructure/filesystem/leftovers.py`. A exportação anota a pasta de trabalho (`.aceclip-render-*`) e o temporário (`.{nome}.{32 hex}.tmp.mp4`), com o número do processo, em `<dados>/exportacoes_em_andamento.json` antes de começar e tira a anotação no fim (também com erro ou cancelamento). Falhar ao anotar nunca impede a exportação.
- Ao abrir, `core/application.start_leftover_cleanup` roda `clean_leftovers` em background (um caminho anotado pode estar num disco lento ou desconectado): apaga só o que está anotado, com o nome exato desses padrões e de um processo que já acabou. Nada é procurado nas pastas do usuário; uma pasta parecida que não foi anotada fica. Uma anotação de processo vivo (outro AceClip exportando) fica; um número de processo reaproveitado pelo Windows (processo criado depois da anotação) conta como acabado. O registro é um só no app (`AppContext.render_journal`), e a limpeza tira só as anotações que tratou: uma exportação que começa durante ela continua anotada. Sobras de antes da 7.1 não foram anotadas e não são achadas.
- Temporários do sistema (`%TEMP%\aceclip-*`) e do cache (`.*.tmp.*`) só saem com mais de um dia: o app não tem trava de instância única, e outro AceClip aberto não perde nada.

## Cache: limite e limpeza (Fase 7.3)
- Porta `application/ports/cache_store.py::CacheStore` (`usage`, `clear`, `trim`; `CacheUsage` em `domain/cache.py`), implementada por `infrastructure/filesystem/cache_store.py::FileCacheStore` (`AppContext.cache`).
- Dois grupos pelo custo de refazer (medido na 7.1): **rápido**, `thumbnails`, `waveforms` e `preview_frames` (segundos); **demorado**, `transcripts`, `analysis`, `footage` e `music` (minutos na placa, mais de 1 h sem ela; as transcrições guardam o texto das falas). Os modelos de IA ficam na pasta de dados e nunca são tocados.
- Limite fixo de 1 GB só para o grupo rápido, sem preferência: na abertura, junto com a limpeza de sobras e em background, os arquivos mais antigos (data de gravação) saem até ficar abaixo. Pelos números da 7.1 (live de 114 min: ~1 MB de miniaturas e onda; quadros do preview já limitados a 100) é uma rede de segurança que quase nunca age.
- Arquivo › Limpar cache…: mede em background, mostra os tamanhos dos dois grupos e oferece “Só o que refaz rápido” ou “Tudo”; apaga em background e diz na barra de status quanto liberou. Gravações, projetos e exportações não ficam no cache.
- Só arquivos saem: as pastas ficam (quem grava cria o temporário dentro delas), arquivos `.*` em andamento ficam e um arquivo aberto é pulado. Limpar com o app aberto não quebra nada: os seis leitores tratam um arquivo que sumiu como “refazer” e a interface guarda na memória as imagens já carregadas (preview, tiras da timeline, miniaturas da lista; o que sai da memória é pedido de novo ao provedor), conferidos no código; `tests/integration/test_cache_real.py` confere que tudo é refeito depois de limpar. Resta uma corrida pequena: limpar no exato instante em que uma miniatura fica pronta pode deixá-la em branco até ser pedida de novo.

## Recuperação depois de uma queda (Fase 7.4)
- Porta `application/ports/recovery_store.py::RecoveryStore`, implementada por `infrastructure/project_files/recovery.py::FileRecoveryStore` (`AppContext.recovery`); tipos em `domain/recovery.py`; regras em `application/use_cases/recovery.py::AutoRecovery`; relógio e pergunta em `ui/recovery_controller.py`.
- Cópia em `<dados>/recuperacao/<processo>-<aleatório>.aceclip` mais um `.json` (processo, início, nome, arquivo original, versão de formato que pede backup, horário), gravados atomicamente. Uma por sessão (não há trava de instância única). Nunca ao lado do `.aceclip` do usuário; a limpeza de sobras e o Limpar cache não tocam nessa pasta.
- A cada 60 s (fixo, sem preferência), se o projeto aberto tem alterações não salvas e mudou desde a última cópia: gera o arquivo na thread da interface (~0,1 s num projeto de 300 clipes e 2.000 legendas) e grava em background. Um ouvinte do `Workspace` apaga a cópia quando não há nada por salvar (salvou, desfez até o salvo, fechou, descartou), e a saída normal também. Um contador impede que uma cópia feita antes de um descarte seja gravada depois dele.
- Ao abrir, em background, as cópias de AceClips que não estão mais rodando (o número do processo e o horário de início, como na 7.1) são oferecidas, a mais nova primeiro: Recuperar, Descartar a cópia ou Agora não (fica para a próxima). Recuperar abre como não salvo, com o arquivo original como destino do Salvar e a versão de formato antigo preservada (o backup `.vN-backup` continua sendo feito no primeiro salvamento); a cópia desta sessão é gravada antes de a antiga sair. Caminhos relativos de mídia são gravados e lidos em relação ao original, nunca em relação à pasta de recuperação (teste com isca). Se o original foi salvo depois da cópia, a pergunta avisa que recuperar traz uma versão mais antiga e o botão padrão passa a ser Agora não. Uma gravação que falha é tentada de novo no minuto seguinte, mesmo sem nova alteração. Uma cópia ilegível fica onde está (registrada no log).
- Conferido com uma queda de verdade (`tests/integration/test_recovery_crash_real.py`): um processo edita um projeto salvo, faz a cópia e morre com `os._exit`; a recuperação devolve a alteração como não salva e a pasta do projeto fica intacta.
- Limitações: o histórico de desfazer não volta; perde-se até um minuto de trabalho; a cópia guarda o texto das legendas na pasta de dados do app; depois de recuperar uma, as outras ficam para a próxima abertura.

## Abrir e salvar sem travar a janela (Fase 7.5)
- `ui/project_io.py::ProjectIo` (Arquivo › Abrir, Salvar, Salvar como, a tela inicial e os recentes): escolher o arquivo, gerar os bytes do projeto (`ProjectStore.encode`, ~0,1 s num projeto de 300 clipes e 2.000 legendas) e trocar o documento ficam na thread da interface; ler, gravar (`ProjectStore.write`, atômico) e o backup de formato antigo rodam em background (`Workspace.choose_open/load/finish_open` e `choose_save/write_save/finish_save`, sobre `ProjectUseCases.load/adopt` e `prepare_save/write_save/finish_save`).
- Um de cada vez: enquanto abre ou salva, a barra de status diz “Abrindo…”/“Salvando o projeto…” e Novo, Abrir, Salvar, Salvar como, Fechar, Formato e Exportar ficam desligados. Só o conteúdo que foi gravado conta como salvo (`mark_saved(state)`): uma edição feita durante o salvamento continua por salvar. Uma abertura atropelada por outro projeto (ex.: recuperação) é ignorada; se o projeto atual foi editado enquanto o outro era lido, a pergunta de salvar volta antes de trocar (Cancelar mantém o atual com a edição). Tudo que libera o projeto (fechar, trocar, criar pelos fluxos, recuperar) espera antes um salvamento em andamento terminar e ser marcado como salvo (`Workspace.before_release`, ligado a `ProjectIo.wait`), para nunca haver dois salvamentos no mesmo arquivo.
- Ficam síncronos e podem travar num disco de rede parado: o Salvar escolhido na pergunta antes de trocar ou fechar um projeto, os fluxos que criam projetos (gameplay, música) e `Workspace.open_project/save` usados por eles. A lista de sobreposições confere na thread da interface se cada imagem existe (imagem num disco de rede parado trava ali).
- Não dá para cancelar uma abertura travada: o Windows não interrompe a espera (~21 s num servidor que não responde); ao fechar, o app espera o limite de encerramento das tarefas.
- Medido: abrir um projeto local com mídia num caminho de rede morto 0,0 s (o decodificador só toca o disco quando o projeto e a mídia estão na mesma unidade e o caminho gravado sumiu); abrir um projeto que está num caminho de rede morto 21 s; o player do preview com uma mídia num endereço de rede nunca tocado volta na hora e a janela continua respondendo (o aviso de mídia inválida chega depois de 21 s).

## Executável (Fase 8.1)
- `scripts/build.py` (chamado por `scripts/build.ps1`): PyInstaller em pasta única (`dist\AceClip\AceClip.exe` + `_internal\`; as DLLs do Qt continuam substituíveis), `--windowed`, ícone `resources/icons/aceclip.ico` (desenho próprio, gerado por `scripts/make_icon.py`) e recurso de versão do Windows lido do `pyproject.toml`. Copia `ffmpeg.exe` e `ffprobe.exe` do FFmpeg que o app acharia (`ACECLIP_FFMPEG_DIR` ou PATH) para `dist\AceClip\ffmpeg\`, recusando build nonfree ou sem os filtros `whisper` e `ass`. Apaga `build\` no fim. Leva ~50 s; a pasta tem ~585 MB, dos quais ~440 MB são o FFmpeg (build estática do Gyan) e ~140 MB o Python e o Qt.
- `core/application.py::project_from_command_line`: o primeiro argumento terminado em `.aceclip` (o Windows passa o arquivo ao abrir com dois cliques) é aberto em background depois de a janela aparecer; a oferta de recuperação vem em seguida (se o usuário recuperar uma cópia antes de o arquivo terminar de abrir, a cópia vence e o arquivo é ignorado).
- O aviso do PyInstaller sobre o `tzdata` é inofensivo: o AceClip não usa `zoneinfo`.
- O ícone da janela vem de `core/application.py::app_icon_path` (`bundle_root()`).
- `tests/integration/test_frozen_app_real.py` abre o `AceClip.exe` gerado com um PATH sem FFmpeg e uma pasta de dados isolada e confere no log que ele usou o FFmpeg da própria pasta e abriu o projeto passado; é pulado quando o executável não foi gerado.

## Licenças no executável (Fase 8.2)
- `resources/licenses/`: `AVISOS_DE_TERCEIROS.txt` (escrito à mão: FFmpeg, Qt/PySide6 com o FFmpeg LGPL do Qt Multimedia, Python, bibliotecas Python, PyInstaller, Anton, modelo não incluído, efeitos e ícone próprios) e os textos `GPL-3.0.txt` (do pacote do FFmpeg) e `LGPL-3.0.txt` (texto da FSF).
- `scripts/bundle_licenses.py::collect` (chamado por `scripts/build.py`) monta `dist\AceClip\licenses\`: copia esses arquivos, o `LICENSE` do AceClip, a licença do Python, as licenças dos pacotes de que o AceClip depende para rodar (seguindo `Requires-Dist`, sem os extras de dev) e o README do build do FFmpeg (lista das bibliotecas), e acrescenta aos avisos as versões do build com o link do commit do código-fonte do FFmpeg.
- `core/bootstrap.py::licenses_folder` (ao lado do `AceClip.exe`, ou `resources/licenses` no código-fonte) chega à janela por `create_main_window`; Ajuda › Sobre o AceClip… (`ui/dialogs/about_dialog.py`) mostra versão, licença e o botão Abrir licenças.
- A versão tem uma fonte só: `app/__init__.py::__version__` (o `pyproject.toml` a lê com `dynamic`; o build e o recurso de versão também).
- Testes: todo pacote que vai junto aparece nos avisos; todo arquivo citado nos avisos existe depois do `collect`; o executável gerado tem a pasta `licenses\`.

## Instalador (Fase 8.3)
- `installer/aceclip.iss` (só ASCII; os textos vêm do `BrazilianPortuguese.isl`), compilado por `scripts/build_installer.py`. Comportamento e comandos em `INSTALLATION.md`.
- `core/running.py::running_mark` mantém o mutex `AceClipEmExecucao` durante `run()`; o `AppMutex` do instalador usa o mesmo nome (há teste). Não é trava de instância única: uma segunda janela continua abrindo.

## Atalhos de edição no editor inteiro (Fase 9.1)
- `ui/editing_actions.py::EditingActions`: ações Dividir (S, Ctrl+B) e Play/Pause (Espaço) com atalho da janela, ligadas só com projeto aberto. Campos de texto e número recebem as teclas antes (`ShortcutOverride` do Qt). Um botão com foco pelo teclado continua sendo acionado pelo Espaço; depois de um clique do mouse, o foco vai para a timeline. As outras teclas (M, Del, setas, Home, End) ainda pedem a timeline em foco.
