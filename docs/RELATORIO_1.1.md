# Relatório final da expansão (rumo à 1.1.0)

Escrito em 2026-12-23, no fim da Etapa 9.20. Responde ao pedido de expansão de efeitos, biblioteca e automações, item por item. **Atualização da Etapa 9.25 (2026-12-23):** 28 transições novas (43 no total). Por decisão do usuário, os efeitos realistas que faltavam (fogo, fumaça, explosão, sangue) saíram da lista de pendências, e o instalador 1.1.0 fica por último.

**Atualização da Etapa 9.24 (2026-12-23):** fundo borrado em Cheia; o formato do projeto passou à versão 12.

**Atualização da Etapa 9.23 (2026-12-23):** o Gameplay Clips ganhou a tela de enquadramento (Cheia ou Empilhado); o formato do projeto passou à versão 11.

**Atualização da Etapa 9.22 (2026-12-23):** as 66 imagens paradas e as 11 animações citadas abaixo saíram da Biblioteca a pedido do usuário; ficaram 522 sons e 7 fontes. O histórico de cada etapa, com medidas e limites, está em `CHANGELOG.md`; o plano, em `EXPANSAO_1.1.md`.

**Situação:** o código está pronto e testado de forma automática. O instalador 1.1.0 foi gerado na Etapa 9.8 (`NOTAS_1.1.0.md`). O usuário usou o app à mão e aprovou as transições; o resto foi conferido por testes automáticos, salvo onde o CHANGELOG diz.

## 1. Recursos baixados e integrados

606 arquivos, cada um com autor, licença, link, data e SHA-256 em `resources/library/asset_manifest.json`. Fontes e critérios em `ASSETS_FONTES.md`.

| Tipo | Quantos |
|---|---|
| Sons | 522 |
| Imagens transparentes paradas (fumaça, fogo, raios, brilhos) | 66 |
| Animações em pixel art (explosão, impacto, vórtice, chamas) | 11 |
| Fontes | 7 |

Por licença: 588 CC0, 11 CC BY 4.0 (as animações de CodeManu, **com crédito obrigatório**), 5 OFL e 2 Apache 2.0. O manifesto só tem recursos que podem ser redistribuídos. O que é só do usuário fica no índice da Biblioteca dele, com origem e licença informadas por ele, e os arquivos não saem do lugar.

## 2. Estudados e refeitos com o motor do AceClip

Nada foi copiado: as ferramentas serviram de referência de comportamento, pelas páginas públicas.

| Referência | O que virou no AceClip |
|---|---|
| AEJuice, Motion Bro, Mister Horse (aplicar rápido, buscar, ver antes) | Biblioteca com busca, filtros, favoritos e amostra; presets `.acepreset`; transição em lote com amostra |
| StudioGlitch | Glitch, VHS e cores separadas, como efeito e como transição |
| PhraseKit, Captions Gen, Shikumake (estilos de legenda) | 6 animações, 11 modelos, palavra falada em destaque e palavras marcadas |
| gl-transitions e xfade-easing (MIT) | Só referência: as transições usam filtros do FFmpeg |

## 3. Incompatíveis, e por quê

| Recurso | Motivo |
|---|---|
| Pacotes da Sonniss, ProductionCrate, Mister Horse, AEJuice, Pixabay e Mixkit dentro do instalador | Os termos lidos proíbem redistribuir, ou não ficou provado que permitem. O usuário pode importar o que a licença dele permitir |
| Plugins e `.mogrt`, `.aep`, `.prproj` | Só funcionam nos programas da Adobe |
| `.prfpset` | Formato sem documentação da Adobe. **Não há conversor**: falta um arquivo real para medir (Etapa 9.18) |
| ActionVFX, Motion Bro | Os sites recusaram a leitura automática; termos não conferidos |
| CINEPUNCH, Filmit, PhraseKit como produto | Endereço à venda, ferramenta não identificada e serviço de outra natureza (detalhes em `EXPANSAO_1.1.md`) |

## 4. Recursos pagos

**Nenhuma compra é recomendada agora.** Os pacotes são feitos sobretudo para After Effects e Premiere, e nenhum foi testado no AceClip. Nada foi comprado nem assinado.

Preços lidos nas páginas oficiais em 2026-12-23, em "$", sem a página dizer a moeda:

| Produto | Preço visto | Serve no AceClip? |
|---|---|---|
| [AEJuice, assinaturas](https://aejuice.com/pricing/) | Creator $59, Pro $168 ou Studio $328 por ano | A página não diz se os arquivos funcionam como vídeo comum |
| [AEJuice, I Want It All](https://aejuice.com/) | Pagamento único. A página mostra $149 e $84, sem deixar claro qual vale: confira no carrinho | Idem |
| [Mister Horse](https://misterhorse.com/pricing) | $198 por ano ou $19,90 por mês; há plano grátis | **Não**: gera camadas do After Effects e do Premiere |
| [ProductionCrate](https://www.productioncrate.com/) | Preço da assinatura não aparece na página lida | Os vídeos (MOV com transparência, MP4) são de formatos que o AceClip lê, mas os termos pedem licença por escrito para plataformas de edição: pergunte antes |
| ActionVFX, Motion Bro | **Não conferido**: os sites recusaram a leitura | Desconhecido |

Se um dia faltar fogo ou explosão realista, o que procurar é vídeo com **transparência** (ProRes 4444 ou WebM) ou de **fundo preto**: os dois entram por Sobreposições → Vídeo….

## 5. Funcionalidades implementadas

✅ feito · 🟡 em parte · ❌ não feito

### Coleções
| Pedido | | Situação |
|---|---|---|
| VFX | ✅ | Feitos: tremida, glitch, VHS, desfoque, vinheta, tabela de cores e vídeo por cima. **Só como imagem parada:** fumaça, chama, raio, magia, partículas, clarão de tiro, anel de luz e um reflexo de lente. **Só em pixel art:** explosão, impacto, linhas de velocidade e fogo em movimento. Os que faltavam (realistas em movimento, sangue, HUD, ondas de choque, vazamento de luz) saíram do plano por decisão do usuário em 2026-12-23; um vídeo assim ainda pode ser posto por cima do clipe |
| SFX | ✅ | 522 sons mais 7 gerados pelo app. Pouco ambiente (3) e combate (10) |
| Transições | ✅ | 43 tipos, com líquida, formas por máscara e queima de filme. A de velocidade é imitada pelo Zoom rápido; não acelera os clipes |
| Legendas | 🟡 | 6 animações e 11 modelos. **Faltam** glitch na letra, animação de saída, tipografia livre e modelos com nome de podcast ou cinema (há Discreta e Mínima). O estilo vale para o projeto inteiro |

### Automações
Todas são botões, com escolha do usuário e um só Desfazer.

| Pedido | | Situação |
|---|---|---|
| Achar impacto e movimento | ✅ | **Sugestões…** (9.20), por regras de som e imagem |
| Sugerir efeitos pelo conteúdo | 🟡 | Transição, zoom com tremida e palavra de destaque. Não há entendimento da cena |
| Efeitos e sons nas batidas | ✅ | Zoom, tremida e sons (9.19) |
| Achar drops da música | ❌ | Nunca foi conferido em música real |
| Sons nos cortes, com regras | ✅ | 9.7. Não há som escolhido pelo movimento da câmera |
| Volume automático | ✅ | Abaixar a música na fala e nivelar a voz (9.5) |
| Recomendar transição pelos dois clipes | ✅ | Direção e duração; as que não cabem são encurtadas ou ficam de fora |
| Transições nas batidas | 🟡 | Encaixa os cortes na batida; a transição se põe depois |
| Tempo por palavra e correção à mão | 🟡 | Editar o texto apaga os tempos das palavras daquela legenda; a animação passa a estimar. A palavra marcada continua marcada |
| Palavras importantes | ✅ | Sugestão por regras simples, ou à mão na aba Legendas |
| Separar quem fala | ❌ | O modelo de fala usado não separa pessoas |
| Cortar silêncios | ✅ | 9.3 |

### Presets combinados
🟡 Juntam cor, efeitos, zoom e tremida, transição e legenda; há 6 prontos, todos editáveis. **Não levam** sons, rampas de velocidade (existem desde a 9.21, mas só no clipe), keyframes nem batidas. Dos exemplos pedidos existem Gaming Impact, Cinematic Hit, Glitch e Viral Captions; **não existem** Anime Impact, Dramatic Reveal, Velocity Edit nem Beat Sync.

### Importação
| Pedido | |
|---|---|
| Formatos, compatibilidade, amostras, lote, repetidos, transparência | ✅ |
| Categoria | ✅ pelo nome da pasta, ou escolhida |
| Duração e resolução | ✅ · quadros por segundo e canais de áudio não aparecem na janela ❌ |
| Origem e licença | ✅ informadas pelo usuário; o app não adivinha |
| Avisar o que não serve | ✅ |
| Converter formatos | ❌ GIF, HEIC e AVIF são recusados com aviso |

### Formatos
`.acepreset` próprio (`PRESET_FORMAT.md`). O projeto passou à versão 10 com migração desde a 1 e cópia do original; **a 1.0.0 não abre projetos salvos na versão 10**.

## 6. Testes

Suíte completa em 2026-12-23, sobre o código final: **2.266 testes passaram, nenhum falhou, 3 foram pulados** (um teste de regras foi atualizado depois, e esse grupo repetido).

| Grupo | Resultado |
|---|---|
| Regras e formatos | 1.683 passaram |
| Interface | 334 passaram |
| Com FFmpeg de verdade (importar, exportar, legendas, transições, sons, preview, Gameplay) | 249 passaram, 3 pulados |

Os três pulados dependem do que ainda não existe na 1.1.0: dois do executável gerado e um do instalador.

Um teste junta transição sugerida, zoom de impacto e palavra marcada, salva, reabre e exporta, com os três fundos de legenda.

### Conferência das sugestões (9.20)
- **Movimento conhecido:** 144 trechos montados com quadros reais, com um placar fixo por cima. 142 certos, 2 sem resposta, **nenhuma direção errada**.
- **Gravações reais:** 80 trechos espalhados em três gravações. Em 77 não houve direção clara; parte pode ser movimento que as regras não reconheceram. Em 57 cortes montados com essas gravações saíram **3 sugestões de transição** (a primeira versão da medição dava zero). **Espere poucas em gameplay.** Ninguém conferiu se as direções achadas estão certas.
- **Impactos:** 5 e 1 momentos em dois minutos de gravação. Se são os momentos certos, só quem jogou pode dizer.
- **Palavras:** regras conferidas com frases escritas para o teste, não com legendas reais.

### Conferência das rampas (9.21)
- **Imagem:** cada quadro exportado comparado com o quadro do arquivo que deveria aparecer, numa rampa de 1x a 4x e a 0,4x. Todos no lugar, também em partes, no preview e no quadro pausado.
- **Som:** bipes a até 40 ms do lugar, sem atraso acumulado e sem buracos nos cortes. Conferido com sons gerados no teste, **não de ouvido** com voz ou música.
- **Memória:** exportar um clipe de 10 minutos com rampa chegou a 82 MB no FFmpeg (42 MB sem ela), com imagem mínima.
- **Preview:** desvio do som de até 0,16 s com o player real.

### Desempenho medido (neste PC)
| O quê | Medida |
|---|---|
| Exportar 5 s em 1080p60 | 5,1 s sem efeito; 17,8 s com os seis efeitos juntos |
| 24 fotos de 24 megapixels | 10 s; pico de 2,0 GB de memória |
| Preparar os efeitos para o play | 0,25 a 0,7 s por segundo de vídeo |
| Ler 617 arquivos de uma pasta | cerca de 11 s |
| Achar as batidas de 3 minutos de música | cerca de 3 s |
| Sugestões de transição | de 2 a 2,5 s por corte, medido com outras tarefas rodando; em segundo plano, com barra de progresso e Cancelar |

## 7. Pendências e próximos passos

1. **Usar o app à mão** com um vídeo de verdade e anotar o que incomoda.
2. **9.8, instalador 1.1.0:** ✅ feito.
3. **9.18, `.prfpset`:** só com arquivos do usuário para medir.
4. Ideias não começadas, por ordem de proveito provável: estilo por legenda, sons dentro dos presets, transição por máscara.
5. Antes de divulgar o instalador: decidir como fornecer o código-fonte do FFmpeg e do Qt (`DECISIONS.md`, 8.2).
