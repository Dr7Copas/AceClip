# Decisões

## Produto e plataforma
- Nome oficial único: AceClip.
- Desktop Windows 10/11 x64.
- Python + PySide6 como base inicial.
- FFmpeg como base de mídia/renderização.
- IA modular e opcional, priorizando execução local.
- Detecção de GPU NVIDIA/AMD/Intel com fallback CPU.
- Projetos não destrutivos `.aceclip`.
- Repositório GitHub inicialmente privado.
- **Licença do código: proprietária** (2026-12-05). Ver `LICENSE`; `pyproject.toml` usa `LicenseRef-Proprietary` e o classificador `Private :: Do Not Upload`. Componentes de terceiros mantêm suas licenças.

## Arquitetura
- **Domínio em dataclasses puras** (2026-12-05): `app/domain` usa só a biblioteca padrão. Validação e serialização do `.aceclip` ficam na infraestrutura (pydantic permitido lá). Migração concluída na Etapa 1.1; o teste de arquitetura não tem mais exceções.
- **Taxa de quadros como fração exata** e **resolução com dimensões pares** (2026-12-05): evita desvio de timecode com `float` e incompatibilidade com H.264/HEVC yuv420. Detalhes em `PROJECT_FORMAT.md`.
- **Campos sem modelo definido foram removidos** (2026-12-05): `media`, `tracks` e `markers` eram `list[dict]` sem estrutura; voltam tipados na Fase 2.
- **Regras de dependência entre camadas** são verificadas por `tests/unit/test_architecture.py` (detalhes em `ARCHITECTURE.md`).
- **`app/modules`** são áreas por funcionalidade (Gameplay Clips, Music Edits...). Podem usar `domain`, `application` e `ui`, mas não `infrastructure` nem `core`; serviços concretos chegam por injeção a partir de `core/bootstrap.py`.
- Imports sempre absolutos (`from app...`).

- **Preferências como tipos do domínio** (2026-12-11, Etapa 1.6): `AppSettings` e `RecentProjects` ficam em `app/domain/preferences/` (só biblioteca padrão), porque a infraestrutura não pode importar a aplicação e precisa construí-los ao ler os arquivos. O esquema pydantic fica na infraestrutura.
- **Só preferências com consumidor real**: cada configuração nova exige quem a use e nova versão de `settings.json`. Hoje: taxa de quadros e resolução padrão de novos projetos e limite de projetos recentes.
- **Erros de gravação de preferências como `OSError`**: a porta declara que `save_*` levanta `OSError`; `PreferencesWriteError` é subclasse. Assim a aplicação não importa a infraestrutura (diferente da exceção documentada em `projects.py`).

- **Modelo de tempo** (2026-12-14, Etapa 2.1): posições e durações na timeline em **quadros inteiros** do projeto; pontos dentro de um arquivo de mídia em **segundos exatos (`Fraction`)**. `float` é recusado. Conversões em `app/domain/timing.py`, com arredondamento explícito. Consequência para a 2.3/2.4: a taxa de quadros do projeto não poderá mudar quando houver clipes.
- **Mídia por referência** (2026-12-14, Etapa 2.1): `MediaSource` guarda caminho, metadados e uma identificação barata (tamanho + data de modificação, não é hash). Várias faixas de áudio são preservadas, porque gravações podem ter jogo e microfone separados.

- **Taxa variável detectada por metadados** (2026-12-14, Etapa 2.2): comparar a taxa nominal com a média, sem ler todos os quadros (gravações longas). Conferido contra gravação real com taxa variável e outra constante. A rotação segue o sinal do ffprobe (anti-horário); o render (2.9) deve respeitar isso.

- **Timeline imutável no projeto** (2026-12-14, Etapa 2.3): o projeto é dono da mídia e da timeline; cada edição produz uma nova `Timeline`, o que simplifica o desfazer futuro.
- **Vídeo e áudio vinculados** (2026-12-14): clipes da mesma gravação compartilham `link_id` e são movidos, aparados, divididos e apagados juntos. Sem comando de desvincular por enquanto.
- **Empilhamento:** entre as trilhas **de vídeo**, a que vem depois em `timeline.tracks` é desenhada por cima (as de áudio não contam); o render (2.9) deve seguir isso.
- **O formato v2 (2.4) precisa guardar pelo menos**, por mídia: duração, índice da faixa de vídeo e das faixas de áudio, para validar a timeline com o arquivo ausente.

- **Formato v2** (2026-12-14, Etapa 2.4): grava os metadados completos da mídia, para abrir e validar sem o arquivo nem o ffprobe. Caminho absoluto e relativo, mais tamanho e data, para religar.
- **Atenção para o render (2.9):** o limite de um clipe usa a duração do arquivo, que pode passar um pouco do fim da faixa de vídeo (12 ms numa gravação real). O render deve repetir o último quadro se o vídeo acabar antes.

- **Importação não duplica** (2026-12-14, Etapa 2.5): o mesmo caminho entra uma vez no projeto. Sem FFmpeg o app abre e desabilita só a importação.
- **`modified_at` estritamente crescente** (2026-12-14): o relógio do Windows pode repetir o valor em alterações seguidas; a alteração precisa continuar contando como não salva.

- **Executor de processos cancelável** (2026-12-14, Etapa 2.6): usado por `ffprobe` e miniaturas, e base da exportação; fechar o app não espera um processo travado.

- **Preview guiado por relógio próprio** (2026-12-14, Etapa 2.8): o cursor nunca é derivado da posição do player. O preview é aproximado e toca uma faixa de áudio (duas desde a 5.3); a mistura é só na exportação (2.9).
- **Licença:** o Qt Multimedia distribui o próprio FFmpeg (`avcodec-63.dll` etc.); entra na decisão de licença antes da distribuição (Fase 8).

- **Exportação só pela CPU na primeira versão** (2026-12-14, Etapa 2.9): `libx264` CRF 20 e AAC 192k, após teste real do codificador; NVENC/AMF/QSV ficam para a Fase 7.

- **Abrir/salvar continuam na thread da interface até a Fase 7** (2026-12-14, fechamento da Fase 2): os arquivos são pequenos e o caso lento (caminho de mídia em rede desconectada) exige tratar cancelamento e estado intermediário do projeto, que entra junto com autosave e recuperação.
- **FFmpeg 7 ou mais novo** e teste real de codificação na abertura: sem passar, só a exportação é desabilitada, com o motivo.

- **Identidade visual** (2026-12-14, Etapa 3.1): cinza escuro e laranja dourado; referências de outros editores só como inspiração de organização, sem copiar ícones, nomes ou marcas.
- **Fase 3, escolhas aprovadas:** velocidade constante (sem rampas); três transições (esmaecer, limpar, deslizar); sem imagem sobre imagem; textos ficam para a Fase 4; preview mostra cor e transições só no quadro pausado, renderizado pelo FFmpeg; formato v3 definido de uma vez (3.4).

- **Desfazer por estados, não por comandos inversos** (2026-12-14, Etapa 3.2): guardar o estado anterior (imutável) é simples, vale para qualquer comando novo e não pode divergir da regra original.

- **Encaixe não é gravado nas configurações** (2026-12-14, Etapa 3.3): `settings.json` v1 recusa campos desconhecidos; guardar a opção exigiria uma versão nova com migração.

- **Formato v3 definido de uma vez** (2026-12-14, Etapa 3.4): transições usam a sobra do arquivo (sem sobrepor clipes); keyframes em tempo do arquivo de origem; valores inteiros nas unidades da interface; exportação recusa o que ainda não aplica.

- **Preview não mostra tudo o que exporta** (2026-12-14, Etapa 3.5): o player do Qt não passa de 100% de volume e não escurece a imagem; a exportação é a referência.

- **Mudar a velocidade mantém o trecho** (2026-12-14, Etapa 3.6): o que muda é a duração na timeline; o material usado só diminui se o clipe bater no vizinho.

- **Quadro exato só com o vídeo pausado** (2026-12-14, Etapa 3.7): o player do Qt não aplica cor; gerar o quadro pelo grafo da exportação garante que o que se vê é o que sai.
- **`eq` entra na decisão de licença do FFmpeg** (Fase 8): é um filtro GPL, como o `libx264`. No fechamento da Fase 3 (2026-12-19) a exportação depende dos dois; trocar por uma build LGPL exige substituir ambos.

- **Transição só entre os clipes visíveis e sem áudio cruzado** (2026-12-19, Etapa 3.8): se uma trilha de cima cobre o corte, ele fica seco; o som corta seco, porque a transição é só de imagem no formato.

- **Keyframes avaliados por uma regra só** (2026-12-19, Etapa 3.9): `value_at` no domínio; a exportação gera a expressão equivalente em vez de amostrar valores.

- **Níveis de áudio em decibéis, retificados antes de reamostrar, numa fila própria** (2026-12-19, Etapa 3.10): em escala linear, voz e jogo ficavam quase invisíveis; reamostrar sem retificar apagava sons acima de ~1 kHz; a fila separada evita atrasar miniaturas e o quadro exato do preview.

- **Transcrição pelo filtro `whisper` do FFmpeg, na placa de vídeo, sem o VAD embutido** (2026-12-19, Etapa 4.1): roda num subprocesso cancelável como o resto, sem dependências Python novas; ~50× o tempo real na RTX 5060 e ~1,5× no processador (alternativa automática). O VAD embutido deixou tudo 30–100× mais lento. Na 4.7 a causa da piora em trechos longos foi achada na janela fixa do filtro, não em contexto entre blocos: ver “Transcrição em trechos cortados nos pontos baixos do som”.
- **Análise de vídeo só pelos quadros-chave** (2026-12-19, Etapa 4.1): 82 s para uma live de 100 min contra ~5–8 min decodificando tudo, com os mesmos cortes de cena (até 2 s de atraso, suficiente para sugerir destaques). O intervalo varia por gravação (live: 2 s; gravações NVIDIA: 3 a 5 s): a 4.2 lê o intervalo e, se passar de ~5 s, amostra a uma taxa fixa.

- **Destaques medidos contra o nível alto habitual** (2026-12-19, Etapa 4.2): a referência é o percentil 75 do minuto ao redor, não a mediana. Numa live com pausas de fala, a mediana gerava 79 sugestões em 100 min, com o som normal do jogo virando destaque; com o percentil 75 foram 42. A nota é relativa à gravação para não empatar no topo.
- **Medições de análise em `float`** (2026-12-19, Etapa 4.2): exceção ao modelo de tempo — volume em dB e instantes medidos ficam em `float` dentro de `domain/highlights`; as sugestões (`Highlight`) saem em segundos `Fraction` (décimos), que é o que vira marcador ou clipe.
- **Análise nas camadas comuns, não em `app/modules/gameplay_clips`** (2026-12-19, Etapa 4.2): medir e pontuar servem a outros modos (Music Edits, editor manual); o módulo fica para o fluxo guiado da 4.10.
- **Aceitar destaque: clipe no fim da timeline ou marcador** (2026-12-19, Etapa 4.3): a sugestão está no tempo da gravação e o marcador, no tempo da timeline; por isso o marcador só existe quando o trecho já está na timeline (por exemplo, a live inteira colocada nela). As sugestões não são salvas no projeto: refazer custa 0,02 s pelo cache da análise.
- **Destaques pela fala, não pelo volume** (2026-12-20, Etapa 4.3b): numa segunda live (114 min), o volume não acertou nenhum dos 12 trechos marcados pelo usuário; as reações ditas em voz alta, lidas na transcrição, foram o melhor sinal medido. O painel mostra até 40 candidatos para revisar, não certezas. Peso por raridade na própria gravação, para os bordões não dominarem.
- **Detector de risada adiado** (2026-12-20): o YAMNet (Apache 2.0, ONNX) achou a risada de um trecho, mas não a do principal clipe da live — com supressão, a risada dos amigos fica abafada — e não melhorou o resultado das reações. Não entrou no app (evita onnxruntime e um segundo modelo); vale reavaliar se o microfone for gravado numa faixa separada.
- **Gameplay Clips reaproveita o editor** (2026-12-20, Etapa 4.10): o cartão da tela inicial cria o projeto vertical, importa, analisa e deixa o usuário escolher na própria aba Destaques; **Criar clipe** preenche a tela, legenda e abre a exportação. Alternativa descartada: um assistente de várias telas, que duplicaria importação, revisão e exportação e esconderia o projeto (o resultado continua editável na timeline). As sugestões continuam sendo revisadas pelo usuário antes de virar clipe.
- **Legendas gravadas pelo libass, com a fonte Anton** (2026-12-20, Etapa 4.9): o filtro `ass` do FFmpeg desenha um ASS gerado pelo AceClip; a fonte Anton (SIL OFL 1.1, de `github.com/google/fonts`, `Anton-Regular.ttf`, SHA-256 `a4ba3a92…9cab`) vai junto com o app, com a licença em `resources/subtitles/fonts/OFL.txt`, para o vídeo sair igual em qualquer PC. Estilo único, sem opções no projeto (o formato continua v5): a etapa aprovada pedia legendas gravadas e visíveis no preview, não um editor de estilo. Alternativa descartada: `drawtext` (sem quebra de linha automática nem destaque de palavra).
- **Music Edits: o que o usuário edita** (2026-12-20, Etapa 5.2): os clipes são importados pelo usuário; os edits saem tanto em 9:16 (Shorts) quanto em 16:9; sem limite de duração. Consequência: uma música inteira cortada nas batidas passa do limite de ~90 clipes da exportação, então a 5.5 (edits longos) precisa vir antes de a montagem automática (5.6) servir para uma música inteira (resolvido na 5.5: exportação em partes, sem limite de clipes).
- **Análise musical sem dependência nova, no domínio** (2026-12-20, Etapa 5.2): o FFmpeg só mede o volume por faixa (`infrastructure/ffmpeg/music.py`); andamento, batidas e sugestões são Python puro em `app/domain/music` (testável sem FFmpeg). Os números são os da medição da 5.1 (`AI_SYSTEM.md`); nas 3 músicas conferidas de ouvido, o código do app deu o mesmo BPM e o mesmo número de batidas do protótipo, todas a menos de 12 ms.
- **Mapa da música só no cache** (2026-12-20, Etapa 5.2): `cache/music`, por versão da análise, caminho, tamanho, data e faixa de áudio; não vai para o `.aceclip`. Tempos em milissegundos do arquivo (cortes e velocidade da timeline se aplicam no uso). Correções do usuário (andamento, deslocamento) entram no projeto na 5.4, com formato novo.
- **Drops e início do compasso só como sugestão** (2026-12-20, Etapa 5.2): calculados (`suggested_*` no `MusicMap`), mas não mostrados nem usados até serem conferidos com músicas reais. Na 5.2 a entrada do drop passou a ser a batida de maior salto de volume dentro da subida quase igual (o protótipo escolhia até 3 batidas depois numa subida em degrau).
- **Preview com até dois áudios, no mesmo relógio** (2026-12-20, Etapa 5.3): um segundo player só de som toca o áudio extra (música embaixo do vídeo). Dois e não mais: é o que um edit musical precisa (vídeo + música) e cada `QMediaPlayer` a mais é outro arquivo aberto e outro ponto de desencontro; a mistura completa continua na exportação. Os dois seguem o relógio do controlador, nunca a posição um do outro. Limite de correção da música medido: a posição do Qt anda em degraus de ~26 ms e oscila ±35 ms; desvio de 5 ms (música real) a 108 ms (sintético) em 1 min sem correção. Daí a mediana de 5 leituras, 80 ms e intervalo de 3 s. Sem vídeo no quadro, o áudio toca no segundo player (o do vídeo só pausa): assim a música não troca de player nos buracos do vídeo; o custo é que, sem vídeo e com dois arquivos de áudio, só o primeiro se ouve no preview.
- **Música vai para uma trilha livre no cursor** (2026-12-20, Etapa 5.3): sem isso, com uma trilha de áudio só, a música ia para o fim da timeline e não havia como pô-la embaixo do vídeo (não há comando de criar trilha). Não muda o formato: o projeto já aceita qualquer número de trilhas.
- **Correção de batidas: deslocamento e andamento fixo, com âncora absoluta** (2026-12-21, Etapa 5.4): cobre os erros medidos na 5.1 (andamento pela metade ou em dobro: ×2/÷2; contratempo: meia batida). Inteiros no arquivo (ms e milésimos de BPM) porque o formato é estrito. Sem andamento fixo, o deslocamento é relativo às batidas da versão atual da análise (`ANALYSIS_VERSION`): se a análise mudar, as batidas podem mudar junto. O andamento fixo guarda a âncora em ms do arquivo e não depende do cache. Início do compasso e drops continuam fora da interface (sugestões não conferidas). O mapa volta do cache ao abrir o projeto (leitura rápida, sem FFmpeg); sem cache, só aparecem as batidas de andamento fixo até analisar de novo.
- **Montagem por regra, sem analisar o conteúdo** (2026-12-21, Etapa 5.6): escolher "o melhor trecho" de cada clipe pediria análise de imagem que o app ainda não tem ligada (a análise de mídia da Fase 4 não está na janela). A regra fixa (revezar os clipes, espalhar os usos por cada clipe, evitar as pontas) é previsível, rápida (0,04 s para 399 cortes) e fica toda editável; a `seed` já prepara as variações da 5.7. Os cortes cobrem o trecho da música na timeline: o tamanho do edit é controlado aparando a música.
- **Exportação em partes, codificando uma vez** (2026-12-21, Etapa 5.5): o limite não era só a linha de comando: cada entrada aberta custa ~27 MB (3 GB com 80 cortes), e um edit cortado nas batidas passa de 300 cortes. Tirar só a linha de comando (entradas `movie=` no grafo) trocaria a recusa clara por falta de memória; uma entrada por arquivo com `trim`/`split` guardaria na memória todos os quadros entre trechos fora de ordem. Partes de no máximo 24 entradas, já no H.264 final e juntadas com `-c copy` (sem segunda codificação nem intermediário sem perda), e áudio em janelas WAV float com limitador e AAC uma vez só no fim (o limitador não é linear; AAC emendado deixaria falhas). Toda exportação passa por esse caminho, inclusive a de uma parte só, para os testes reais já existentes cobrirem o código.
- **Preview tocando mostra a legenda abaixo do vídeo** (2026-12-20, Etapa 4.9): o vídeo do Qt no Windows é uma janela nativa que cobre qualquer coisa desenhada por cima. Pausado, o quadro exato mostra a legenda como sai na exportação.
- **Legendas presas ao tempo da gravação** (2026-12-20, Etapa 4.8): cada legenda pertence a uma mídia e guarda milissegundos do arquivo, não quadros da timeline. Assim cortar, mover, dividir ou acelerar o clipe depois de gerar não desalinha nada, e o fluxo de clipes (4.10) pode gerar antes ou depois de montar. Alternativa descartada: legendas em quadros da timeline, que se perderiam a cada edição. Só os trechos usados na timeline viram legendas, para o `.aceclip` não carregar a conversa inteira de uma live.
- **Transcrição em trechos cortados nos pontos baixos do som** (2026-12-20, Etapa 4.7): o filtro `whisper` usa uma janela fixa (3 s por padrão), que corta palavras. Janelas fixas de 30 s perdem a fala que vem depois de um silêncio longo. O app mede o nível, corta em até 28 s no ponto mais baixo, pula o silêncio e completa cada trecho até 30 s, sem dependência nova. Foram descartados: o whisper.cpp separado (exigiria distribuir e baixar outro executável) e o VAD do filtro (30 a 100× mais lento). Live de 114 min: 145 s em vez de 339 s. Destaques: 5 de 12 em vez de 6 de 12, por diferença de reconhecimento.
- **Palavras com tempo desde a transcrição** (2026-12-20, Etapa 4.7): `max_len=1` custa o mesmo tempo e dá a base das legendas palavra a palavra (4.8–4.9). As frases são montadas no domínio. O início de cada palavra é limitado pelo tamanho dela, porque depois de pausas o modelo adianta até ~1,5 s.
- **Modelos instalados pelo app, não empacotados** (2026-12-20, Etapa 4.6): o modelo de 574 MB não vai no instalador. A janela Modelos de IA baixa (com confirmação) ou instala de um arquivo que o usuário já tem, sempre conferindo o SHA-256 do catálogo. Um arquivo que não confere nunca é usado. Download só com a biblioteca padrão, sem dependência nova. A pasta `models/` do código-fonte continua valendo para desenvolvimento, mas o app não a apaga.
- **Instalação de arquivo por link físico** (2026-12-20): instalar a cópia que o usuário já tem não duplica 574 MB na mesma unidade, e o original pode ser apagado depois.
- **Enquadramento por zoom e ponto de foco** (2026-12-20, Etapa 4.4): o "corte" do roteiro é a escolha da área visível, feita por zoom (% sobre o encaixe, 100 = como antes) e pelo ponto da imagem que fica no centro da tela (0–1000 da largura/altura da fonte). Um deslocamento em % da tela não servia: num projeto vertical, alcançar a borda de uma gravação 16:9 com zoom de cobertura pede ~108% da largura da tela. O foco não depende da resolução do projeto (a 4.5 pode trocá-la) nem do zoom. Sem retângulo de corte separado (ex.: recortar a webcam): fica para quando houver mais de uma camada de vídeo por quadro. Zoom até 400% (16:9 cobrindo 9:16 pede 317%).
- **Saída vertical = converter o projeto** (2026-12-20, Etapa 4.5): Shorts, TikTok e Reels usam 1080×1920, que já existia como resolução; faltava trocar o formato de um projeto aberto. Não há exportação numa proporção diferente da do projeto: o que se vê pausado é o que sai. Sem versão nova do formato (a resolução está no arquivo desde a v1).
- **Sem limites de duração por plataforma** (2026-12-20): as fontes encontradas (blogs, não páginas oficiais) divergem — Shorts 3 min; Reels 3 ou 20 min; TikTok 10 ou 60 min — e mudam com frequência. O app não avisa nem recusa por duração.
- **Pontuação por volume reprovada** (2026-12-19): o usuário assistiu aos 5 primeiros trechos da live de teste e nenhum era destaque. Com jogo e voz misturados numa faixa só, o volume alto vem também de cenas e música do jogo. A calibração por percentil não resolve isso; é preciso saber quais são os destaques reais para escolher os sinais.

## Ambiente e ferramentas
- **`.gitignore` ancorado na raiz** (2026-12-14): `media/` e `cache/` sem barra inicial escondiam `app/domain/media` e `app/infrastructure/cache` desde o commit inicial. `tests/unit/test_gitignore.py` impede a volta. Gravações de teste ficam em `amostras/`, fora do Git.
- Desenvolvimento em Python 3.12; mínimo suportado 3.11. O `ruff` usa `target-version = "py311"` e rejeita sintaxe exclusiva do 3.12. APIs da biblioteca padrão novas no 3.12 **não** são detectadas: um teste real em 3.11 (CI) continua pendente.
- FFmpeg de desenvolvimento: build GPL do Gyan via winget. **Pendente:** decidir build LGPL ou GPL para distribuição antes da Fase 8 (afeta o que pode ser redistribuído junto com um app proprietário).
- FFmpeg é localizado na ordem `ACECLIP_FFMPEG_DIR` → pasta empacotada → PATH; o app lê a licença da build pela linha `configuration`.
- Encoders devem ser validados por encode de teste: o FFmpeg lista `*_amf`/`*_qsv` mesmo sem GPU AMD/Intel (validado em 2026-12-05: só NVENC funcionou nesta máquina).
