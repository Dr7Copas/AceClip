# Expansão de efeitos e automações: auditoria, pesquisa e plano

> **O resultado está em `RELATORIO_1.1.md`.** As seções 1 e 2 são a auditoria de antes do trabalho, atualizada em parte. Abertas: 9.8 (instalador) e 9.18 (`.prfpset`).

Feito em 2026-12-22, a partir do pedido do usuário. **Nada daqui está pronto por constar neste documento:** é o levantamento (Etapas 1 e 2 do pedido) e o plano. Nenhum recurso externo foi baixado.

## 1. O que o AceClip já tem

| Resultado pedido | Hoje | O que falta |
|---|---|---|
| Efeitos visuais (VFX) | Brilho, contraste, saturação, zoom e foco com keyframes | Feitos: tremida, glitch, VHS, desfoque, vinheta, LUT e vídeos por cima. Falta: fogo e fumaça realistas |
| Efeitos sonoros (SFX) | 4 sons gerados pelo app; o usuário soma os seus arquivos; ouvir antes de usar; 522 sons de licença permissiva; categorias, busca, favoritos e importar pasta | — |
| Transições | 43 tipos, duração, direção em 11 deles, amostra visual, aplicar em todos os cortes | — |
| Legendas animadas | Transcrição local com tempo por palavra, correção manual, palavra falada em destaque; fonte, tamanho, posição, cores, contorno ou caixa, 6 animações, brilho, sombra, espaçamento e 11 modelos prontos; estilos próprios guardados em presets | — |
| Importar recursos | Mídia em lote; pastas inteiras na Biblioteca, com repetidos, transparência, origem e licença | — |
| Presets `.acepreset` | 6 prontos; salvar, editar, duplicar, importar e exportar; aplicar por partes no clipe ou na trilha | — |
| Automações | Destaques de gameplay, legendas pela fala, transição em todos os cortes | Feitos da 9.3 à 9.20 |
| Registro de licenças | Avisos de terceiros do programa; catálogo de modelos com licença e SHA-256; autor, licença e link por item da Biblioteca | — |

### Limites encontrados no código
- **O preview tocando é aproximado:** transições aparecem como corte seco, e cor, zoom, enquadramento, fades de imagem, textos e imagens por cima só aparecem com o vídeo pausado ou na exportação. É a maior diferença para o CapCut e fica pior a cada efeito novo; por isso há uma etapa só para isso antes dos efeitos visuais (resolvido na 9.9).
- **Apagar não fecha o espaço:** não havia corte que puxasse o resto da timeline (resolvido na 9.3 para os silêncios e na 9.4 para os clipes).
- **A detecção de silêncio atual não serve direto:** usa -45 dB e 1,5 s fixos e só mede arquivos com uma faixa de áudio. Gravações com jogo e microfone separados ficam sem silêncios. O corte precisa de análise própria, sem mexer na do Gameplay.
- **O volume para em 200% (cerca de +6 dB):** não basta para levantar uma voz muito baixa.
- Um estilo de legenda por projeto, usado também pelo Gameplay: o padrão atual não pode mudar.
- Atalhos não eram configuráveis (resolvido na 9.4), e fotos não entram como clipe na timeline.

## 2. Fontes pesquisadas

"Lido" = os termos do próprio site foram lidos. O resto não deve ser baixado nem empacotado antes de ler a licença.

| Fonte | Situação | Pode vir dentro do AceClip? | Uso |
|---|---|---|---|
| [Sonniss GDC](https://sonniss.com/gdc-bundle-license/) | Lido: livre em vídeos, sem crédito; proibido treinar IA | **Não** (proíbe redistribuir como biblioteca) | O usuário baixa e importa |
| [ProductionCrate](https://www.productioncrate.com/terms.html) | Lido: livre em vídeos; uso em plataformas de edição exige licença por escrito | **Não** | Não integrar; dúvida até para importar, confirmar com eles |
| [Mister Horse](https://misterhorse.com/terms-of-use) | Lido: feito para o After Effects; proíbe redistribuir e extrair o conteúdo | **Não** | Só referência de comportamento |
| [AEJuice](https://aejuice.com/terms-and-conditions/) | Lido: incluir em programas só com licença Business | **Não** | O usuário importa o que a licença dele permitir |
| [Pixabay](https://pixabay.com/service/license-summary/) | Lido só o resumo: livre e sem crédito; proíbe distribuir o arquivo sozinho | **Não**, até ler os termos completos | O usuário importa |
| [gl-transitions](https://github.com/gl-transitions/gl-transitions) e [xfade-easing](https://github.com/scriptituk/xfade-easing) | Lido na página: MIT (duas transições em BSD) | **Sim**, com o aviso de licença | Referência para transições nativas |
| Freesound | FAQ lida: cada som tem a sua licença; baixar pede conta | Só os CC0, um a um | O usuário baixa |
| Kenney (sons de interface, impacto, ficção) | A busca indica CC0; o site recusou a leitura automática | Provável; ler a licença no pacote antes | **Primeiro candidato** |
| OpenGameArt (explosões, magia) | A busca indica CC0 em alguns; o site recusou a leitura | Caso a caso; imagens pequenas (cerca de 100 px em um deles) | Pouco útil em 1080p |
| Mixkit | A página não mostra o texto da licença; resumos de terceiros dizem que não pode redistribuir | **Não**, até prova em contrário | O usuário importa |
| ActionVFX, Motion Bro, StudioGlitch | Os sites recusaram a leitura automática | Desconhecido | Conferir à mão |
| CINEPUNCH | O endereço informado leva a uma página de venda de domínio | Não | Descartado |
| PhraseKit | O endereço informado é de um assistente de escrita ainda não lançado | Não se aplica | Descartado |
| Filmit | `filmit.xyz` é uma produtora de vídeo; a ferramenta citada não foi identificada | Não se aplica | Falta o link certo |
| Shikumake, Captions Gen | Não encontrados ou sem acesso | Desconhecido | Os estilos citados (Slam, Bounce, Eerie) serão criados do zero |
| FX Master Premiere (do usuário) | Página do produto lida; formatos e termos não constam | **Não** (produto pago) | Importar a cópia do usuário, conforme os termos |

**Conclusão:** quase todo pacote "grátis" permite usar em vídeos, mas proíbe vir dentro de um programa. O caminho é: (a) efeitos, transições, legendas e sons **criados pelo AceClip**; (b) um importador para o que o usuário baixar ou comprar; (c) poucos pacotes CC0 empacotados, com licença conferida. Nenhuma compra é recomendada por enquanto, e não há preços conferidos.

### `.prfpset`
Fontes secundárias descrevem XML, às vezes compactado com gzip, com efeitos, parâmetros e keyframes; existe um leitor aberto no projeto [FilmCraft](https://github.com/storytold/filmcraft/pull/2719) (licença não conferida: não copiar). A Adobe não documenta o formato. Sem um arquivo real não dá para prometer quantos convertem: os candidatos são posição, escala, rotação e opacidade. Depende de amostras do usuário.

### Viabilidade no FFmpeg atual
Uma execução de 1 s em 1080p com imagem gerada, neste PC, só para saber se os filtros existem e a ordem de grandeza. **Não mede qualidade visual nem um projeto real.**

| Teste | Tempo |
|---|---|
| Transição básica (referência) | 0,4 s |
| Tremida, LUT `.cube`, fundo preto somado (screen) | 0,2 a 0,5 s |
| Glitch com RGB, giro, vídeo transparente por cima | 0,5 a 0,7 s |
| Chicote com desfoque | 1,4 s |
| Transição por expressão (forma livre) | 6,2 s, cerca de 15 vezes a básica |

Decisão: transições nativas do `xfade` combinadas com filtros; expressões só em casos escolhidos. O FFmpeg do app já tem 58 transições nativas, e usamos 15 (contando as direções).

**Segunda pesquisa (2026-12-22), a pedido do usuário:** pacotes CC0, CC BY, OFL e semelhantes, que podem ir dentro do AceClip, em `ASSETS_FONTES.md`.

## 3. Plano

Regras de todas as etapas: botão ou opção escolhida pelo usuário, nunca automático ao importar; um passo de desfazer; resultado editável; mídia original intacta; teste com exportação real; Gameplay sem mudança.

### Bloco A — Automações sem mudar o formato do projeto
| Etapa | Entrega | Como será conferida |
|---|---|---|
| 9.3 ✅ | **Cortar silêncios** (limite, duração mínima, margem e faixa de áudio, com prévia dos cortes) e o corte que fecha o espaço | Exportar arquivo com uma faixa e com jogo + microfone; sincronia medida; música, trilhas travadas, sobreposições e marcadores no lugar certo |
| 9.4 ✅ | **Cortes rápidos** (apagar à esquerda ou à direita do cursor, apagar fechando) e **atalhos definidos pelo usuário** | Teclas reais; conflitos de atalho recusados |
| 9.5 ✅ | **Abaixar a música na fala** e nivelar a voz | Níveis medidos no arquivo exportado |
| 9.6 ✅ | **Zoom automático e tremida** nos cortes ou falas fortes, com intensidade | Quadros exportados comparados |
| 9.7 ✅ | **Sons nos cortes** (regras e volume escolhidos) e mais sons gerados | Posição do som no arquivo exportado |
| 9.8 | Instalador **1.1.0** com o Bloco A | Testes do executável e do instalador |

### Bloco B — Preview e formato novo (uma só versão nova do projeto)
| Etapa | Entrega |
|---|---|
| 9.9 ✅ | **Preview que mostra os efeitos tocando** (trechos preparados em segundo plano) |
| 9.10 ✅ | Formato v10 com migração: efeitos por clipe, LUT, vídeos por cima, transições novas, legendas animadas e fotos. Só o arquivo: os recursos chegam nas etapas seguintes. A 1.0.0 não abrirá projetos salvos nele |
| 9.11 ✅ | Transições novas (chicote, giro, glitch, RGB, luz, distorção; o flash é o Clarão, da 6.4) com amostra visual e aplicação em lote |
| 9.12 ✅ | Legendas animadas: palavra por palavra, salto, batida, tremida, zoom, digitação, neon, mínima; tamanho, posição, sombra, espaçamento, velocidade e intensidade |
| 9.13 ✅ | Efeitos: tremida, glitch, VHS, desfoque, vinheta, LUT `.cube`, vídeo transparente ou de fundo preto |
| 9.14 ✅ | Fotos como clipes na timeline (JPG, PNG, WebP e BMP), várias de uma vez e com duração escolhida |

### Bloco C — Biblioteca e presets
| Etapa | Entrega |
|---|---|
| 9.15 ✅ | Presets `.acepreset`: salvar, editar, exportar e importar; combinações como Gaming Impact, Cinematic Hit, Glitch e Viral Captions |
| 9.16 ✅ | Importador de pastas: tipo, duração, resolução, transparência, duplicados, categoria, amostra; origem e licença por item no índice da Biblioteca; busca, filtros e favoritos |
| 9.17 ✅ | Pacotes conferidos, baixados só com autorização. **Sons, fontes, imagens paradas e 11 animações em pixel art feitos** (com busca, filtros e favoritos) |
| 9.18 | Conversor de `.prfpset` simples, se houver arquivos do usuário para medir |
| 9.19 ✅ | **Batidas da música** por botão: analisar, mostrar na timeline e encaixar cortes, zoom e sons nelas |
| 9.20 ✅ | Sugestões pelo conteúdo: transição conforme o movimento, palavras de ênfase, momentos de impacto; relatório final |
| 9.21 ✅ | Rampas de velocidade: modelos, curva editável, som sem mudar o tom |
| 9.22 ✅ | Ajustes do primeiro teste do usuário (ver `CHANGELOG.md`); as imagens e animações de efeito saíram da Biblioteca |
| 9.23 ✅ | Tela de enquadramento no estilo da Twitch: Cheia ou Empilhado, com caixas arrastáveis; formato v11 |
| 9.24 ✅ | Cheia mostra mais dos lados, com fundo borrado em cima e embaixo; formato v12 |
| 9.25 ✅ | 28 transições novas (43 no total): formas, cortinas, movimento, queima de filme, líquida e tinta |

### Decidido pelo usuário
- **Sincronização com a música volta como botão opcional** (2026-12-22): marcar as batidas de uma música e, por escolha, encaixar cortes, zoom e sons nelas (etapa 9.19). O Music Edits, a montagem automática e os modelos prontos continuam fora. O código antigo de análise está no Git antes de `fad41da`.

### Fora do alcance por enquanto
- Identificar quem fala e cortar entre câmeras: o modelo de fala atual não separa pessoas. Reavaliar depois do Bloco C.
- Cortar "ãh" com confiança: o reconhecedor costuma omitir essas palavras. Repetições e palavras transcritas ("tipo", "né") são viáveis e entram depois da 9.3.
- Abrir `.mogrt`, `.prproj`, `.aep` ou plugins da Adobe.
- Fogo, explosão, fumaça e sangue realistas gerados pelo app: dependem de vídeos importados.

## 9.13: desenho e medidas (2026-12-22, implementada)

Ordem: efeitos + LUT, depois vídeos por cima, depois animações da Brackeys. Custos em 1080p60 por 300 quadros, já com cerca de 0,7 s de leitura, medidos com outro programa usando o computador (aproximados).

- **Efeitos:** na tela já enquadrada e antes do fade; LUT junto da cor, antes das bordas. Ritmo contado por `source_start/speed + t`, para cortes e pedaços do preview emendarem. Força 0 = imagem original.
- **Tremida:** `perspective` com `eval=frame` (2,6 s). **Cores separadas:** `chromashift` (barato). **Desfoque:** `gblur`, com níveis por `enable` se houver keyframes.
- **Vinheta:** máscara `geq` de 256×144 ampliada (2,1 s); o filtro `vignette` por quadro custou 14 s.
- **Força do LUT:** máscara lisa com `eq=contrast=0:brightness=força-0.5:eval=frame` + `alphamerge` + `overlay` (3,2 s; 0, 50 e 100% saem 0, 127 e 255). `blend` com expressão custou 51 s.
- **Vídeo repetido do começo do arquivo:** lista `concat` com `duration` exata: 300 voltas sem erro, também com `-ss` no meio. `-stream_loop` volta sempre ao começo do arquivo e, com áudio mais longo, atrasa. `inpoint` ficou de fora: num arquivo sem quadro-chave ali, a lista começou no quadro errado. A lista precisa de `-seek_timestamp 1`: sem ele, a folga do começo do som AAC atrasa a imagem uns 21 ms. Cada volta dura quadros inteiros do projeto.
- **Transparência:** VP9 precisa de `-c:v libvpx-vp9` na entrada (o decodificador comum a perde); ProRes 4444, QuickTime RLE e PNG em MOV funcionam direto. VP8, com `libvpx`, também foi conferido.
- `OverlayCue.skipped` guarda quantos quadros já passaram; o `.cube` vai para a pasta de trabalho em todos os caminhos (partes, quadro parado, preview e amostras).
