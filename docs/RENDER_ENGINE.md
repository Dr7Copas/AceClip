# Render Engine

Primeira versão implementada na Fase 2.9 (MP4, H.264 pelo processador e AAC).

## Fluxo
1. `ExportService.prepare`: motor disponível, extensão `.mp4`, destino que não seja um dos arquivos originais, e `build_render_plan` (aplicação, puro). O plano é uma cópia imutável: editar o projeto durante a exportação não a afeta.
2. Em background: arquivos ausentes e pasta inexistente são recusados.
3. `FFmpegRenderer`: testa de verdade o codificador (grafo em arquivo, `libx264` + `aac`) uma vez, já na abertura do app, e a placa NVIDIA na resolução do vídeo quando a preferência está ligada; monta uma entrada por trecho (busca precisa) e escreve o grafo de filtros em arquivo (`-/filter_complex`, requer FFmpeg 7+).
4. **Em partes (Etapa 5.5, `render_parts.py`):** cada processo do FFmpeg abre no máximo 24 entradas.
   - Vídeo: partes seguidas (uma transição nunca é dividida), cada uma já no H.264 final, com as legendas no tempo da parte; o progresso soma os quadros de todas (95% da barra; a junção fica com o resto). Sem suporte a legendas ou sem a fonte, a recusa vem antes da primeira parte.
   - Áudio: janelas de tempo (as partes do vídeo, divididas ao meio até no máximo 24 pedaços tocarem nelas), mistura sem limitador em WAV de ponto flutuante; um pedaço que começou antes da janela é cortado no começo (depois dos seus fades). As contas em amostras usam instantes absolutos: as janelas emendam exatas.
   - Fim: as partes do vídeo são juntadas sem recodificar (`concat` + `-c copy`) e o áudio inteiro recebe o limitador (quando precisa) e o AAC uma vez só.
   - Conferido com o FFmpeg real: em partes ou numa só, mesmos quadros (diferença de brilho médio ≤ 0,005 por quadro), áudio idêntico amostra a amostra e um tom começando no quadro certo depois das junções; a 29,97 fps, os tempos dos quadros seguem constantes nas emendas.
5. Saída num temporário na pasta de destino, trocada pelo arquivo final só se tudo der certo. As partes ficam numa pasta oculta `.aceclip-render-*` também ao lado do destino (o espaço sai do disco escolhido, não do disco do sistema); cancelamento e erro apagam tudo.

## Regras da imagem e do som
- Vídeo: o clipe da trilha de cima em cada quadro (mesma regra do preview); vazios pretos; taxa variável convertida para a do projeto; se o vídeo acabar antes, o último quadro se repete; contagem exata de quadros; escala mantendo a proporção, com bordas pretas; rotação aplicada; `yuv420p` com faixa limitada (conferido com fonte `yuvj420p`).
- Áudio: clipes das trilhas não silenciadas, posicionados com precisão de amostra a 48 kHz estéreo, com volume e fades; mistura sem normalizar e com limitador (`alimiter`, pico 0,97, sem mudar o volume geral) quando há mais de uma fonte ou volume acima de 100%.
- Velocidade: o trecho lido é duração × velocidade; vídeo por `setpts`, áudio por `atempo` sem mudar o tom.
- Cor (`eq`, filtro GPL): brilho = valor/300, contraste = 1 + valor/200, saturação = 1 + valor/100 (−100 = cinza, +100 = dobro). Aplicada depois da escala e antes das bordas pretas e do fade. Uma build LGPL do FFmpeg não tem `eq`: o teste na abertura desabilita a exportação.
- Transições: `xfade` (`fade`, `wipe<direção>`, `slide<direção>`; conferido que `wipeleft` move para a esquerda) sobre duas entradas da sobra de cada clipe; áudio sem mistura no corte.
- Transições da 9.11 (`transition_graph.py`): `overlay` + `gblur` (chicote), `perspective` + `gblur` (giro), faixas deslocadas + `rgbashift` (glitch), `rgbashift` + `xfade` (cores separadas), `wipe` com uma faixa clara por cima (luz) e `displace` (distorção). Medidas em fração da tela, então preview pequeno e exportação ficam iguais. Cuidados descobertos no FFmpeg 9.1: em `overlay` e `perspective` o contador de quadros começa em 1, mas em `enable` começa em 0; os filtros em RGB têm a matriz de cor fixada na ida e na volta e devolvem a marcação de cor do original, senão o `concat` converteria também os trechos vizinhos.
- Enquadramento (zoom e foco): só para clipes fora do padrão; sem ele, o grafo é o de sempre (escala que encaixa + bordas). Com ele: cor (`eq`) antes, depois `scale` para encaixe × zoom (dimensões pares) e `overlay` numa tela preta, com o ponto de foco no centro; o fade vem depois (a tela inteira vai ao preto). Com keyframes, escala e posição são calculadas a cada quadro, no tempo da origem. Medido (10 s de 1080p60 num projeto 1080×1920): 4,8 s sem enquadramento, 9,4 s com zoom 400% fixo, 11,9 s com zoom animado.
- Keyframes: expressões por quadro (`eval=frame`) com a mesma regra do domínio; em árvore, porque o FFmpeg recusa cerca de 100 `if` aninhados (conferido com 8.000 keyframes), e só com os keyframes do trecho (`scale`, `overlay` e `eq` conferidos com 12.000). O volume animado usa blocos de 240 amostras (5 ms) para a rampa não ter degraus.
- Fades de vídeo do/para o preto, medidos no tempo do clipe inteiro (mesmo se uma trilha de cima cobrir parte dele).
- Legendas (Fase 4.9): por último, sobre a imagem pronta, com o filtro `ass` (libass) e a fonte Anton empacotada; detalhes em `ARCHITECTURE.md` (Legendas na tela).
- Legendas animadas (9.12, `captions_motion.py`): um evento ASS por quadro, com os iguais juntados. Para a quebra de linha não mudar, a escala vai junto com as margens do evento; no meio da tela, onde a margem vertical não conta, a posição vai num `\pos`. O que ainda não apareceu fica transparente, sem mudar o lugar do resto. O brilho é outro evento, numa camada por baixo. Os eventos começam 4 ms antes do quadro, porque o `concat` arredonda os tempos e um quadro adiantado mostraria o evento anterior. O estilo sem animação gera o mesmo ASS de antes.

## Limitações
- Zoom animado muda de tamanho em passos de 2 px (exigência do `yuv420p`). Medido num zoom de 100% a 317% em 2 s: a borda da imagem anda 8 a 10 px por quadro, sempre no mesmo sentido; a variação de 2 px vem desse arredondamento e pode aparecer como leve irregularidade num zoom muito lento (não conferido a olho).
- Placa de vídeo só NVIDIA (`h264_nvenc`, Etapa 7.2); AMF (AMD) e Quick Sync (Intel) aparecem no FFmpeg mas não entram, porque sem uma placa dessas não há como conferir a qualidade. Sem escolha de qualidade, codec ou resolução diferente da do projeto; uma exportação por vez.
- Sem limite de clipes desde a 5.5. Medido (2026-12-21, Ryzen 7 5700, 16 GB) com cortes de 0,5 s em posições aleatórias, vídeo e áudio vinculados:
  - antes (tudo num processo): 1,2 GB de pico com 10 cortes, 2,0 GB com 40, 3,1 GB com 80 (~27 MB por corte); recusado acima de ~90 pela linha de comando. Limitar as threads de cada decodificador não mudou a memória;
  - em partes (fonte sintética 1080p60 H.264): 1,55 GB de pico com 80, 200 e 400 cortes; ~41 s por minuto de vídeo exportado; temporários ~1,4× o tamanho do arquivo final (partes do vídeo + áudio em WAV);
  - em partes, com uma gravação real de 114 min (1080p60 H.264), 200 cortes: 2,2 GB de pico, 71 s por minuto exportado, 140 MB de temporários.
- Espaço livre necessário no disco de destino: ~2,4× o vídeo final no pico (partes do vídeo + áudio em WAV float a ~23 MB por minuto + o arquivo final), tudo apagado no fim.
- Uma música contínua embaixo de muitos cortes é decodificada desde o começo em cada janela de áudio: medido com 400 cortes (720p) e uma música de 3:20, 66 s sem ela e 70 s com ela.
- Caminho de mídia longo demais para a linha de comando (mesmo numa parte de um trecho só) é recusado com mensagem.
- HDR (ex.: HEVC 10 bits da NVIDIA) não é tratado: é convertido para 8 bits sem mapeamento de tons e pode sair lavado. Não testado.
- Sem `+faststart` (o índice fica no fim do arquivo): a reescrita final não emite progresso e poderia ser confundida com travamento em exportações grandes.
- Não valida o arquivo final após gerar; depende do código de saída do FFmpeg.
- `libx264` é GPL: o AceClip distribui a build GPL do FFmpeg como programa separado (8.1 e 8.2, ver DECISIONS.md).

## Placa de vídeo (Etapa 7.2)
- `infrastructure/ffmpeg/encoders.py`: `PROCESSOR` (`libx264 -preset medium -crf 20`, como antes) e `NVENC` (`h264_nvenc -preset p5 -tune hq -rc vbr -cq 24 -b:v 0 -maxrate 200M -bufsize 400M -spatial-aq 1`). O resto dos argumentos é o mesmo (`yuv420p`, `-r`, `h264_metadata=video_full_range_flag=0`, `-frames:v`); `tests/fixtures/graphs/args_processador.txt` garante que os do processador não mudaram nem um byte.
- Preferência `AppSettings.export_with_gpu` (padrão ligado, "Automático"; caixa em Configurações), lida a cada exportação. Ligada, `FFmpegRenderer.encoder_for` codifica 0,2 s de verdade na resolução do vídeo (uma vez por resolução na sessão): a NVENC recusa quadros pequenos (64×64 falha, 145×81 passa), então um teste de tamanho fixo mentiria. O teste do processador roda sempre: é o plano B.
- Todas as partes usam o mesmo codificador (são juntadas por cópia). Se uma parte de vídeo falhar pela placa (`VideoStepError`), a pasta de trabalho é esvaziada e o vídeo inteiro é refeito pelo processador; falha de áudio ou da junção não é repetida, e cancelar nunca vira plano B. A barra de status diz como o vídeo foi codificado ("pela placa de vídeo", "pelo processador (a placa de vídeo falhou)").
- Qualidade escolhida por VMAF contra a fonte sem perdas, em 20 s de duas gravações reais de jogo (nada versionado): `cq 24` 77,7 e 96,3 contra `crf 20` 77,4 e 95,6, com arquivos de 1,05× e 2× o tamanho. `cq 18–23` dão VMAF um pouco maior com arquivos ainda maiores.
- Medido pelo código do app, 30 cortes de 2 s da live 1080p60 (1 min de vídeo): processador 53,3 s e 65 MB; placa 24,3 s e 104 MB (2,2× mais rápido, 1,6× maior). Ryzen 7 5700, RTX 5060.
- Conferido com o FFmpeg real (`tests/integration/test_nvenc_real.py`, pulado sem placa NVIDIA): partes juntadas por cópia com os mesmos quadros do processador, tempos contínuos nas junções (início e duração do vídeo e do áudio iguais aos do processador, todos os quadros a 1/fps), faixa limitada gravada, preview pausado igual à exportação, cancelar na placa não refaz pelo processador e a falha simulada no meio gera o vídeo completo pelo processador.
- Limitações: quando a placa falha no meio, a barra de progresso volta a zero sem aviso até o fim; o refazer também acontece quando a parte falhou por outro motivo (disco cheio, arquivo sumiu), e então o erro demora ~2× para aparecer. Um teste da placa que não chegou a rodar (tempo, processo) não é lembrado: a próxima exportação testa de novo.
- Decodificação na placa (`-hwaccel cuda`) fica de fora: medida na 7.1 (montagem 30% mais rápida, mas 1,65 GB contra 1,23 GB de memória), sem conferência de busca exata.

