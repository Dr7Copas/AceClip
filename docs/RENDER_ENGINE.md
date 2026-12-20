# Render Engine

Primeira versão implementada na Fase 2.9 (MP4, H.264 pelo processador e AAC).

## Fluxo
1. `ExportService.prepare`: motor disponível, extensão `.mp4`, destino que não seja um dos arquivos originais, e `build_render_plan` (aplicação, puro). O plano é uma cópia imutável: editar o projeto durante a exportação não a afeta.
2. Em background: arquivos ausentes e pasta inexistente são recusados.
3. `FFmpegRenderer`: testa de verdade o codificador (grafo em arquivo, `libx264` + `aac`) uma vez, já na abertura do app; monta uma entrada por trecho (busca precisa), escreve o grafo de filtros em arquivo (`-/filter_complex`, requer FFmpeg 7+) e roda o FFmpeg com `-progress pipe:1`.
4. Saída num temporário na pasta de destino, trocada pelo arquivo final só se tudo der certo; cancelamento e erro apagam o temporário.

## Regras da imagem e do som
- Vídeo: o clipe da trilha de cima em cada quadro (mesma regra do preview); vazios pretos; taxa variável convertida para a do projeto; se o vídeo acabar antes, o último quadro se repete; contagem exata de quadros; escala mantendo a proporção, com bordas pretas; rotação aplicada; `yuv420p` com faixa limitada (conferido com fonte `yuvj420p`).
- Áudio: clipes das trilhas não silenciadas, posicionados com precisão de amostra a 48 kHz estéreo, com volume e fades; mistura sem normalizar e com limitador (`alimiter`, pico 0,97, sem mudar o volume geral) quando há mais de uma fonte ou volume acima de 100%.
- Velocidade: o trecho lido é duração × velocidade; vídeo por `setpts`, áudio por `atempo` sem mudar o tom.
- Cor (`eq`, filtro GPL): brilho = valor/300, contraste = 1 + valor/200, saturação = 1 + valor/100 (−100 = cinza, +100 = dobro). Aplicada depois da escala e antes das bordas pretas e do fade. Uma build LGPL do FFmpeg não tem `eq`: o teste na abertura desabilita a exportação.
- Transições: `xfade` (`fade`, `wipe<direção>`, `slide<direção>`; conferido que `wipeleft` move para a esquerda) sobre duas entradas da sobra de cada clipe; áudio sem mistura no corte.
- Enquadramento (zoom e foco): só para clipes fora do padrão; sem ele, o grafo é o de sempre (escala que encaixa + bordas). Com ele: cor (`eq`) antes, depois `scale` para encaixe × zoom (dimensões pares) e `overlay` numa tela preta, com o ponto de foco no centro; o fade vem depois (a tela inteira vai ao preto). Com keyframes, escala e posição são calculadas a cada quadro, no tempo da origem. Medido (10 s de 1080p60 num projeto 1080×1920): 4,8 s sem enquadramento, 9,4 s com zoom 400% fixo, 11,9 s com zoom animado.
- Keyframes: expressões por quadro (`eval=frame`) com a mesma regra do domínio; conferido com até 50 keyframes aninhados.
- Fades de vídeo do/para o preto, medidos no tempo do clipe inteiro (mesmo se uma trilha de cima cobrir parte dele).
- Legendas (Fase 4.9): por último, sobre a imagem pronta, com o filtro `ass` (libass) e a fonte Anton empacotada; detalhes em `ARCHITECTURE.md` (Legendas na tela).

## Limitações
- Zoom animado muda de tamanho em passos de 2 px (exigência do `yuv420p`). Medido num zoom de 100% a 317% em 2 s: a borda da imagem anda 8 a 10 px por quadro, sempre no mesmo sentido; a variação de 2 px vem desse arredondamento e pode aparecer como leve irregularidade num zoom muito lento (não conferido a olho).
- Só CPU (NVENC/AMF/Quick Sync na Fase 7); sem escolha de qualidade, codec ou resolução diferente da do projeto; uma exportação por vez.
- O limite de linha de comando do Windows aceita cerca de 90 clipes com vídeo e áudio vinculados e caminhos de ~90 caracteres (cerca de 60 se houver uma segunda faixa de áudio); acima disso a exportação é recusada com mensagem. Cada transição usa duas entradas a mais, o que reduz esse limite.
- HDR (ex.: HEVC 10 bits da NVIDIA) não é tratado: é convertido para 8 bits sem mapeamento de tons e pode sair lavado. Não testado.
- Sem `+faststart` (o índice fica no fim do arquivo): a reescrita final não emite progresso e poderia ser confundida com travamento em exportações grandes.
- Não valida o arquivo final após gerar; depende do código de saída do FFmpeg.
- `libx264` é GPL: a decisão de licença da build distribuída (Fase 8) afeta a exportação.
