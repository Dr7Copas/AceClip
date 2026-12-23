# AI Engine

IA modular e opcional. Serviços planejados: transcrição/alinhamento, detecção de cenas, análise de áudio e eventos, sugestões de highlights, smart reframe/tracking e análise musical. Declarar capacidades, requisitos, licença, tamanho e consumo de cada modelo. Não enviar mídia a serviços externos sem consentimento. Resultados são sugestões revisáveis.

## Modelos avaliados

Medido em 2026-12-19 (Etapa 4.1) com uma live real de 100 min (1080p ~60 fps, uma faixa de áudio com jogo e voz), Ryzen 7 5700, 16 GB, RTX 5060 8 GB, FFmpeg 9.1 (Gyan, com `--enable-whisper`, Vulkan e CUDA). Baixados só com autorização do usuário; SHA-256 conferido com o publicado. O de transcrição é o usado no app, instalado pela gestão de modelos (Etapa 4.6); o VAD não é usado (ver abaixo).

| Modelo | Uso | Origem | Licença | Tamanho | SHA-256 |
|---|---|---|---|---|---|
| `ggml-large-v3-turbo-q5_0.bin` | transcrição (whisper.cpp, pelo filtro `whisper` do FFmpeg) | Hugging Face `ggerganov/whisper.cpp` | MIT | 574 MB | `394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2` |
| `ggml-silero-v6.2.0.bin` | detector de fala (VAD) | Hugging Face `ggml-org/whisper-vad` | MIT | 0,9 MB | `2aa269b785eeb53a82983a20501ddf7c1d9c48e33ab63a41391ac6c9f7fb6987` |

**Transcrição, consumo medido (blocos de 20 s, português fixo, sem VAD):**
- Placa de vídeo: 60 s de áudio em ~5 s; a live inteira em 114 s (~50× o tempo real). Memória de vídeo: +~1 GB; uso médio da GPU 37%. RAM do processo: ~0,3 GB.
- Processador (`use_gpu=false`): 60 s em ~40 s (~1,5× o tempo real; 100 min ≈ 65 min). RAM ~0,9 GB.
- Com o VAD embutido do filtro, ficou 30 a 100× mais lento (5 min de áudio em 163–590 s): não usar.
- `max_len=1` devolve uma palavra por linha com início e fim: dá para alinhar legendas por palavra.

**Problemas encontrados na 4.1 e como a Etapa 4.7 tratou:**
- **Texto que piorava conforme a posição:** a causa medida na 4.7 é a janela fixa do filtro (`queue`, 3 s por padrão, que o app não mudava). O filtro chama o whisper.cpp uma vez por janela, sem passar o texto anterior (código do `af_whisper.c` lido em 2026-12-20). Cada janela de 3 s corta palavras e frases no meio, e a grade muda de lugar conforme o ponto de início, por isso o mesmo trecho saía diferente. Com janelas fixas de 30 s, uma janela que começa em 20 s de silêncio e termina em fala perdeu a fala inteira (fala sintética: 1 de 34 palavras), trocada por um "E aí" inventado.
- **Solução adotada:** o app mede o nível do som, corta em trechos de até 28 s nos pontos mais baixos, começa cada trecho logo antes do som, pula os trechos em silêncio e completa cada um até 30 s. Assim o Whisper recebe um trecho por vez, sem corte no meio de palavra. Com fala sintética repetida aos 5 s e aos 50 s (25 s de silêncio entre elas), as duas cópias saem completas: 33 de 34 palavras em cada.
- **Tempo por palavra** (`max_len=1`): mesma transcrição, mesmo tempo de processamento. Medido contra os tempos da voz sintética, o início de cada palavra fica em média 0,3 s adiantado (10% passam de 0,7 s). O início depois de uma pausa vinha até ~1,5 s adiantado e agora é limitado pelo tamanho da palavra; o fim é confiável.
- **Fala depois de música ou som de jogo** (medido em 2026-12-23, 9.22): o Whisper marca a primeira frase desde o começo do trecho e estica as palavras. O sinal é uma palavra bem mais longa que as letras dela; o trecho é guardado como duvidoso (`Transcript.doubtful`, cache versão 3). Só ao gerar legendas, e só nos trechos da timeline, ele é ouvido de novo a partir de cada segundo (`word_timing.py`), e cada palavra fica com o tempo da última escuta em que apareceu, antes de sumir por 3 escutas. Voz sintética sobre som de jogo, 6 casos: erro da 1ª palavra de 3,5–11 s para até 0,2 s; média de todas, de 0,7–2,3 s para 0,2–0,8 s. Custo: 4 a 8 s por trecho na placa de vídeo. Na live de 114 min há 168 trechos duvidosos (3.323 escutas, uns 14 minutos), por isso há um teto de 4 minutos por gravação (`ALIGN_SECONDS`), contínuo entre gerações. Uma frase inventada pelo modelo numa abertura sem fala não é retirada: só aparece na escuta inteira, como uma fala real no primeiro segundo do trecho. Os Destaques continuam com os tempos de antes.
- Em música e silêncio o modelo inventa texto ("Música", "E aí" repetido): trechos em silêncio não são transcritos, laços de 1 a 4 palavras (5+ vezes seguidas) viram uma só vez; 3 repetições ficam, porque "vai, vai, vai" é reação de verdade (cortar a partir de 3 tirava destaques marcados na live), e as frases inventadas conhecidas são descartadas.
- A saída `json`: o código atual do filtro escapa aspas. O leitor continua tolerante para builds antigos.
- **Na live de 114 min (RTX 5060):** transcrição em 145 s, contra 339 s com as janelas de 3 s (2,3× mais rápida). Destaques: 5 dos 12 trechos marcados pelo usuário entre as 40 sugestões, contra 6 antes. A diferença é de reconhecimento, não de corte. Num trecho de comemoração o modelo agora ouve outra frase, sem a palavra de reação. Noutro, a frase repetida pela janela de 3 s contava a reação duas vezes.
- **Pelo processador** (sem GPU), conferido na 4.7: 38 s de fala em 34 s, todas as palavras-chave, progresso contínuo (cada janela de 30 s leva bem menos que o limite de 300 s sem saída).
- O filtro só existe em builds recentes: o app confere na abertura (`-h filter=whisper`) e desliga os destaques com o motivo.

## Sinais para destaques (FFmpeg, sem modelo)
- Áudio inteiro (volume momentâneo EBU R128 a cada 100 ms + silêncios): 12 s para 100 min.
- Vídeo: decodificar tudo a 10 fps em 320 px levaria ~7,7 min (processador) ou ~5 min (decodificação na placa). Só os quadros-chave (a cada 2 s nesta gravação): 82 s para a live inteira, com os mesmos cortes de cena (até 2 s de atraso).
- Numa live, trocas de cena são raras (26 em 100 min); picos de volume são frequentes (51 acima do percentil 99, separados por 20 s). `freezedetect` dispara demais em gameplay (127 em 5 min): descartado.

## Uso no app (Etapa 4.3b)
- Transcrição pelo filtro `whisper` do FFmpeg com `ggml-large-v3-turbo-q5_0.bin`, em trechos cortados nos pontos mais baixos do som (Etapa 4.7), palavra por palavra, com a GPU e recuo para o processador. Alimenta os destaques e, desde a 4.8, as legendas (aba Legendas → Gerar da fala). A transcrição em cache é a mesma: uma gravação já analisada gera legendas na hora.
- O whisper.cpp não abre caminho de modelo com acento no Windows (testado; o nome curto 8.3 não estava disponível nesta máquina): o FFmpeg roda na pasta do modelo e recebe só o nome do arquivo.
- YAMNet (detecção de risada) foi testado na live e não entrou: ver `DECISIONS.md`.

## Gestão de modelos (Etapa 4.6)
- **Arquivo → Modelos de IA…** (ou **Instalar modelo…** no painel Destaques) mostra cada modelo do catálogo (`domain/models/catalog.py`): uso, tamanho, licença (link), origem, estado e local.
- **Baixar…** pede confirmação antes, com arquivo, origem, endereço, tamanho, licença e destino; sem o sim, nada é baixado. O download roda em segundo plano, com progresso e cancelamento.
- **Instalar de um arquivo…** usa uma cópia que o usuário já tem, sem baixar de novo. Na mesma unidade é feito um link físico, que não ocupa espaço a mais; em outra unidade, uma cópia.
- Nos dois casos o arquivo fica num `.part` e só vai para o nome final depois de conferidos o tamanho e o SHA-256 do catálogo. Em erro ou cancelamento o `.part` é apagado; restos de um download interrompido à força são limpos na abertura do app. Instalar de outra unidade confere o espaço livre antes de copiar.
- **Não testado com a origem real:** o download só foi testado contra um servidor local. O endereço `resolve/main` pode mudar de arquivo; nesse caso a conferência recusa e nada é instalado.
- Antes de baixar, confere o espaço livre: o modelo mais 200 MB de folga.
- Local final: `<dados>/models/<id>/` (`%LOCALAPPDATA%\AceClip\data\models\whisper\` no Windows).
- **Remover** apaga só a cópia instalada pelo app. É recusado durante uma análise (o arquivo está em uso). Não apaga as transcrições guardadas em `cache/transcripts`.
- Também valem, sem poder ser removidos pelo app: `ACECLIP_WHISPER_MODEL` (tem prioridade) e `models/whisper` do código-fonte (desenvolvimento, por último).
- Instalado = arquivo no lugar com o tamanho do catálogo. O SHA-256 é conferido na instalação, não a cada abertura.
- Os destaques passam a funcionar (ou deixam de funcionar) logo após instalar ou remover, sem reiniciar.
- Catálogo atual: só o Whisper large-v3-turbo q5_0. O VAD Silero ficou de fora: deixava a transcrição 30 a 100× mais lenta.

## Análise musical (Etapa 5.1, medição; no app desde a 5.2)
Medido em 2026-12-20 com áudio sintético gerado na hora (batidas com tempo exato) e conferido de ouvido pelo usuário em 3 músicas reais (MP3 estéreo 44,1 kHz, 1:42 a 3:30); protótipo fora do repositório, refeito com testes nas camadas do app na 5.2.

**Opção escolhida: só FFmpeg + Python puro, sem dependência nova.** numpy e librosa não foram medidos porque esta opção passou nos critérios dos sintéticos e das músicas reais; ficam como alternativa se surgir música em que falhe (download pedido antes, com nome, origem e tamanho).

**Como funciona:**
- O FFmpeg converte para mono 22 050 Hz, quadros de 256 amostras (11,6 ms; `asetnsamples` antes do `asplit`), e mede o volume (`RMS_level` do `astats` com `metadata=1:reset=1`, lido pelo `ametadata=mode=print`) em três faixas: graves (`lowpass` 150 Hz), médios (`bandpass` 800 Hz, 2 oitavas) e agudos (`highpass` 3 kHz), mais a faixa inteira. `-inf` e valores abaixo de −80 dB viram −80 dB.
- O `flux` do `aspectralstats` foi descartado: conta tanto o começo quanto o fim de um som (um clique de 50 ms dá dois picos).
- Sinal de ataque: soma das subidas de volume (dB, quadro a quadro, só as positivas) de cada faixa, graves com peso 2; menos a média de uma janela de 1 s centrada no quadro (sem deixar negativo); dividido pela raiz da média dos quadrados.
- Andamento global: autocorrelação do sinal (sem a média) nos atrasos de 60 a 200 BPM, multiplicada por um peso log-normal centrado em 120 BPM (desvio de 1 oitava), somando 0,5 × a autocorrelação no dobro do atraso; atraso fracionário por interpolação parabólica.
- Andamento local: o mesmo em janelas de 8 s a cada 2 s, com o peso centrado no andamento global e desvio de 0,5 oitava; interpolado linearmente entre os centros das janelas.
- Batidas: programação dinâmica (Ellis, 2007) com o período local p: pontuação(t) = ataque(t) + melhor anterior, buscando de p/2 a 2p quadros antes, com penalidade 100 × ln(distância/p)²; só liga ao anterior se a melhor pontuação dele for positiva. O caminho volta a partir da maior pontuação do último período.
- Drops: maior subida do volume da faixa inteira medido por batida (4 batidas depois contra a mediana das 8 antes, pelo menos 4 dB, separados por 16 batidas). O início do compasso vem do drop mais forte (drops caem no começo do compasso).

**Critérios definidos antes de medir e resultado:**

| Medida | Critério | Resultado |
|---|---|---|
| Andamento, sintéticos estáveis (70, 100, 128, 174 BPM, com ruído) | erro ≤ 2% | ≤ 0,6% |
| Batidas certas (±70 ms), sintéticos estáveis | ≥ 95% (F) | 99% a 100% |
| Atraso mediano das batidas | < 20 ms | 2 a 6 ms adiantadas (sem correção) |
| Batidas certas, música sintética inteira (introdução só com chimbal no contratempo) | — | 76% a 78% (97% a 100% fora da introdução) |
| Erros de oitava (contados à parte) | — | 1: padrão trap de meio-tempo a 140 BPM lido como 70 (todas as batidas achadas são certas, falta uma em cada duas) |
| Mudança de andamento 100 → 128 | — | 99% a 100% com o andamento por janelas (54% com um andamento só) |
| Tempo de análise, 3 min AAC estéreo 44,1 kHz | < ~5 s | 2,2 s (FFmpeg 1,6 s + Python 0,5 s) |
| Drops na música sintética (dois drops) | dentro de 1 compasso | 2 de 2 no tempo exato, 0 falsos (e 0 nas faixas sem drop) |
| Início do compasso | — | certo fora da introdução ambígua (74% a 77% no total) |
| Músicas reais, versão com cliques nas batidas | soar na batida em ≥ 2 de 3 | 3 de 3, segundo o usuário (andamentos achados ~92, ~110 e ~120 BPM; o de 120 bate com o conhecido da música) |
| Tempo de análise, músicas reais | < ~5 s | 1,3 s (1:42), 2,6 s (3:25), 2,7 s (3:30) |
| Drops e início do compasso nas músicas reais | dentro de 1 compasso das marcas do usuário | **não conferidos** (o usuário avaliou só as batidas) |

**Limitações vistas:**
- Uma introdução só com chimbal no contratempo sai com as batidas meia batida fora, até entrar o bumbo. É ambíguo de verdade; a correção manual fica para a 5.4.
- Meio-tempo × tempo inteiro e tempo × dobro são ambíguos: o peso maior nos graves troca um erro pelo outro (sem ele, 100 BPM com chimbal em colcheias vira 200). A 5.4 deve permitir dobrar ou dividir o andamento.
- Drops e início do compasso foram ajustados na mesma música sintética em que foram medidos e não foram conferidos nas músicas reais: a 5.2 pode calculá-los, mas o app só os usa como sugestão depois de conferidos.
- Na música mais lenta (versão slowed), o andamento por janela oscilou entre 73 e 142 BPM em alguns trechos (meio/dobro); as batidas ainda soaram certas para o usuário.

**No app (Etapa 5.2):** o código está em `app/domain/music` (números iguais aos de cima) e `infrastructure/ffmpeg/music.py`. Conferido nas mesmas 3 músicas: mesmo BPM e as mesmas batidas do protótipo (todas a menos de 12 ms). Uma mudança, só nas sugestões de drop: a entrada é a batida com o maior salto de volume dentro da subida quase igual (até 0,5 dB), porque o protótipo escolhia até 3 batidas depois numa subida em degrau; nas músicas, um drop sugerido ficou ~1,3 s mais cedo e outro ~0,5 s mais tarde. Arquivo longo sintético: 30 min em 23 s e 60 min em 47 s (FFmpeg ~78%, Python ~22%), tempo proporcional à duração; o app aceita até 60 min.

**De volta na 9.19:** só andamento e batidas, com os mesmos números; drops, começo do compasso e volume por batida não voltaram. A análise vale para a faixa de áudio escolhida, e um som em silêncio não dá batidas. O andamento fixo (×2, ÷2) sai de uma reta ajustada às batidas ouvidas, e não do BPM arredondado: em 3 min, 0,1 BPM de erro já dá 0,15 s.

## Trechos inúteis nas gravações (Etapa 6.1, medição)
Medido em 2026-12-21 com as gravações do usuário (duas de jogo editadas, 79 s e 59 s, 1080p30, quadro-chave a cada 3–5 s; uma live de 114 min, 1080p60, quadro-chave a cada 2 s), mesma máquina da 4.1. Protótipo fora do repositório, só com o FFmpeg; nada versionado. Rótulos feitos olhando miniaturas no computador do usuário (imagens temporárias, apagadas ao fim; nada enviado).

**Sinais por amostra** (imagem reduzida a 64×36 em cinza, 2 amostras por segundo): brilho médio (0–255), espalhamento (desvio-padrão) e variação em relação à amostra anterior (diferença média). No app, o FFmpeg dá os mesmos números, sem conta pixel a pixel em Python: `-skip_frame noref` e `fps=2,scale=64:36:flags=area,format=gray,signalstats,metadata=print` (`YAVG` = brilho, `YDIF` = variação; conferido amostra por amostra, valores iguais). Sem o `format=gray`, o `YAVG` sai ~2 pontos acima nesta gravação, e o limite teria de mudar.

**Ajuste nas duas gravações curtas, conferência na live (que não entrou no ajuste); leitura com `-skip_frame noref`:**

| Sinal | Regra | Nas gravações curtas (ajuste) | Na live (conferência) |
|---|---|---|---|
| Escuro | brilho < 12 por 1 s seguido ou mais | 30 de 30 amostras ruins achadas; 8 de ~250 boas marcadas, todas quase pretas (clarões e transições) | 2 trechos (6 s no total); o visto era tela preta |
| Parado | variação < 1 em todas as amostras de 2 s | nada marcado (as duas não têm menus) | 136 trechos (1303 s). Nos primeiros 17 min, quase só mapa, tela de intervalo da transmissão, tela de título, carregamento e menus. Depois disso, 67 de 97 trechos (contados por um quadro do meio de cada um, não pela duração) são menus, saguões, telas de resultado e carregamento; os outros 30 são jogatina de jogos com câmera fixa (esporte, palco) |
| Plano + parado | espalhamento < 6 e variação < 2 | nada marcado | nada marcado: menus e telas de carregamento têm texto e desenho, não são lisos |

- **Perdidos pela regra "parado"** (amostras de 1 s não marcadas, sorteadas): 2 de 60 entre 17 e 43 min, ~7 de 60 depois (menus com personagens animados e vinhetas de replay). O resto é jogatina.
- **Margem do limite de escuro** (amostra por amostra, nas gravações curtas): 10 → 5 perdidas e 4 falsas; 12 → 0 perdidas e 8 falsas; 14 → 0 perdidas e 16 falsas. É estreito: cenas noturnas e cinemáticas escuras ficam entre 15 e 30.
- **Diferença do `freezedetect` descartado na 4.1** (127 disparos em 5 min de gameplay): aquele olha a imagem inteira em resolução cheia, quadro a quadro, com tolerância de ruído; aqui a imagem é reduzida (o ruído some) e a regra exige 2 s seguidos. Ainda assim, "parado" não separa menu de jogo com câmera fixa.

**Custo (live de 114 min; para 10 min de trecho, 2 amostras por segundo):**

| Leitura | Tempo por hora de vídeo | Observação |
|---|---|---|
| Só quadros-chave, processador | ~32 s | Insuficiente: nas gravações editadas o quadro-chave vem a cada 3–5 s e o corte para preto de ~2 s não foi visto |
| Só quadros-chave, placa (`d3d11va`) | ~9 s | Idem |
| 2 por segundo, processador | ~4,0 min | |
| 2 por segundo, placa (`d3d11va` / `cuda`) | ~4,0 / ~2,4 min | |
| 2 por segundo, processador, `-skip_frame noref` | ~1,9 min na live | Nas gravações curtas não ganhou nada: depende de como o arquivo foi codificado (sem quadros fora da referência, volta a ~4 min por hora). Mesmos trechos que a leitura completa (1284 de 1303 s em comum no "parado"; escuro igual na live); um corte para preto de ~1,8 s ficou 2 amostras menor |

**No app (Etapa 6.2):** as regras acima, em `domain/footage` e `infrastructure/ffmpeg/footage.py`, só quando o usuário marca a opção no diálogo da montagem. Na mesma montagem da 5.9 com o material do usuário: 2 planos pretos sem a opção, nenhum com ela; os planos com algum quadro abaixo de 12 que sobram são escurecimentos de menos de 1 s e cinemáticas escuras (brilho 8–11), que a regra mantém de propósito. Contagem completa (31 planos, três pontos de cada plano medidos na origem): "algum ponto com brilho < 12" foi de 8 planos sem a opção para 5 com ela; "plano preto" (2 dos 3 pontos com brilho < 5, a mesma noção da 5.9) foi de 2 para 0. Dos 5 que sobram, um começa num quadro de brilho 1 de um escurecimento de menos de 1 s (a regra exige 1 s seguido, de propósito) e os outros são cenas escuras com brilho 8–11.

**Conclusão para a 6.2:** o FFmpeg sozinho basta; nenhum modelo nem biblioteca nova. "Escuro" é confiável e pode excluir trechos da montagem (com folga de ~0,5 s antes e depois, a resolução das amostras). "Parado" acerta ~70% dos trechos que marca (por trecho, não por duração) e deve só baixar a preferência por um trecho, não excluí-lo. Leitura recomendada: 2 por segundo com `-skip_frame noref` pelo processador (~2 min por hora na live; até ~4 min em arquivos que não ganham com isso), em segundo plano e com cache.

## Sugestões pelo conteúdo (Etapa 9.20)
Sem modelo novo: são regras. Medido em 2026-12-23.

| O quê | Resultado |
|---|---|
| Direção do movimento em 144 trechos montados com quadros reais e placar fixo | 142 certos, 2 sem resposta, 0 errados |
| 80 trechos espalhados em três gravações | 3 com direção; as 3 não foram conferidas por uma pessoa |
| 57 cortes montados com as mesmas gravações | 3 com sugestão de transição |
| Conta por trecho | cerca de 0,25 s, fora 0,3 a 0,5 s de leitura |
| Palavras de destaque | só frases de teste; não medido em legendas reais |
