# Changelog

## 1.1.0 — 2026-12-23

Resumo para quem usa: `NOTAS_1.1.0.md`.

### Fase 9 — Etapa 9.8 (instalador 1.1.0)
- Versão 1.1.0. Os dados da 1.0.0 continuam no lugar.
- O registro interno (log) mostra a versão certa do programa; antes, dizia "desconhecida" ou um número antigo.
- O teste do instalador também procura a pasta e o atalho do AceClip antes de rodar: um aplicativo empacotado pode ler uma cópia do registro sem a instalação verdadeira, e o teste apagaria o atalho do usuário.

- **Gameplay Clips** agora se chama **Modo vertical (Twitch, TikTok, Shorts)** na tela inicial. Só o nome mudou; os textos abaixo e o código ainda usam o antigo.

### Fase 9 — Etapa 9.25 (Mais transições: de 15 para 43)
- 28 transições novas. A janela **Ver amostras…** mostra todas separadas em grupos, com rolagem; a lista do painel do clipe segue a mesma ordem:
  - **Básicas:** Preto e branco, Granulado.
  - **Movimento:** Cobrir, Revelar, Zoom rápido, Tremida, Virar, Espremer, Partir ao meio.
  - **Cortinas:** Limpar suave, Diagonal, Ponteiro, Portas abrindo, Portas fechando, Persiana, Vento.
  - **Formas:** Círculo fechando, Janela, Losango, Coração, Estrela, Xadrez, Bolinhas, Espiral.
  - **Luz, líquido e falhas:** Queima de filme, Líquida, Tinta, TV desligando.
- Têm direção: Cobrir, Revelar, Limpar suave, Persiana, Vento e Líquida (além das cinco de antes).
- Tudo desenhado pelo próprio AceClip; nenhum arquivo foi baixado.
- **Formato:** continua a versão 12, que passou a aceitar os tipos novos. Projetos existentes não mudam.
- Conferido na exportação real, deitado e em pé: começo e fim limpos, vizinhos intactos, preview igual ao vídeo final, cor e brilho no lugar.
- Limites: a primeira abertura das amostras de um corte leva cerca de 25 s para gerar todas (aparecem aos poucos; depois ficam no cache). "Zoom rápido" imita a aceleração com movimento e desfoque; não muda a velocidade dos clipes.

### Fase 9 — Etapa 9.24 (Cheia com fundo borrado)
- Na tela de enquadramento, a caixa de **Cheia** passa do que cabe na tela: ao chegar na altura da gravação, continua alargando até mostrar a imagem inteira. O que sobra em cima e embaixo (ou dos lados, num projeto deitado) recebe a própria imagem **borrada**, tirada do meio da parte escolhida.
- Voltando a caixa para perto do tamanho que cobre a tela, ela encaixa e o fundo sai.
- Caixa **Fundo borrado** no Enquadramento do painel do clipe: liga e desliga em qualquer clipe de vídeo ou foto, em qualquer formato. Nada muda sozinho em clipes que já existem.
- **Formato do projeto: versão 12.** Os anteriores abrem com o fundo desligado (bordas pretas, como antes).
- Conferido na exportação real, pela cor: fundo com zoom fixo e animado, zoom 100%, transição e quadro parado.
- Limites: tocando na tela de enquadramento, o borrão é uma aproximação; pausado, é o da exportação. A intensidade é fixa. A caixa sempre usa a altura toda antes de alargar.

### Fase 9 — Etapa 9.23 (Tela de enquadramento, no estilo do editor de clipes da Twitch)
- No Gameplay Clips, o preview mostra a **gravação inteira** à esquerda, com caixas no que aparece, e o **resultado em pé** à direita. Parado ou tocando.
- **Cheia:** uma caixa; arraste para escolher a parte, puxe um canto para aproximar. **Empilhado:** duas caixas (a webcam em cima, o jogo embaixo); a alça entre as partes muda quanto cada uma ocupa. As caixas mantêm a proporção do lugar delas: nada estica, e elas não saem da gravação.
- Dá para escolher **antes de criar o clipe**, até durante a análise: "Criar clipe com os marcados" usa a escolha. Clicar num destaque da lista mostra o momento dele. Sem mexer em nada, o clipe sai pelo centro, como antes.
- Depois, a edição vale para **Todos os clipes** da gravação (marcado no Gameplay) ou só para o do cursor. Cada arraste é um Desfazer.
- **Ampliar** esconde os painéis dos lados. O botão **Enquadrar** liga e desliga a tela em qualquer projeto; os projetos em pé já abrem com ela.
- Zoom, tremida, efeitos, transições, velocidade e legendas funcionam por cima do empilhado.
- **Formato do projeto: versão 11.** Projetos antigos abrem e são convertidos ao salvar, com uma cópia do original ao lado.
- Conferido na exportação real, pela cor de cada parte: posição, divisão, zoom animado, velocidade, transição entre os dois modos e outro formato de tela.
- Limites: com o vídeo tocando, o resultado mostra só o enquadramento. Cor, efeitos, fades, transições, legendas, imagens e vídeos por cima e o zoom sobre um clipe empilhado aparecem ao pausar; para vê-los tocando, desligue **Enquadrar** (os projetos em pé abrem com ele ligado). Em Cheia, a aproximação vai até 400%, e numa gravação ultralarga (21:9) sobra uma faixa preta fina. Só dois recortes, sempre um em cima do outro. O lugar da webcam é lembrado até fechar o programa.

### Fase 9 — Etapa 9.22 (Ajustes do primeiro teste do usuário)
- **Q agora divide** o clipe em dois no cursor, sem apagar nada (S e Ctrl+B continuam). "Apagar à esquerda" passou para **Shift+Q**; W segue apagando à direita. Quem trocou as teclas mantém as suas.
- **Arrastar e soltar:** arquivos do Windows em qualquer lugar da janela (importa; um `.aceclip` abre), e arquivos, itens da aba Mídia e da Biblioteca direto na timeline, no ponto do mouse, com encaixe (Alt: sem encaixe). O que cairia em cima de outro clipe entra logo depois dele. Uma soltura, um Desfazer.
- **Legenda adiantada depois de música ou som de jogo:** quando havia música ou som de jogo antes da voz, a primeira frase aparecia no começo do som. Com voz sintética sobre som de jogo, a primeira palavra saía 3,5 s adiantada (5 s de som antes) e 11 s (14 s de som); agora fica a até 0,2 s. As palavras do meio ainda erram, em média, 0,2 a 0,8 s. **Gere as legendas de novo** nos projetos antigos; a gravação é transcrita mais uma vez.
- Botão **Transições…** na timeline: abre as amostras no corte mais perto do cursor (ou do clipe selecionado). As transições já existiam, mas só no painel do clipe.
- Play/Pause mostra só o ícone.
- **Saíram da Biblioteca** as 66 imagens paradas e as 11 animações de efeito, a pedido do usuário. As abas Imagens e Vídeos ficam para os arquivos do usuário. Projetos que já usavam uma delas continuam com a cópia guardada.
- Limites: acertar as legendas leva alguns segundos a mais por trecho com som antes da fala (cerca de 30 s medidos para 2 minutos difíceis de uma live, com placa de vídeo), com teto de 4 minutos por gravação: numa live inteira na timeline, ou sem placa de vídeo, os trechos que faltarem ficam como estavam, e gerar de novo continua daí. Em abertura só com música ou jogo, o modelo ainda pode **inventar** uma frase que ninguém falou: na live de teste, a dos 6,6 s só apareceu ouvindo o trecho inteiro, e o tempo dela não mudou. O arraste foi testado com eventos do Qt, não com o mouse vindo do Explorador.

### Fase 9 — Etapa 9.21 (Rampas de velocidade)
- Botão **Rampa…** ao lado da Velocidade, no painel do clipe: a velocidade muda de forma suave dentro do próprio clipe, de 0,25x a 4x, na imagem e no som vinculado. O tom da voz não muda.
- **Modelos:** Acelerar, Frear, Lento no meio, Rápido no meio e Lento no cursor. Você define quanto é "lento" e quanto é "rápido".
- **Curva editável:** arraste os pontos, clique duas vezes para criar (até 10), Delete para apagar, ou digite posição e velocidade. Os modelos ocupam uma parte proporcional do clipe: num clipe longo, divida antes o trecho. A janela mostra a duração antes e depois. Nada muda até **Aplicar**, e um Desfazer volta tudo.
- **O que vem depois anda junto** (opção marcada na janela): clipes seguintes das mesmas trilhas, sobreposições e marcadores depois do clipe. Desmarcada, a câmera lenta é cortada onde começa o clipe seguinte, e a janela diz quanto fica de fora. Clipes soltos em outras trilhas não se movem: música, Sons nos cortes, vídeo numa trilha de cima. Faça a rampa antes de pôr os sons.
- Dividir e aparar mantêm a curva. Legendas, batidas, silêncios, sugestões, keyframes, ondas e miniaturas acompanham. Escolher uma velocidade fixa ou **Remover rampa** tira a curva.
- Conferido na exportação real, quadro a quadro, também em partes, com cortes no meio, no preview e no quadro pausado. O som ficou a até 40 ms do lugar, sem atraso acumulado nem buracos nos cortes.
- Limites: ao tocar no preview, o som acompanha em pequenos degraus e pode ficar até cerca de 0,16 s fora da imagem (a exportação não tem isso). Em trechos muito rápidos, sons de poucos milésimos podem sumir, como já acontecia em 4x fixo. Tons puros e longos podem oscilar um pouco de volume nas mudanças de ritmo. A câmera lenta repete quadros: grave em 60 fps para ficar lisa. Mudar a rampa tira as transições ligadas ao clipe. Fotos não têm rampa, e os presets não a guardam. Projetos da versão 10 salvos em versões de desenvolvimento antes desta etapa não abrem (nenhum instalador saiu com ela).
- Ao testar com a 1.0.0 ainda instalada: as duas usam os mesmos dados. Se a 1.0.0 alterar a Biblioteca, ela regrava a lista sem os vídeos, favoritos e licenças postos pela versão nova.
- **Corrigido na velocidade fixa:** o som exportado saía adiantado (em média 27 ms em 0,75x, 39 ms em 0,5x e 100 ms em 0,25x), desde a 1.0.0. Agora a média fica a menos de 15 ms do lugar, também depois de um corte. Projetos antigos ganham a correção ao exportar de novo.

### Fase 9 — Etapa 9.20 (Sugestões e relatório final)
- Botão **Sugestões…** na timeline, com três tipos. Cada um mostra uma lista com o motivo; você marca o que quer, vê antes e aplica num só Desfazer. Nada entra sozinho.
  - **Transições conforme o movimento:** olha a imagem perto de cada corte. Os dois lados correndo para o mesmo lado viram Chicote; só um, Deslizar. Sem movimento claro, a sugestão é o corte seco.
  - **Zoom nos momentos de impacto:** sons muito acima do normal, mais fortes quando a imagem também muda de repente.
  - **Palavras importantes nas legendas:** no máximo uma por legenda: número, exclamação, palavra forte de uma lista curta ou palavra dita mais alto.
- Aba **Legendas**, botão **Destacar**: marca ou desmarca à mão qualquer palavra da legenda. A cor é escolhida em **Estilo…** (Palavras marcadas). Ao corrigir o texto, a marca segue a palavra.
- Relatório final da expansão em `RELATORIO_1.1.md`.
- Conferido na exportação real: transição sugerida, zoom e palavra marcada no mesmo vídeo, depois de salvar e reabrir, com os três fundos de legenda.
- Limites: são regras simples de som, imagem e palavras, não entendimento da cena. Em gameplay com a imagem quase parada saem poucas transições. "Gerar da fala" de novo troca as legendas e apaga as marcas. Projetos da versão 10 salvos em versões de desenvolvimento antes desta etapa não abrem (nenhum instalador saiu com ela).

### Fase 9 — Etapa 9.19 (Batidas da música, por botão)
- Botão **Batidas…** na timeline: ouve uma música que já está nela, mostra o andamento e desenha as batidas como linhas. Nada é analisado ao importar e nada aparece sem o botão.
- **Correções:** ×2, ÷2, meia batida, ajuste em milissegundos ou andamento digitado. Dá para usar uma batida a cada 2, 4 ou 8, a partir da que você escolher. As correções ficam salvas no projeto; a escolha de quantas em quantas vale até fechá-lo.
- As linhas acompanham o clipe da música (corte, posição e velocidade), e os outros clipes grudam nelas ao arrastar.
- **Encaixar os cortes que já existem** (desmarcado): cada corte anda até a batida mais próxima, com prévia e um só Desfazer. Um clipe cresce o que o outro diminui; o vídeo não muda de duração, nenhum corte é criado e o som vinculado vai junto.
- **Zoom e tremida** e **Sons nos cortes** ganharam "Nas batidas da música". O tempo mínimo dessas janelas não vale para as batidas.
- Conferido na exportação real, com música gerada no teste: a imagem troca e o zoom chega ao pico a até 1 quadro da batida. Depois de ×2 ou ÷2, as linhas continuam a até 1 quadro no fim de 3 minutos, e um vídeo de 3 minutos com zoom e som em cada batida exporta com a duração certa. Uma música de 3 minutos é lida em cerca de 3 s; depois fica guardada.
- Limites: o andamento pode sair pela metade ou em dobro (use ×2 ou ÷2, que passam a usar batidas iguais entre si: numa música que muda de andamento, prefira “Uma a cada 2”); o começo do compasso não é detectado; um corte sem sobra nos arquivos fica onde está, e a janela diz quantos. Zoom e sons já postos não acompanham um corte encaixado depois. Ao reabrir o projeto, as linhas voltam pelo botão. Até 60 minutos por música.

### Fase 9 — Etapa 9.16 (Importar pastas na Biblioteca)
- Botão **Pasta…** na Biblioteca: lê uma pasta inteira, com as subpastas, e mostra sons, imagens, vídeos e fontes com duração, resolução e canal de transparência, com amostra ou "Ouvir". Nada entra sem clicar em Adicionar. Fechar a janela cancela a leitura.
- **Repetidos** vêm sem marca, com o motivo: conteúdo igual ao de um item da Biblioteca ou da mesma pasta, ou outra fonte da mesma família.
- **Categoria** pelo nome da subpasta ou uma só para todos; **autor, licença, link e crédito** informados por você. O AceClip não adivinha a licença: só avisa se há um arquivo que parece falar dela.
- **Dados…** corrige categoria, autor e licença de um ou mais itens seus. **Tirar** aceita vários (Ctrl, Shift ou Ctrl+A), com confirmação.
- Os seus vídeos ganharam amostra na Biblioteca. A busca também acha pela licença e pela palavra "transparente".
- No painel, a lista e os botões ficam sempre à vista em janelas baixas; só os detalhes rolam.
- Um índice estragado da Biblioteca não é mais apagado pela gravação seguinte: fica guardado ao lado.
- Medido: 617 arquivos pequenos em cerca de 11 s, sem travar a janela.
- Limites: 3.000 arquivos novos por leitura; depois de adicionar, ler a pasta de novo traz os seguintes. "Canal de transparência" quer dizer que o arquivo tem o canal, não que haja algo transparente. Os arquivos ficam onde estão; se a pasta mudar de lugar, aparecem como não encontrados. Atalhos de pasta e itens ocultos são pulados.

### Fase 9 — Etapa 9.15 (Presets)
- Botão **Presets…** na barra da timeline: aplica de uma vez cor, efeitos, zoom e tremida, transição e estilo das legendas. Cada parte tem uma caixa para desmarcar, e vale para o clipe selecionado ou para todos os clipes de uma trilha. Antes de aplicar, a janela diz o que vai mudar e o que não cabe. Um desfazer volta tudo.
- Seis prontos: **Gaming Impact**, **Cinematic Hit**, **Glitch**, **Viral Captions**, **Fita antiga** e **Vlog suave**. Usam só ajustes do AceClip, sem sons nem arquivos.
- **Salvar novo…** guarda os ajustes do clipe selecionado e, se você escolher, o estilo das legendas; dá para editar, duplicar, apagar, **exportar** e **importar** arquivos `.acepreset` (`docs/PRESET_FORMAT.md`). Editar um do AceClip cria uma cópia sua.
- O arquivo exportado não leva caminhos deste computador. Tabela de cores e fonte sua não vão dentro dele: a mensagem diz quais levar junto.
- Avisos e perguntas do app agora mostram nomes de arquivos sempre como texto puro.
- Limites: o estilo das legendas vale para o projeto inteiro. Um preset não guarda keyframes (fica o valor no cursor), enquadramento, velocidade, volume, sons nem sobreposições. Clipes com zoom já animado só mudam com a opção de trocar.

### Fase 9 — Etapa 9.14 (Fotos como clipes)
- **Importar mídia** aceita fotos **JPG, PNG, WebP e BMP**, reconhecidas pelo conteúdo (um PNG chamado `.jpg` abre). As do celular entram em pé.
- Na timeline, uma foto é um clipe comum: aparar, dividir, enquadramento e zoom com keyframes, cor, efeitos, fades e transições. Entra com 5 s, depois da última imagem da trilha de vídeo, e as bordas esticam para os dois lados.
- Várias mídias de uma vez: marque com Ctrl, Shift ou Ctrl+A e clique em Adicionar. Entram na ordem da lista, num só desfazer. O campo **Duração de cada foto** aparece quando há fotos marcadas. Remover também vale para várias.
- No play, a foto aparece nos trechos preparados; enquanto não ficam prontos, ou com "Efeitos ao tocar" desligado, aparece sem efeitos.
- Em **Sobreposições**, o botão Vídeo… não oferece mais GIF (nunca foi aceito) e recusa fotos, apontando para Imagem….
- Medido: 24 fotos de 24 megapixels, 24 s em 1080p30, exportadas em 10 s com pico de 2,0 GB de memória; de 48 megapixels, 15 s e 1,7 GB. Fotos grandes ocupam mais do limite de cada parte da exportação.
- Limites: GIF, HEIC e AVIF são recusados (converta para JPG ou PNG). O perfil de cor da foto (ex.: Display P3 do iPhone) é ignorado. As partes transparentes ficam pretas; para pôr uma imagem sobre o vídeo, use Sobreposições. Conferido só com fotos geradas, inclusive com giro EXIF e com uma segunda imagem dentro do JPG; nenhuma foto real de celular foi testada.

### Fase 9 — Etapa 9.13 (Efeitos nos clipes e vídeos por cima)
- No painel do clipe, seção **Efeitos**: **Tremida**, **Glitch**, **VHS**, **Desfoque**, **Vinheta** e **Tabela de cores (.cube)**, cada um com força e keyframes, no clipe ou em todos da trilha. Nada entra sozinho, e cada mudança é um passo de desfazer.
- Aba **Sobreposições**, botão **Vídeo…**: põe um vídeo por cima do projeto, transparente (WebM VP8/VP9, MOV ProRes 4444, QuickTime RLE ou PNG) ou de fundo preto, com **Somar a luz**. Dá para escolher o tempo, o ponto do arquivo, repetir, cobrir a tela, posição, tamanho e opacidade.
- A Biblioteca ganhou **Vídeos**, com 11 animações em pixel art (explosão, impacto, vórtice, chamas, anéis e outras) de CodeManu, **com crédito obrigatório** (CC BY 4.0). Você também pode guardar os seus vídeos de efeito ali.
- Tudo aparece na exportação, no quadro pausado e com o vídeo tocando (nos trechos preparados).
- Corrigido: na janela de uma imagem por cima, o campo da altura se chamava "Tamanho da letra".
- Medido em 1080p60, exportação inteira de 5 s: 5,1 s sem efeito; tremida 7,0; glitch 6,0; VHS 11,5; desfoque 6,0; vinheta 5,2; tabela de cores até 8,5; os seis juntos 17,8. Em outra medição (3,9 s sem nada), um vídeo por cima levou de 6,5 a 12,4 s, este cobrindo a tela e somando a luz.
- Limites: o vídeo por cima não tem som. O chiado do VHS muda de desenho ao dividir o clipe. "Em todos os clipes" (da trilha) não copia os keyframes. As animações da Biblioteca são de pixel art: não há fogo nem explosão realistas.

### Fase 9 — Etapa 9.12 (Legendas animadas)
- Na janela **Estilo das legendas**, seis animações: **Palavra por palavra**, **Salto**, **Batida** (pulsa a cada palavra falada), **Tremida**, **Zoom** e **Digitação**, com velocidade e intensidade. O padrão continua sem animação, e nada muda sem **Aplicar** (um passo de desfazer).
- Ajustes finos: tamanho, altura, espaço entre letras, brilho de neon e sombra. Seis modelos prontos novos: Palavra por palavra, Batida, Salto, Neon, Máquina de escrever e Mínima.
- A janela mostra uma **amostra animada**, com uma legenda do projeto sobre a imagem dela, no mesmo desenho da exportação.
- As animações aparecem na exportação, no quadro pausado e com o vídeo tocando (nos trechos preparados). Cortar o clipe no meio de uma legenda não recomeça a animação.
- Corrigido: depois de um corte no meio de uma legenda, a palavra falada deixava de ficar em destaque.
- Medido: 1 hora de legendas tremendo (49 mil eventos) soma cerca de 0,1 s a cada 900 quadros; o neon em 1080×1920, 0,2 s a cada 300 quadros.
- Limites: o estilo e a animação valem para todas as legendas do projeto. Em legendas com o texto editado não há o tempo de cada palavra: o ritmo é estimado pelo tamanho das palavras. O brilho não aparece com a caixa escura. Se duas pessoas falam ao mesmo tempo, as legendas se empilham sem brilho e, no meio da tela, sem salto, tremida nem ajuste de altura enquanto dividem a tela.

### Fase 9 — Etapa 9.11 (Transições novas)
- Seis transições novas no painel do clipe: **Chicote**, **Giro** (anti-horário ou horário), **Glitch**, **Cores separadas (RGB)**, **Luz** e **Distorção**. Com o Clarão, que já existia, são 15 tipos. Valem na exportação, no quadro pausado e com o vídeo tocando (nos trechos preparados).
- Botão **Ver amostras…**: abre uma janela com todas as transições se mexendo, feitas com as imagens do próprio corte. Marcar uma não muda nada; **Usar neste corte** ou **Usar em todos os cortes** aplica, num passo de desfazer.
- **Em todos os cortes** funciona com os tipos novos.
- Medido (sintético, 1080p, 4 s com uma transição de 0,5 s): de 0,9 a 1,2 s com os tipos novos, contra 0,9 s com Esmaecer. As 15 amostras ficaram prontas em 6,5 s, e em 9,5 s com uma gravação real de 1080p. Se alguma falhar, a janela avisa.
- Limites: as amostras aparecem mesmo num corte onde a transição não cabe (o aviso vem ao aplicar) e têm duração fixa, não a do painel. O som continua cortando seco.

### Fase 9 — Etapa 9.10 (Formato novo do projeto)
- O projeto passa a ser gravado no **formato 10**, pronto para guardar efeitos por clipe, transições novas, legendas animadas, vídeos por cima e fotos. Cada recurso aparece no app na sua etapa (9.11 a 9.14).
- Projetos antigos abrem iguais. Ao salvar por cima, o arquivo antigo fica guardado como `<nome>.v9-backup.aceclip`. O AceClip 1.0.0 não abre projetos salvos no formato novo e avisa que é preciso atualizar.
- Corrigido: um projeto recuperado de uma queda da versão anterior era salvo no formato novo sem guardar a cópia do arquivo antigo.

### Fase 9 — Etapa 9.9 (Efeitos durante o play)
- Cor, zoom, tremida, fades, transições, legendas com estilo, textos e imagens por cima agora aparecem **com o vídeo tocando**. O AceClip prepara em segundo plano os próximos 30 segundos; enquanto um trecho não fica pronto, aparece o vídeo original, e o play nunca espera.
- Caixa **Efeitos ao tocar** no preview, para desligar num computador lento. O vídeo exportado não muda.
- Os trechos preparados ficam no cache, com limite de 512 MB, e saem em Limpar cache.

### Fase 9 — Etapa 9.7 (Sons nos cortes)
- Botão **Sons nos cortes…** na timeline: escolha um som da Biblioteca, ou vários para se alternarem, e onde (todos os cortes, só com ou só sem transição, marcadores). Há busca, categorias, favoritos, Ouvir, volume, tempo mínimo entre sons e ajuste fino.
- O **ponto forte** do som cai em cima do corte: um whoosh começa antes, um impacto começa nele. Sons sem esse ponto informado começam no corte.
- Os sons vão para uma trilha própria e não esticam o vídeo. Um só Desfazer tira os clipes e as mídias. Repetir não duplica, e **Tirar os sons marcados** limpa a timeline.
- Três sons novos gerados pelo AceClip: Whoosh curto, Subida curta e Queda grave.
- **Música e voz** não sugere mais abaixar trilhas que só têm sons curtos.

### Fase 9 — Etapa 9.6 (Zoom e tremida)
- Botão **Zoom e tremida…** na timeline: a imagem cresce e volta, treme, ou os dois, **nos cortes** e/ou **quando o som fica forte** na trilha escolhida. Você define intensidade, duração e tempo mínimo entre efeitos. A timeline mostra em dourado onde acontece, e um Desfazer volta tudo.
- A tremida não cria bordas pretas: a imagem cresce um pouco enquanto treme.
- O resultado são keyframes de zoom e foco comuns. Clipes já animados não mudam, a menos que se marque Substituir; **Voltar ao enquadramento fixo** tira os keyframes da trilha.
- Ainda não aparece durante o play, só com o vídeo pausado e na exportação.

### Fase 9 — Etapa 9.5 (Música e voz)
- Botão **Música e voz…** na timeline: você diz qual trilha é a voz e quais abaixam. **Abaixar a música na fala** (quanto, tempo de descida e de volta, pausa mínima) e **Nivelar o volume da voz** (cada frase no mesmo nível) podem ser usados juntos ou separados. A timeline mostra em dourado onde a música abaixa, e um Desfazer volta tudo.
- O resultado são keyframes de volume comuns, que podem ser editados. Clipes que já têm keyframes não mudam, a menos que se marque Substituir. **Voltar ao volume fixo** tira os keyframes das trilhas escolhidas.
- Faça os cortes antes: a música não é cortada junto com a fala. Se cortar depois, refaça com Substituir.
- Corrigido: a exportação falhava com cerca de 100 keyframes ou mais no mesmo clipe (volume, cor ou enquadramento).
- O volume animado muda a cada 5 ms na exportação, e a timeline continua leve com milhares de keyframes.

### Fase 9 — Etapa 9.4 (Cortes rápidos e atalhos)
- **Apagar à esquerda (Q)** e **à direita (W)** do cursor, e **Apagar e juntar (Shift+Del)**: no vídeo principal, o espaço fecha e som, marcadores, textos, imagens e legendas acompanham. Num vídeo por cima ou numa música, só o clipe muda, e a barra avisa. Um Desfazer volta tudo. O Del continua deixando o espaço.
- **Editar › Atalhos do teclado…**: uma tecla por ação, com Tirar, Padrão e Restaurar todos. Teclas reservadas ou já usadas são recusadas, dizendo por quem.
- A barra da timeline passou a ter duas linhas, e as teclas aparecem na dica de cada botão.
- As configurações passam para a versão 3 ao salvar; a 1.0.0 não lê esse arquivo e usa os padrões, sem apagá-lo.

### Fase 9 — Etapa 9.17, imagens de efeito
- A Biblioteca vem com **66 imagens transparentes** (brilhos, fumaça, raios, impactos, chamas, símbolos) do Brackeys VFX Bundle, CC0, sem crédito obrigatório. São paradas, não animadas.
- **Pôr por cima do vídeo** com uma delas já sugere o centro, 45% do tamanho e 1 segundo; tudo pode ser mudado na janela antes de aplicar. As suas imagens continuam como antes (no canto, até o fim).
- A imagem escolhida na Biblioteca mostra uma amostra, também nas suas.

### Fase 9 — Etapa 9.17, antecipada (sons e fontes com licença permissiva)
- A Biblioteca vem com **522 sons** (whooshes, impactos, subidas, explosões, interface, teclado, glitch, 2 músicas e outros) e **7 fontes** (Bebas Neue, Bangers, Poppins, Creepster, Press Start 2P, Luckiest Guy e Permanent Marker). Podem ser usados em vídeos comerciais, sem crédito obrigatório no vídeo.
- Busca sem diferenciar acentos, categorias, favoritos, e autor, licença e origem do item escolhido. As fontes mostram uma amostra.
- As fontes novas aparecem no estilo das legendas e nos textos por cima do vídeo.
- Créditos de cada item em `licenses\CREDITOS_DA_BIBLIOTECA.txt`; Ajuda › Sobre atualizado.
- Nada é posto no projeto sozinho.

### Fase 9 — Etapa 9.3 (Cortar silêncios)
- Botão **Cortar silêncios…** na barra da timeline: escolhe as trilhas de áudio a ouvir, o limite de volume, a pausa mínima e a folga. Antes de aplicar, mostra quantas pausas saem, a duração final e os trechos em vermelho na timeline. Nada é cortado sem o botão Cortar, e um Desfazer volta tudo.
- O corte fecha o espaço: vídeo e som vinculado andam juntos, músicas soltas seguem inteiras (ou são cortadas junto, por opção), e marcadores, textos, imagens e legendas acompanham. Trilha travada que teria de mudar recusa a operação, dizendo qual é.
- Opção de suavizar o som nas emendas, ligada por padrão nessa janela.

### Fase 9 — Etapa 9.2 (retirada do Music Edits)
- Saíram, a pedido do usuário: o cartão Music Edits, "Analisar música", "Ajustar batidas…", "Montar nas batidas…", "Nova variação da montagem" e o botão Batidas da timeline. A ideia dos modelos prontos também foi abandonada.
- Continuam: músicas na timeline com volume, fades e forma de onda, os sons da biblioteca e o Gameplay Clips, sem mudança.
- Projetos salvos antes continuam abrindo, com os cortes já feitos; só os ajustes de batida são ignorados.

### Fase 9 — Etapa 9.1 (Projeto de vídeo, Play/Pause e atalhos)
- Tela inicial com três cartões: Projeto de vídeo (o editor livre, no lugar do botão Novo projeto), Gameplay Clips e Music Edits.
- O botão do preview agora se chama Play e Pause.
- Dividir (S, e também Ctrl+B) e Play/Pause (Espaço) funcionam no editor inteiro, sem precisar clicar antes na timeline, e aparecem no menu Editar. Dentro de um campo de texto, as teclas continuam escrevendo. Dividir sem clipe sob o cursor explica o motivo.

### Fase 8 — Etapa 8.6 (fechamento da Fase 8)
- ROADMAP: Fase 8 concluída, com o que não entrou, o que não foi conferido à mão e a decisão pendente sobre o código-fonte do FFmpeg e do Qt.
- README e documentos técnicos atualizados para a 1.0.0. O programa não mudou.

## 1.0.0 — 2026-12-22

Primeira versão com instalador. Resumo para quem usa: `NOTAS_1.0.0.md`.

### Fase 8 — Etapa 8.5 (release)
- Versão 1.0.0, com a marcação `v1.0.0` no Git local. Nada foi publicado.

### Fase 8 — Etapa 8.4 (teste em outro PC)
- Versão 0.9.0, para teste fora do PC de desenvolvimento, com um roteiro (`docs/TESTE_EM_OUTRO_PC.md`).
- Um teste confere que toda DLL usada pelo app e pelo FFmpeg vai junto ou faz parte do Windows.

### Fase 8 — Etapa 8.3 (instalador)
- `AceClip_Setup.exe` (Inno Setup, 105 MB, em português): instala sem administrador, cria o atalho no menu Iniciar e, se marcado, na área de trabalho, e abre arquivos `.aceclip` com dois cliques.
- Atualizar ou desinstalar com o AceClip aberto pede para fechá-lo antes. Desinstalar preserva configurações, cópias de recuperação, biblioteca, modelos e projetos.
- `scripts\build_installer.py` gera o instalador e mostra o SHA-256.

### Fase 8 — Etapa 8.2 (licenças e avisos de terceiros)
- O executável leva a pasta `licenses\`: avisos de terceiros em português (FFmpeg, Qt/PySide6, Python, bibliotecas, fonte Anton), as versões exatas do build com o link do código-fonte do FFmpeg e os textos das licenças (GPL-3.0, LGPL-3.0, PSF, MIT).
- Novo menu Ajuda › Sobre o AceClip…, com a versão, a licença e o botão Abrir licenças.
- A versão do AceClip passa a ficar só em `app/__init__.py`.

### Fase 8 — Etapa 8.1 (o executável roda sozinho)
- O `AceClip.exe` usa o FFmpeg da própria pasta (`ffmpeg\`), sem precisar de FFmpeg instalado no Windows; o log diz qual FFmpeg foi usado.
- Abrir um arquivo `.aceclip` passado ao programa (dois cliques, quando o instalador associar a extensão) abre o projeto.
- Ícone próprio do AceClip na janela e no executável; versão nas propriedades do arquivo.
- `scripts\build.ps1` agora chama `scripts\build.py`: copia o FFmpeg (recusando builds sem os filtros necessários), apaga a pasta de trabalho e não para mais quando a saída é redirecionada.

### Fase 7 — Etapa 7.7 (fechamento da Fase 7)
- Teste de ponta a ponta da fase com os serviços reais: o app abre depois de uma queda, apaga a sobra de uma exportação interrompida, oferece e recupera a cópia do projeto, atualiza a cópia ao editar, salva em segundo plano (a cópia sai), exporta pela placa e pelo processador, limpa o cache e fecha sem deixar cópia, registro ou sobra.
- ROADMAP: Fase 7 concluída, com o que não entrou, o que foi medido, o que não foi conferido à mão e a dívida técnica.

### Fase 7 — Etapa 7.5 (abrir e salvar sem travar a janela)
- Abrir e salvar projetos não travam mais a janela: a leitura e a gravação rodam em segundo plano, com “Abrindo…”/“Salvando o projeto…” na barra de status. Num disco de rede que não responde, a janela continua usável enquanto o Windows espera (~21 s).
- Enquanto abre ou salva, as ações de projeto ficam desligadas; uma edição feita durante o salvamento continua marcada como não salva; fechar, trocar ou criar projeto espera o salvamento terminar; editar o projeto atual enquanto outro abre faz o app perguntar de novo antes de trocar.
- Proxies ficam fora da Fase 7: o preview já pula e toca a live longa sem engasgar.

### Fase 7 — Etapa 7.4 (recuperação)
- Com alterações não salvas, o AceClip guarda uma cópia do projeto a cada minuto na pasta dele (nunca ao lado do seu arquivo). Se o app fechar à força ou faltar energia, na próxima abertura ele pergunta: Recuperar, Descartar a cópia ou Agora não.
- O projeto recuperado abre como não salvo: o seu arquivo só muda quando você salvar, e o backup de projetos de versões antigas continua sendo feito. Se o arquivo foi salvo depois da cópia, a pergunta avisa que recuperar traz uma versão mais antiga.
- Salvar, desfazer até o salvo ou fechar normalmente apaga a cópia.

### Fase 7 — Etapa 7.3 (limite e limpeza do cache)
- Arquivo › Limpar cache…: mostra quanto ocupam as miniaturas, ondas do som e quadros do preview (refeitos em segundos) e as transcrições e leituras (refeitas em minutos), e apaga só o que o usuário escolher.
- Limite de 1 GB para o que refaz rápido, conferido ao abrir o app em segundo plano (os mais antigos saem primeiro); transcrições e leituras nunca saem sozinhas.
- Limpar com o app aberto é seguro: tudo é refeito quando precisar.

### Fase 7 — Etapa 7.2 (exportar pela placa)
- A exportação usa a placa de vídeo NVIDIA quando ela funciona de verdade (testada na resolução do vídeo), com a mesma qualidade do processador: um minuto de 1080p60 em 24 s em vez de 53 s, com arquivo ~1,6× maior. Sem placa compatível, o AceClip exporta pelo processador como antes.
- Configurações: caixa "Exportar pela placa de vídeo quando ela funcionar" (ligada por padrão); desmarcada, sempre pelo processador. `settings.json` passa para a versão 2; o arquivo antigo é lido sem perder nada.
- Se a placa falhar no meio, o vídeo inteiro é refeito pelo processador; a barra de status diz como o vídeo foi codificado.
- Os argumentos do processador continuam idênticos (teste de referência byte a byte).

### Fase 7 — Etapa 7.1 (medição e limpeza)
- Ao abrir, o AceClip apaga em segundo plano as sobras de exportações interrompidas (app fechado à força, queda de energia): a pasta de partes e o vídeo temporário ao lado do destino, só os que ele mesmo anotou. Temporários antigos (mais de um dia) da pasta temporária do sistema e do cache também saem. Arquivos do usuário nunca são tocados.
- Medições com a live de 114 min e a placa de vídeo, registradas no ROADMAP (só números): o preview pula em 0,02–0,06 s e toca a 60 quadros/s; o quadro pausado exato leva 0,3–0,4 s; salvar um projeto grande leva 0,08 s; um caminho de rede que não responde trava 21 s.

### Fase 6 — Etapa 6.7 (fechamento da Fase 6)
- Teste de ponta a ponta com os serviços reais do app: importar (nada é posto sozinho) → efeito "Impacto" da Biblioteca no cursor → clarão em todos os cortes → legenda em cima com destaque verde pelo botão Estilo… → fonte e imagem do usuário pela Biblioteca → logo "Pôr por cima do vídeo" e um texto com a fonte do usuário → salvar, fechar e reabrir (formato v9, tudo preservado) → exportação. No arquivo final: o logo meio transparente no canto só a partir do quadro em que foi posto, a legenda no terço de cima, o texto verde embaixo à esquerda, o clarão nos dois cortes e o som do impacto começando no quadro certo (±20 ms). Cada passo é um passo de desfazer.
- Medido: um logo do início ao fim custa ~9% a mais na exportação 1080p.
- Fase 6 marcada como concluída no ROADMAP, com o que não entra.

### Fase 6 — Etapa 6.6 (sobreposições, imagens e fontes)
- Aba **Sobreposições**: ponha uma imagem (logo, marca d'água; PNG, JPG ou WebP, com transparência) ou um texto fixo por cima do vídeo. Escolha quando começa e termina, um dos 9 pontos da tela, o tamanho e a opacidade; num texto, a fonte e a cor. Cada mudança é um passo de desfazer; nada é posto sozinho.
- **Biblioteca** com Sons, Imagens e Fontes. Imagens: "Pôr por cima do vídeo" (do cursor até o fim). Fontes (.ttf/.otf): aparecem no estilo das legendas e nos textos por cima.
- Imagem ou fonte que sumiu: a exportação recusa antes de começar, dizendo qual arquivo; nunca troca por outro sem avisar.
- Projetos sem sobreposições exportam exatamente como antes (conferido pelo texto do grafo do FFmpeg).
- Formato do projeto **v9** (projetos v8 abrem sem sobreposições; ao salvar por cima, fica uma cópia de segurança).
- Conferido em exportação real: imagem com 50% de transparência no canto, só nos quadros pedidos, atravessando as partes da exportação, texto no ponto escolhido, fonte do usuário desenhando igual à do AceClip, preview pausado igual ao exportado, e a recusa quando a imagem sumiu.
- Limites: o preview tocando não mostra as sobreposições (o pausado mostra); sem GIF animado; sem arrastar no preview.

### Fase 6 — Etapa 6.5 (estilo das legendas)
- Botão **Estilo…** na aba Legendas: escolha um modelo pronto (Padrão do AceClip, Amarelo com contorno, Caixa escura, Discreta, Grande no meio) ou ajuste fonte, tamanho, posição (embaixo, no meio, em cima), cor do texto, cor da palavra falada (ou sem destaque), fundo (contorno, caixa escura ou só sombra) e maiúsculas. Um estilo por projeto, num passo de desfazer; nada muda sem "Aplicar".
- Fontes: Anton (vem com o AceClip) e Impact, Arial Black, Segoe UI Black e Bahnschrift (do Windows, usadas pelo nome, sem cópia).
- O estilo padrão gera exatamente as legendas de antes: projetos antigos não mudam.
- Formato do projeto **v8** (projetos v7 abrem com o estilo padrão; ao salvar por cima, fica uma cópia `.v7-backup.aceclip`).
- Conferido em exportação real: legenda em cima, caixa escura, cor da palavra falada (e sem destaque), fonte do Windows diferente da Anton, e o preview pausado igual ao exportado num estilo personalizado.
- Limites: o preview tocando mostra só o texto, sem o estilo; fontes do usuário ficam para a 6.6.

### Fase 6 — Etapa 6.4 (transições)
- Seis transições novas no painel do clipe: **Escurecer** (passa pelo preto), **Clarão** (passa pelo branco), **Zoom**, **Desfoque**, **Pixelizar** e **Círculo**. A direção só aparece habilitada onde existe (Limpar e Deslizar).
- Botões **Em todos os cortes** (usa a transição escolhida em todos os cortes da trilha) e **Tirar de todos**, num passo de desfazer. Cortes sem espaço nos clipes ou sem sobra do arquivo ficam como estavam, e a barra de status diz quantos (ex.: "Transição aplicada em 24 de 30 cortes. 6 sem espaço…"). Nada é aplicado sozinho.
- Formato do projeto **v7** (só aceita os tipos novos; projetos v6 abrem e são gravados como v7, com backup do original).
- Conferido em exportação real: cada tipo novo no meio da janela, e o quadro do preview pausado igual ao exportado em todos os nove tipos.
- Medido (sintético, 1080p, 31 planos de 0,67 s): exportar 20,7 s levou 12,6 s sem transições e 31–33 s com transição de 0,5 s nos 30 cortes.
- Limites: transições aparecem com o preview pausado e na exportação, não tocando; o áudio continua cortando seco no corte. Escolher o tipo já aplica no corte do clipe selecionado (como antes) e é um passo de desfazer à parte; se ali ela não couber, o AceClip recusa e o botão "Em todos os cortes" não fica disponível: escolha a transição num clipe em que ela caiba.

### Fase 6 — Etapa 6.3 (biblioteca e efeitos sonoros)
- Nova aba **Biblioteca** no editor, com quatro efeitos sonoros gerados pelo próprio AceClip (Whoosh, Impacto, Subida, Estalo; sem licença de terceiros) e os seus sons.
- **Ouvir** toca o efeito sozinho. **Pôr na timeline** (ou duplo clique) importa o arquivo para o projeto e coloca o som no cursor, numa trilha de áudio livre, num passo de desfazer.
- **Adicionar…** guarda o caminho dos seus arquivos de som (nada é copiado); **Tirar** só tira da lista, o arquivo continua onde está. Um som que mudou de lugar aparece como "arquivo não encontrado".
- O preview passa a preferir o som mais longo: um efeito curto nunca tira a música do preview (ele toca no preview onde não houver música junto; na exportação, sempre).
- Pastas vazias de `resources/` removidas (efeitos, sobreposições, presets, modelos e transições).
- Plano da Fase 6 renumerado: 6.4 transições, 6.5 estilo das legendas, 6.6 sobreposições, 6.7 fechamento.
- 14 novos testes, incluindo a exportação real com o Impacto no quadro 60: o som começa em 2,0 s, dentro de 10 ms.

### Fase 6 — Etapa 6.2 (montagem que evita telas escuras)
- Nova opção no diálogo "Montar nas batidas" (e no do fluxo Music Edits): **Evitar telas escuras (e, quando der, menus e telas paradas)**. Vem desmarcada; nada é analisado ao importar. Marcada, o AceClip lê a imagem de cada clipe escolhido uma vez, em segundo plano, com progresso e cancelamento (~2 a 4 min por hora de vídeo; depois, do cache, na hora), e a montagem deixa de fora os trechos escuros. Menus, mapas e telas de carregamento ficam de fora só quando o clipe tem outros trechos bastantes.
- A linha de status diz o que foi evitado (por exemplo, "Evitados: 2 trechos escuros").
- Conferido com o material do usuário (só números): na mesma montagem da 5.9 (20 s, corte a cada batida), sem a opção 2 de 31 planos caem em tela preta; com ela, nenhum. A primeira leitura das três gravações (uma live de 114 min) levou 222 s; a segunda, 0,4 s.
- 18 novos testes, incluindo o diálogo de verdade com a opção marcada e a leitura pelo FFmpeg.

### Fase 6 — Etapa 6.1 (medição dos trechos inúteis)
- Medido nas gravações do usuário, só com o FFmpeg, o que marca trechos que não servem para a montagem (ver `AI_SYSTEM.md`): tela escura é achada com segurança; imagem parada acha menus, saguões e telas de carregamento, mas também marca jogos com câmera fixa, então vai servir só como preferência. Nenhum modelo ou biblioteca nova é necessário. A leitura escolhida custa ~2 min por hora na live (até ~4 min, conforme a codificação do arquivo).
- Removidas as pastas vazias criadas na Fase 0 (`app/ai`, `app/modules`, `app/plugins` e outras em `domain` e `infrastructure`) e as dependências opcionais nunca usadas (`media`: av, opencv, scenedetect; `audio`: librosa, soundfile). A arquitetura descrita agora corresponde ao código.

### Fase 5 — Etapa 5.9 (fechamento da Fase 5)
- Teste de ponta a ponta com os serviços reais do app e o diálogo da montagem de verdade: cartão Music Edits → análise → trecho e estilo impacto → montagem → nova variação → desfazer (a montagem do fluxo são dois passos) → ajustar batidas → salvar, fechar e reabrir (formato v6, cortes, zoom, fades e correção das batidas preservados; análise do cache) → exportação. No arquivo exportado, o som começa no ponto certo da música (um apito fora das batidas chega no tempo exato), cada corte da imagem cai num bumbo que se ouve nele, e o som dos clipes sai a −12 dB (25%) embaixo da música.
- Conferido com as músicas e gravações do usuário (só números, nada versionado): da escolha dos arquivos à montagem em ~3,4 s, exportação de ~65 a 70 s por minuto de edit vertical, e o preview tocando uma montagem densa numa janela de verdade sem telas pretas nos cortes (as únicas vieram das próprias gravações).
- A janela principal foi dividida: as peças de música (`ui/music/wiring.py`) e de gameplay (`ui/gameplay/wiring.py`) são montadas fora dela.
- Fase 5 marcada como concluída no ROADMAP, com o que não entra.

### Fase 5 — Etapa 5.8 (fluxo Music Edits)
- Cartão **Music Edits** na tela inicial (o cartão voltou porque o fluxo funciona): escolha o formato (Vertical 9:16 ou Horizontal 16:9), a música e os clipes; o AceClip cria o projeto, importa, analisa a música (ou usa a análise guardada) e abre "Montar nas batidas" com um campo novo, **Trecho da música** (para um Short, uns 30 a 60 s; o começo e o fim caem nas batidas). O trecho vai para o começo da timeline e a montagem é feita em cima dele.
- O fluxo termina no editor para o ajuste: o aviso aponta "Nova variação da montagem" e Exportar. Num projeto ainda não salvo, Exportar sugere a pasta das mídias (antes, a pasta do usuário), nunca com o nome de um arquivo original (a exportação também recusa gravar por cima de um).
- Uma música em .mp4 entra só com o som. Se a análise falhar ou for cancelada, o fluxo para com o aviso; se não achar batidas, o aviso vem antes do diálogo; se outra análise estiver em andamento, o fluxo espera ela terminar. Cancelar o diálogo deixa a música e os clipes no projeto. O trecho não pode terminar antes de começar.
- 18 novos testes, incluindo o fluxo real pela janela (leitura de mídia, análise e exportação de verdade): o trecho começa numa batida e cada corte do vídeo exportado cai numa batida da música.

### Fase 5 — Pré-carregamento do preview (entre a 5.7 e a 5.8)
- O preview abre o próximo trecho num segundo player enquanto o atual toca e troca os dois exatamente no corte. Numa montagem cortada a cada meio segundo, a imagem chegava ~220 ms atrasada em cada corte (mediana com gravações reais; abrir o arquivo e buscar a posição; com vídeos sintéticos, a tela ficava ~100 ms preta); agora chega em ~25 ms, pior caso ~47 ms. Vale também para cortes dentro da mesma gravação.
- Se o próximo trecho não ficar pronto a tempo, o preview faz como antes (abre no player principal). Pausar, mover o cursor ou editar a timeline descarta o que estava preparado.
- Custo: ~190 MB a mais de memória com vídeos 1080p (dois decodificadores).
- Zoom, enquadramento, cor animada e transições continuam aparecendo só com o preview pausado e na exportação.
- 6 novos testes, incluindo um com players reais: numa montagem de 12 cortes de meio segundo, todos os cortes aparecem a tempo e os dois arquivos são soltos no fim.

### Fase 5 — Etapa 5.7 (estilos e variações)
- Estilo da montagem no diálogo: cortes secos, pulso (o zoom sobe 8% em cada batida e volta em 6 quadros) ou impacto (pulso e um fade curto nas batidas mais fortes do trecho da música na timeline, no máximo um a cada 3 cortes). Cortar a cada 1, 2 ou 4 batidas continua uma opção à parte.
- "Nova variação da montagem" (menu da lista de mídia): a mesma montagem com outra ordem dos clipes e outros trechos de cada clipe (mesmo com um clipe só), no lugar da anterior, num passo de desfazer. Edições feitas à mão nos clipes da montagem se perdem na variação (Desfazer as traz de volta). Montar de novo pelo diálogo também troca a anterior em vez de empilhar, se ela estiver inteira na timeline e for da mesma música; a montagem de outra música não é tocada.
- O fade só entra onde há sobra no arquivo; onde não há, o corte fica seco. Com andamento fixo (sem volume medido das batidas), o impacto fica sem fades e o aviso diz isso.
- No preview tocando, zoom e fades não aparecem (só pausado e na exportação), como já era com o enquadramento e as transições.
- Medido (400 cortes, 1080p, música de 3:20): cortes secos 233 s, pulso 224 s (sem custo a mais), impacto 260 s (~12% a mais pelos fades).
- "Nos drops" e "no começo do compasso" ficaram de fora: a análise da Etapa 5.1 não os conferiu com músicas reais.
- 13 novos testes, incluindo uma exportação real no estilo impacto: a imagem cresce no pico de cada batida e volta, os fades têm quadros intermediários e os cortes secos trocam num quadro só.

### Fase 5 — Etapa 5.6 (montagem automática)
- "Montar nas batidas…" no menu de uma música na lista de mídia: os clipes de vídeo do projeto (todos marcados; dá para desmarcar) viram cortes nas batidas da música, cobrindo o trecho dela na timeline. Opções: cortar a cada 1, 2 (padrão) ou 4 batidas, volume do som dos clipes (25% por padrão) e preencher a tela (ligado em projeto vertical).
- Os cortes ficam numa trilha de vídeo acima de tudo o que houver no trecho e o som deles em trilhas próprias, nunca na trilha da música. Tudo é editável e Desfazer volta num passo só.
- A escolha dos trechos é uma regra, sem analisar o conteúdo: os clipes se revezam (nunca o mesmo duas vezes seguidas, havendo outro), os usos de cada clipe se espalham por ele inteiro e as pontas (0,3 s) são evitadas. Cortes com menos de 12 quadros se juntam. Se os clipes não bastarem, o aviso diz que há trechos repetidos. Sem a música na timeline ou sem batidas, o aviso vem antes de abrir o diálogo.
- Montar de novo põe a montagem nova por cima da anterior (o som da antiga continuaria tocando): o diálogo avisa para desfazer antes. Os destaques da Fase 4 ainda não entram direto (a montagem usa arquivos inteiros).
- Medido: planejar e aplicar 399 cortes leva 0,04 s; na janela, 133 cortes entram em 0,05 s e desfazer leva 0,01 s. O preview congela ~140 ms a cada troca de arquivo (mediana, 1080p60), então numa montagem densa a imagem chega atrasada na batida no preview (o som da música continua certo); confira o ritmo num arquivo exportado e não use "Ajustar batidas" para corrigir o que o preview mostra. A exportação não é afetada.
- 15 novos testes (um confere que, num clipe com jogo e microfone, o preview toca a música como segundo som), incluindo uma montagem real de ponta a ponta (música sintética analisada pelo FFmpeg, clipes de cor sólida, exportação): a imagem troca exatamente nos quadros das batidas.

### Fase 5 — Etapa 5.5 (edits longos)
- A exportação não tem mais limite de clipes: antes, acima de ~90 clipes ela era recusada pela linha de comando do Windows, e cada clipe aberto custava ~27 MB de memória (3 GB com 80 cortes).
- Sem suporte a legendas ou sem a fonte, a exportação é recusada antes de começar (não depois das primeiras partes).
- Agora o vídeo é feito em partes de no máximo 24 entradas, já no formato final, e juntado sem recodificar; o áudio é feito em janelas e recebe o limitador e o AAC uma vez só no fim. A qualidade é a mesma de antes.
- Medido: 400 cortes de 0,5 s em 1080p60 usaram 1,55 GB de pico (o mesmo que 80), ~41 s por minuto exportado; com uma gravação real, 200 cortes usaram 2,2 GB. Os temporários ficam numa pasta oculta ao lado do arquivo de destino (no disco escolhido, não no do sistema); o pico de espaço é ~2,4× o vídeo final, e tudo é apagado no fim, no cancelamento ou no erro.
- 9 novos testes (e o antigo "clipes demais" trocado por um de exportação em partes), incluindo exportações reais em partes comparadas com uma parte só (mesmos quadros, áudio idêntico) e uma montagem de 300 cortes.

### Fase 5 — Etapa 5.4 (batidas na timeline)
- As batidas das músicas analisadas aparecem na timeline (marca na régua e linha fraca), seguindo o corte, a posição e a velocidade de cada clipe da música.
- O encaixe magnético gruda nas batidas (Alt ignora). A música arrastada não gruda nas próprias batidas, e batidas juntas demais no zoom atual não grudam nem aparecem. O botão **Batidas** liga e desliga.
- **Ajustar batidas…** (menu da lista de mídia): deslocamento em ms, **Meia batida** (batidas no contratempo), andamento fixo digitado ou **×2** / **÷2** (análise que leu metade ou o dobro), **Voltar ao detectado**. Um passo de desfazer.
- Formato do projeto v6: as correções ficam no `.aceclip` (migração automática da v5, com backup ao regravar). As batidas detectadas voltam do cache ao reabrir o projeto, sem analisar de novo.
- A exportação não muda: as batidas só ajudam a editar.
- Limites: o cursor não gruda nas batidas (como já não grudava nos marcadores); as linhas da música arrastada só mudam ao soltar; as próprias batidas da música não grudam nos cortes do vídeo (alinhe pelas bordas ou mova o vídeo); início do compasso e drops não aparecem.
- 24 novos testes (e a verificação de arquitetura dos 7 arquivos novos), incluindo a análise real de um clique gerado no teste, com a música cortada, acelerada (1,5×) e corrigida na timeline (batidas a até 1 quadro do esperado).

### Fase 5 — Etapa 5.3 (música no preview)
- O preview toca a música junto com o vídeo: um segundo player, só de som, segue o mesmo relógio. Os cortes e os buracos do vídeo, e o trecho depois do fim do vídeo, não fazem a música pular nem trocar de player; ela só é corrigida se se afastar mais de 80 ms do relógio (no máximo uma vez a cada 3 s; a primeira correção depois de abrir o arquivo não espera). Num teste com os players reais, com a música abrindo já tocando, ela ficou 16 ms do relógio depois de 3 s.
- Silenciar a trilha do jogo deixa só a música; volume, fades e silenciar da trilha da música valem no preview.
- **Adicionar à timeline** de um arquivo só de áudio põe a música no cursor, numa trilha de áudio livre (ou numa nova), embaixo do vídeo, em vez de ir para o fim da timeline.
- O preview agora toca até dois áudios: com jogo e microfone em faixas separadas (sem música), o microfone também passa a tocar no preview. Com música, ela tem preferência; um terceiro áudio só se ouve na exportação.
- A exportação dessa montagem (vídeo e música embaixo, começando no meio) foi conferida.
- 25 novos testes, incluindo os dois players reais do Qt tocando vídeo e música juntos.

### Fase 5 — Etapa 5.2 (mapa da música)
- **Analisar música (andamento e batidas)** no menu de cada mídia da lista: roda em segundo plano, com progresso e "Cancelar análise", e mostra o andamento e o número de batidas ("~120 BPM · 406 batidas"). Fica em cache: a segunda vez é imediata. Aceita até 60 minutos de áudio (1 hora leva ~47 s).
- A análise usa só o FFmpeg e Python, sem biblioteca nova, com os mesmos resultados da medição da 5.1. Drops e início do compasso são calculados, mas ainda não aparecem: faltam conferir com músicas reais.
- As batidas ainda não aparecem na timeline (Etapa 5.4).
- 26 novos testes, incluindo a análise com o FFmpeg real sobre batidas sintéticas, também pelos serviços montados na abertura do app.

### Fase 5 — Etapa 5.1 (medição da análise musical)
- Medido como achar andamento e batidas só com o FFmpeg e Python, sem biblioteca nova: passou nos critérios definidos antes da medição, em áudio sintético e de ouvido em 3 músicas reais. Detalhes, limitações e o que falta conferir (drops e início do compasso) em `AI_SYSTEM.md`. Nada muda no app nesta etapa.

### Fase 4 — Etapa 4.11 (fechamento da Fase 4)
- Teste de ponta a ponta com os serviços reais do app: cartão Gameplay Clips → análise pelo Whisper → clipe → edição do texto e do tempo de uma legenda → desfazer e refazer → salvar, fechar e reabrir (formato v5, 1080×1920, zoom de preenchimento e legenda editada preservados) → exportação conferida (tamanho, número de quadros, áudio e a legenda editada gravada no tempo certo).
- O texto de progresso da análise diz o tempo esperado (1 a 2 minutos por hora de gravação com a placa de vídeo, quase uma hora sem ela), no lugar de "alguns minutos".
- A janela principal foi dividida: exportação (`ui/export_controller.py`), importação (`ui/media_import.py`) e miniaturas da lista de mídia (`ui/media_thumbnails.py`) saíram de `ui/main_window.py`.
- Conferido que o executável montado pelo PyInstaller leva a fonte Anton e a licença dela no lugar onde o app procura.
- README e documentação atualizados; Fase 4 marcada como concluída no ROADMAP, com o que não entra.

### Fase 4 — Etapa 4.10 (fluxo Gameplay Clips)
- Cartão **Gameplay Clips** de volta na tela inicial: **Começar com uma gravação…** cria um projeto vertical (1080×1920) com o nome do arquivo, importa a gravação e já começa a análise dos destaques. Sem FFmpeg, modelo ou exportação, o cartão fica desligado com o motivo (e **Instalar modelo…** quando falta só o modelo).
- **Criar clipe com os marcados** (aba Destaques): põe os destaques escolhidos na timeline preenchendo a tela, gera as legendas da fala e abre a exportação com o nome `<gravação> - clipe.mp4`. Tudo continua editável e com desfazer.
- Se o clipe sair sem legendas novas (sem modelo, sem fala nos trechos ou recusando substituir as atuais), a aba Destaques avisa antes de abrir a exportação.
- 14 novos testes, incluindo o cartão clicado na janela com os serviços reais do app (FFprobe, Whisper e FFmpeg): gravação 16:9 com fala → clipe 1080×1920 legendado.

### Fase 4 — Etapa 4.9 (legendas na tela)
- As legendas são gravadas no vídeo exportado: letras brancas com contorno, a palavra que está sendo dita em laranja dourado, tamanho e posição ajustados para vídeo deitado ou em pé.
- No preview: pausado, o quadro mostra a legenda exatamente como sai; tocando, ela aparece numa faixa logo abaixo do vídeo.
- Fonte Anton (licença livre SIL OFL 1.1) incluída no app, com a licença em `resources/subtitles/fonts/OFL.txt`.
- Texto digitado sai literal: chaves e barras não viram comandos de formatação.
- 29 novos testes, incluindo a exportação pelo serviço montado na abertura do app e exportações reais que conferem a legenda quadro a quadro (29,97 e 30 quadros/s, deitado e em pé).

### Fase 4 — Etapa 4.8 (legendas no projeto)
- Aba **Legendas**: **Gerar da fala** cria legendas curtas para os trechos das gravações que estão na timeline (numa gravação já analisada nos Destaques sai na hora). Dá para ir até cada legenda, editar o texto (com quebra de linha), ajustar início e fim e remover; tudo com desfazer.
- As legendas acompanham os clipes: cortar, mover ou acelerar depois não as desalinha.
- Formato do projeto na versão 5; projetos v4 abrem sem mudança (cópia `.v4-backup` antes de regravar).
- Legendas de trechos que saíram da timeline ficam avisadas na aba, com um botão para removê-las.
- Ainda não apareciam no preview nem na exportação (passaram a aparecer na Etapa 4.9).
- 37 novos testes, incluindo legendas geradas pelo Whisper real num clipe cortado e movido.

### Fase 4 — Etapa 4.7 (transcrição)
- A transcrição corta o áudio nos pontos mais baixos do som, em trechos de até 28 s, e pula o silêncio. Os cortes caem nas pausas, em vez de a cada 3 s fixos, e a fala depois de um silêncio longo não se perde mais. Uma live de 114 min passou de 339 s para 145 s na placa de vídeo.
- Cada frase guarda suas palavras com início e fim (base das legendas).
- Laços que o modelo repete em música ou silêncio são removidos; reações repetidas ("vai, vai, vai") ficam.
- Sem o filtro de transcrição no FFmpeg, os destaques ficam desabilitados com o motivo, e o app não oferece instalar o modelo, que não resolveria.
- Transcrições antigas em cache são refeitas na próxima análise.
- 23 novos testes, incluindo Whisper real com fala depois de silêncio longo e corte no meio de fala contínua.

### Fase 4 — Etapa 4.6 (gestão de modelos)
- **Arquivo → Modelos de IA…** (e **Instalar modelo…** no painel Destaques): baixar o modelo de transcrição com confirmação (arquivo, origem, tamanho, licença e destino), ou instalar de um arquivo que você já tem, sem baixar de novo nem ocupar espaço a mais na mesma unidade. Remover apaga só a cópia instalada pelo app.
- Tamanho e SHA-256 conferidos antes de usar; espaço livre conferido antes de baixar; cancelar não deixa arquivo pela metade.
- Os destaques passam a funcionar logo depois de instalar, sem reiniciar.
- Removido o extra `ai` (faster-whisper), que não era usado.
- 38 novos testes (downloads contra um servidor local, sem internet).

### Fase 4 — Etapa 4.5 (saída vertical)
- **Arquivo → Formato do projeto…** troca a resolução de um projeto aberto (ex.: de 16:9 para a predefinição vertical Shorts, TikTok e Reels, 1080×1920) num só passo de desfazer. **Preencher a tela** (marcado quando a proporção muda) faz os clipes sem enquadramento próprio cobrirem a nova tela.
- O preview pausado mostra o quadro exato quando a gravação tem outra proporção que a tela (antes aparecia sem as bordas pretas da exportação).
- 14 novos testes.

### Fase 4 — Etapa 4.4 (enquadrar)
- Zoom e ponto de foco por clipe de vídeo, animáveis com keyframes: **Preencher a tela** calcula o zoom que cobre um projeto de outra proporção (ex.: 16:9 num vertical). Aplicados na exportação e no quadro exato do preview pausado.
- Formato do projeto na versão 4; projetos v3 abrem sem mudança visível (cópia `.v3-backup` antes de regravar).
- 33 novos testes, inclusive exportações reais conferidas pela cor dos pixels.

### Fase 4 — Etapa 4.3b (destaques pela fala)
- Destaques passam a vir da fala: o áudio é transcrito pelo Whisper (FFmpeg, GPU com recuo para o processador, blocos de 10 min, cache) e os momentos com reações viram até 40 candidatos, cada um com a frase dita. A pontuação por volume foi desligada.
- 114 min de live transcritos em 5,6 min na GPU; o modelo ainda não acompanha o app (Etapa 4.6).
- 28 novos testes.

### Fase 4 — Etapa 4.3 (painel de sugestões)
- Aba Destaques ao lado de Mídia: analisar a mídia selecionada (com progresso e cancelamento), lista com nota e motivos, marcar e adicionar à timeline (um passo de desfazer), ver o trecho na timeline, criar marcador no pico e descartar.
- A pontuação da 4.2 foi reprovada na conferência com a live de teste (nenhum dos 5 primeiros trechos era destaque).
- 15 novos testes.

### Fase 4 — Etapa 4.2 (pontuação de destaques)
- Análise de volume, silêncios e trocas de cena numa passada (68 s para 100 min, com cache) e sugestões de destaques com nota e motivos; ainda sem interface (Etapa 4.3).
- Pastas temporárias dos testes só ficam no disco quando o teste falha (`tmp_path_retention_policy`).
- 30 novos testes.

### Fase 4 — Etapa 4.1 (medição de sinais e transcrição)
- Medições com uma live real de 100 min: análise de áudio em 12 s, de vídeo em 82 s, transcrição local em 114 s pela placa de vídeo (ver `AI_SYSTEM.md`). Sem código novo no app.

### Fase 3 — Etapa 3.11 (fechamento)
- Exportação real que combina velocidade 2×, transição e keyframes de brilho e volume no mesmo clipe: os keyframes seguem o tempo da origem.
- Teste de ponta a ponta com gravações reais (montar, salvar, reabrir idêntico, exportar com a duração exata) e documentação revisada.
- Corrigido: com um projeto salvo numa pasta de caminho longo, o painel do clipe ficava mais largo que a área visível e cortava o botão de keyframe e as setas dos controles.
- 2 novos testes.
- **Fase 3 concluída** (efeitos além de cor e itens que não entram: ver `ROADMAP.md`).

### Fase 3 — Etapa 3.10 (formas de onda e tiras de miniaturas)
- Clipes de áudio mostram a forma de onda (acompanhando volume e keyframes) e clipes de vídeo, quadros do trecho; tudo gerado em background e guardado em cache.
- 13 novos testes.

### Fase 3 — Etapa 3.9 (keyframes)
- Keyframes de volume e cor no painel (botão ◆), na timeline, no preview e na exportação; a exportação passa a aplicar todos os ajustes do formato.
- 11 novos testes; 2 testes da recusa de exportação removidos.

### Fase 3 — Etapa 3.8 (transições)
- Esmaecer, limpar e deslizar entre clipes encostados, no painel do clipe, na timeline, na exportação e no quadro pausado.
- 13 novos testes.

### Fase 3 — Etapa 3.7 (cor)
- Brilho, contraste e saturação por clipe, exportados; com o vídeo pausado o preview mostra o quadro como vai sair (cor e fades).
- 8 novos testes.

### Fase 3 — Etapa 3.6 (velocidade)
- Velocidade constante de 0,25× a 4× no painel, no preview (mantendo o tom) e na exportação.
- Correção: a roda do mouse sobre os controles do clipe alterava o valor sem querer.
- 15 novos testes.

### Fase 3 — Etapa 3.5 (volume, fades, trilhas e marcadores)
- Volume e fades no painel do clipe, aplicados no preview (até 100%) e na exportação, com limitador na mistura.
- Silenciar, ocultar e travar trilhas; marcadores com nome e cor.
- 13 novos testes.

### Fase 3 — Etapa 3.4 (formato `.aceclip` v3)
- Modelo e arquivo com velocidade, volume, fades, cor, keyframes, transições, opções de trilha e marcadores; migração v2→v3 com backup. Nada muda na interface.
- 61 novos testes.

### Fase 3 — Etapa 3.3 (encaixe magnético)
- Bordas dos clipes grudam em outros clipes, no cursor e no início; botão Encaixe e Alt para ignorar.
- 9 novos testes.

### Fase 3 — Etapa 3.2 (desfazer e refazer)
- Desfazer e refazer de importação, remoção de mídia e edições da timeline (menu Editar, botões e Ctrl+Z / Ctrl+Y).
- Voltar ao conteúdo salvo conta como salvo.
- 15 novos testes.

### Fase 3 — Etapa 3.1 (nova interface)
- Visual cinza escuro com laranja dourado e tela em quatro áreas, com painel de propriedades, grade de mídia e controles de reprodução.
- 2 novos testes.

### Fase 2 — Etapa 2.10 (fechamento)
- O app testa na abertura se o FFmpeg consegue exportar (versão 7+, libx264 e AAC) e desabilita a exportação com o motivo.
- 3 novos testes.
- **Fase 2 concluída** (itens que não entram: ver `ROADMAP.md`).

### Fase 2 — Etapa 2.9 (primeira exportação)
- Arquivo → Exportar vídeo: MP4 (H.264 + AAC), progresso, cancelar, sem sobrescrever originais nem deixar arquivo pela metade.
- 29 novos testes.

### Fase 2 — Etapa 2.8 (preview)
- Preview de vídeo e áudio seguindo o cursor da timeline, com tocar/pausar (Espaço).
- Correção: os nomes das trilhas continuam visíveis ao rolar a timeline.
- 19 novos testes.

### Fase 2 — Etapa 2.7 (timeline na interface)
- Timeline com trilhas de vídeo e áudio: adicionar mídia, mover, aparar, dividir, apagar e zoom.
- 17 novos testes.

### Fase 2 — Etapa 2.6 (miniaturas)
- Miniaturas na lista de mídia, geradas em background e guardadas em cache.
- Processos do FFmpeg/ffprobe agora são canceláveis (Cancelar e fechar o app não esperam).
- 17 novos testes.

### Fase 2 — Etapa 2.5 (importação de mídia)
- Importar vídeo e áudio em background, com progresso, cancelamento e erros por arquivo; lista de mídias com remoção e marcação de ausentes.
- Sem FFmpeg, o app abre e a importação fica desabilitada.
- Correção: alterações seguidas com o mesmo horário do relógio continuam contando como não salvas.
- 19 novos testes.

### Fase 2 — Etapa 2.4 (formato `.aceclip` v2)
- v2 grava mídia e timeline; migração v1→v2 (com backup ao regravar o original).
- Projeto abre com mídia ausente; pasta movida é reencontrada pelo caminho relativo.
- Arquivo de referência v2; o v1 continua abrindo.
- 18 novos testes; 3 testes da v1 que deixaram de se aplicar foram substituídos.

### Fase 2 — Etapa 2.3 (timeline no domínio)
- Trilhas e clipes imutáveis; adicionar, mover, aparar, dividir e apagar, com vídeo e áudio vinculados.
- O projeto passa a ter `media` e `timeline`; a taxa de quadros não muda com clipes.
- Comandos em `app/application/commands/timeline.py`.
- Salvar projeto com mídia é recusado até o formato v2.
- `FrameRate` movido para `app/domain/frame_rate.py` (evita importação circular).
- 43 novos testes.

### Fase 2 — Etapa 2.2 (leitura de metadados)
- Porta `MediaProber` e `FFprobeMediaProber`: duração exata, vídeo (tamanho, rotação, taxa média, taxa variável) e faixas de áudio; recusa arquivo corrompido, imagem e arquivo sem vídeo/áudio.
- Ainda não usado pela interface (Etapa 2.5).
- 40 novos testes, com mídias geradas durante o teste.

### Fase 2 — Etapa 2.1 (modelo de tempo e mídia)
- Modelo de tempo sem `float` (`app/domain/timing.py`) e modelo de mídia (`app/domain/media`), sem interface nem leitura de arquivos.
- **Correção:** o `.gitignore` escondia `app/domain/media` e `app/infrastructure/cache`; as regras foram ancoradas na raiz e um teste protege contra a volta.
- Pasta `amostras/` (ignorada pelo Git) para gravações de teste locais.
- 51 novos testes.

### Fase 1 — Etapa 1.8 (configurações e fechamento)
- Arquivo → Configurações (Ctrl+,): padrões de novos projetos e limite de projetos recentes.
- Campos de formato compartilhados entre os diálogos; “Criar” desabilitado com nome em branco.
- Nomes reservados do Windows não são mais sugeridos como nome de arquivo; nomes de projeto exibidos como texto puro.
- 12 novos testes.
- **Fase 1 concluída** (itens que não entram: ver `ROADMAP.md`).

### Fase 1 — Etapa 1.7 (navegação na interface)
- `Workspace` (aplicação, sem Qt): fluxos novo/abrir/salvar/salvar como/fechar com pergunta única sobre alterações não salvas; porta `UserPrompts`.
- Janela única com tela inicial (Novo, Abrir, Projetos recentes carregados em background, arquivos ausentes marcados) e tela do projeto (dados do projeto e aviso de que mídia/timeline são da Fase 2).
- Menu Arquivo com atalhos, título com indicador de alterações e proteção ao fechar a janela.
- Diálogo de novo projeto com padrões das configurações.
- `TaskRunner`: executa funções no `TaskManager` e entrega resultado/erro na thread da interface.
- Removidos os cartões “Em desenvolvimento” da tela inicial.
- 29 novos testes; os 2 testes antigos da janela foram reescritos (o que exigia os botões “Em desenvolvimento” foi substituído de propósito).

### Fase 1 — Etapa 1.6 (configurações e projetos recentes)
- `AppSettings` e `RecentProjects` em `app/domain/preferences`; `path_key` unifica a comparação de caminhos (sem diferenciar maiúsculas).
- `JsonPreferencesStore`: `settings.json` e `recent_projects.json` versionados em `config_dir`; arquivos inválidos preservados como `*.corrupt.json`, versões mais novas nunca sobrescritas; nada gravado até haver alteração.
- `SettingsUseCases` e `RecentProjectsUseCases` (listar com indicação de arquivo ausente, registrar, remover, limpar; seguro entre threads).
- `ProjectUseCases.create()` usa os padrões das configurações; abrir e salvar com sucesso registram o projeto nos recentes, sem nunca falhar por causa disso.
- `AppContext.settings` e `AppContext.recent_projects`.
- 51 novos testes.

### Fase 1 — Etapa 1.5 (tarefas em background)
- `TaskManager` em `app/application/task_manager`: execução em threads com progresso, cancelamento cooperativo, logs e erros; estados com transições atômicas e evento final único, entregue antes de `result()`/`wait()` retornarem.
- `QtTaskBridge` em `app/ui/tasks`: reemite eventos de tarefas como sinais Qt na thread da interface.
- `AppContext.tasks`; tarefas canceladas e aguardadas (até 5 s) ao fechar o app.
- Corrigido nos testes: `run()` deixava um pedido de saída pendente (última janela fechada) que encerrava o próximo loop de eventos.
- 22 novos testes.

### Fase 1 — Etapa 1.4 (casos de uso de projeto)
- `ProjectUseCases` (criar, abrir, salvar, salvar como) com `ProjectDocument` (caminho, alterações não salvas, backup pendente).
- Porta `ProjectStore` na camada de aplicação; erros traduzidos para `ProjectOperationError` com mensagem ao usuário.
- `save_as` normaliza caminho (absoluto) e acrescenta `.aceclip`.
- Backup automático do arquivo original antes de sobrescrever um projeto migrado; `JsonProjectRepository.backup` nunca sobrescreve backups existentes.
- `AppContext.projects` disponível para a interface.
- 26 novos testes.

### Fase 1 — Etapa 1.3 (migrações de formato)
- Mecanismo de migração em `project_files/migrations.py`: cadeia N→N+1 em memória, sem alterar o original, com erros distintos para etapa ausente, dado inesperado e migração defeituosa.
- `JsonProjectRepository.open()` devolve `LoadedProject` com versão de origem e indicação de migração; `load()` mantido.
- Registro real vazio (só existe a v1); mecanismo testado com cadeia simulada v1→v2→v3.
- Testes de proteção: cadeia sem buracos, arquivo de referência da versão atual presente e todas as referências antigas abrindo.
- Procedimento "Como adicionar uma versão do formato" em `PROJECT_FORMAT.md`.
- 14 novos testes.

### Fase 1 — Etapa 1.2 (salvar e abrir `.aceclip`)
- `JsonProjectRepository` em `app/infrastructure/project_files`: salva e abre projetos no formato v1.
- Esquema v1 estrito (pydantic): campos desconhecidos e tipos errados são recusados com mensagem que indica o campo.
- Verificação de identidade e versão antes da validação; versões futuras pedem atualização do app.
- Gravação atômica reutilizável (`filesystem/atomic_write.py`) com `fsync` e novas tentativas em `PermissionError`.
- Arquivo de referência v1 versionado em `tests/fixtures/projects/`; teste garante que o formato gravado não muda sem querer.
- 54 novos testes.

### Fase 1 — Etapa 1.1 (modelo de domínio)
- `AceClipProject` reescrito como dataclass pura: UUID gerado, nome validado, datas com fuso obrigatórias, alterações atômicas que atualizam `modified_at`, igualdade por ID.
- Novos value objects imutáveis: `FrameRate` (fração exata, presets 23,976–240 fps) e `Resolution` (pares, 16–16384 px, presets).
- `DomainValidationError` para regras violadas.
- Removidos do domínio: pydantic, `format_name`/`format_version` (vão para a serialização) e `media`/`tracks`/`markers` não tipados (voltam na Fase 2).
- Teste de arquitetura sem exceções; 58 novos testes de domínio.

### Fase 0 — Etapa 0.1 (ambiente)
- Repositório git inicializado (`main`), com `.gitattributes` para padronizar quebras de linha.
- `.gitignore` passa a ignorar `*.egg-info/`.
- `scripts/setup_dev.ps1` escolhe Python 3.12 ou 3.11 em vez de exigir 3.11.
- README documenta instalação de Python e FFmpeg via winget.
- Ambiente validado: Python 3.12.10, FFmpeg 9.1 (build GPL do Gyan), PySide6 6.12.1, pytest 9.2.

### Fase 0 — Etapa 0.2 (correções e ferramentas)
- `.env.example` corrigido (tinha `\n` literal).
- `requirements.txt` removido: `pyproject.toml` é a única fonte de dependências.
- Ruff com regras explícitas (`E, W, F, I, UP, B, SIM, RUF`) e formatação verificada.
- Pytest com `--strict-markers`, `--strict-config`, `--import-mode=importlib`, marcadores `ui` e `integration`.
- `tests/conftest.py` força Qt `offscreen` nos testes; teste de modelo movido para `tests/unit/`.
- Novos testes de UI da janela inicial (título, tamanho mínimo, modos desabilitados).
- `main_window.py`: folha de estilo extraída para constante (sem mudança visual).

### Fase 0 — Etapa 0.3 (logs)
- Logs em arquivo rotativo (`%LOCALAPPDATA%\AceClip\logs\aceclip.log`, 5 MB × 5) e console.
- Nível configurável por `ACECLIP_LOG_LEVEL`, com fallback seguro para `INFO`.
- Exceções não tratadas (thread principal e threads) registradas como `CRITICAL`.
- Mensagens internas do Qt encaminhadas ao log (`app.qt`).
- Se a pasta de logs falhar, o app abre mesmo assim, só com console.
- 26 novos testes (níveis, configuração, hooks, mensagens Qt, inicialização).
- Limitação: a pasta de logs ainda é calculada em `core/logging_bootstrap.py`; a Etapa 0.4 centraliza os caminhos.

### Fase 0 — Etapa 0.4 (pastas do aplicativo)
- `AppPaths`: configuração em `%APPDATA%\AceClip`; dados, cache e logs em `%LOCALAPPDATA%\AceClip`.
- `ACECLIP_HOME` coloca todas as pastas sob uma raiz (modo portátil/testes); valor relativo é rejeitado com aviso e fallback.
- Logs passam a usar `AppPaths.logs_dir`; removido o cálculo provisório de `logging_bootstrap.py`.
- 9 novos testes de caminhos.

### Fase 0 — Etapa 0.5 (inicialização)
- `core/bootstrap.py`: `bootstrap_runtime` monta pastas, logs e hooks e devolve `AppContext`.
- `core/application.py`: `run()` separa criação do `QApplication`, configuração e janela; devolve o código de saída. Removido o atributo privado `_aceclip_main_window`.
- `main.py` usa `run()`; início e encerramento registrados no log.
- Fixture `isolated_logging` movida para `tests/conftest.py` e passa a remover o handler de mensagens do Qt.
- 5 novos testes, incluindo o ciclo completo `run()` com ambiente isolado.

### Fase 0 — Etapa 0.6 (FFmpeg e diagnóstico)
- Localização de `ffmpeg`/`ffprobe` (`ACECLIP_FFMPEG_DIR` → pasta empacotada → PATH), versão, configuração e licença da build.
- Execução de processos externos sem shell, com timeout e sem janela de console.
- Relatório de ambiente (`python -m app.core.diagnostics_cli`) e `scripts/check_environment.ps1` reescrito, com código de saída.
- 27 novos testes unitários e 1 de integração (FFmpeg real, pulado se ausente).
- Fora do escopo: validação de encoders e detecção de GPU dentro do app.

### Fase 0 — Etapa 0.7 (fechamento)
- Licença proprietária (`LICENSE`, `pyproject.toml` com `LicenseRef-Proprietary`).
- Decisões registradas: domínio em dataclasses (migração na 1.1), regra de `app/modules`, imports absolutos.
- Testes de arquitetura verificam dependências entre camadas e que o domínio usa só a biblioteca padrão (com exceção temporária para o `AceClipProject`).
- Pendências do instalador documentadas em `INSTALLATION.md`.
- **Fase 0 concluída.**

## 0.1.0 — Fundação inicial
- Identidade AceClip padronizada.
- Estrutura de camadas e documentação.
- Janela inicial mínima PySide6.
- Modelo inicial de projeto.
