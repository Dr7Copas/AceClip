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
