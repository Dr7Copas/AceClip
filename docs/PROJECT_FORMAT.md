# Formato `.aceclip`

Documento JSON UTF-8 com extensão `.aceclip`. Campos obrigatórios: `format_name` (`AceClip`), `format_version` e `project_id`. Datas ISO 8601 com timezone. Mídias são referenciadas por caminho/metadados, sem incorporar originais. Validar ao abrir, salvar atomicamente e implementar migrações explícitas.

## Situação
- **Modelo de domínio (Etapa 1.1, implementado):** `app/domain/project/` (`AceClipProject`, `Resolution`) e `app/domain/frame_rate.py` (`FrameRate`). Dataclasses puras, sem dependência de formato de arquivo.
- **Serialização e repositório (Etapa 1.2, implementado):** `app/infrastructure/project_files/` — `JsonProjectRepository.save/load`, esquema v1 em pydantic, gravação atômica em `app/infrastructure/filesystem/atomic_write.py`.
- **Migrações (Etapa 1.3):** `app/infrastructure/project_files/migrations.py`. Versões maiores que a atual são recusadas com pedido de atualização do app.
- **Versão 2 (Etapa 2.4):** mídia e timeline.
- **Versão 3 (Etapa 3.4):** velocidade, ajustes, transições, opções de trilha e marcadores.
- **Versão 4 (Etapa 4.4):** enquadramento dos clipes de vídeo (zoom e ponto de foco).
- **Versão 5 (Etapa 4.8):** legendas.
- **Versão 6 (Etapa 5.4):** correções de batidas das músicas.
- **Versão 7 (Etapa 6.4):** mais tipos de transição.
- **Versão 8 (Etapa 6.5):** estilo das legendas.
- **Versão 9 (Etapa 6.6, a da 1.0.0):** sobreposições e fontes do usuário.
- **Versão 10 (Etapa 9.10):** efeitos por clipe, transições novas, legendas animadas, vídeos por cima e fotos.
- **Versão 11 (Etapa 9.23):** enquadramento empilhado.
- **Versão 12 (Etapa 9.24, atual):** fundo borrado.

## Versão 12 (atual)

Exemplo completo: `tests/fixtures/projects/v12_reference.aceclip`. Acrescenta à v11, em cada clipe, `blur_background` (obrigatório): `true` ou `false`. Ligado, a área que a imagem não cobre mostra ela mesma borrada em vez de preto. Só em clipes de vídeo e fotos (em áudio, `false`); com `stack`, não tem efeito.

`transition_out.kind` aceita também (Etapa 9.25, acrescentados à v12 antes de sair um instalador com ela): `gray`, `dissolve`, `circle_close`, `clock`, `diagonal`, `doors_open`, `doors_close`, `squeeze`, `window`, `smooth`, `cover`, `reveal`, `wind`, `blinds`, `punch`, `shake`, `flip`, `tv_off`, `split`, `film_burn`, `diamond`, `heart`, `star`, `checker`, `dots`, `spiral`, `liquid`, `ink`. `direction` vale também em `smooth`, `cover`, `reveal`, `wind`, `blinds` e `liquid`.

Migração v11→v12: acrescenta `false`; um v11 que já tenha o campo é recusado. O original é copiado para `<nome>.v11-backup.aceclip` antes de regravar.

## Versão 11 (antiga, só leitura)

Exemplo completo: `tests/fixtures/projects/v11_reference.aceclip`. Acrescenta à v10, em cada clipe, `stack` (obrigatório): `null` ou `{"top", "bottom", "split"}`.

- `top` e `bottom`: recortes `{"x", "y", "width", "height"}`, inteiros em décimos de milésimo da imagem já girada (10000 = a largura ou a altura inteira). Dentro da imagem, cada lado com pelo menos 400.
- `split`: 150 a 850, milésimos da altura da tela para `top`.
- Cada recorte cobre o seu lugar; se a proporção não bater (o formato do projeto mudou), a sobra é cortada, sem esticar.
- Com `stack`, `zoom` e `focus_x`/`focus_y` valem sobre a tela já montada. Sem ele, "Cheia" é só zoom e foco, como nas versões anteriores.
- Só em clipes de vídeo; a interface não oferece em fotos.

Migração v10→v11: acrescenta `stack: null`; um v10 que já tenha o campo é recusado. O original é copiado para `<nome>.v10-backup.aceclip` antes de regravar. É versão nova, e não ajuste da v10, porque já há projetos v10 salvos por versões de desenvolvimento.

## Versão 10 (antiga, só leitura)

Exemplo completo: `tests/fixtures/projects/v10_reference.aceclip`. Acrescenta à v9 (todos obrigatórios):

| Onde | Campo | Significado e limites | Neutro |
|---|---|---|---|
| mídia, `video` | `still` | foto: `duration` da mídia é a combinada, não a do arquivo | `false` |
| clipe (vídeo) | `effects` | lista em ordem, no máximo um de cada `kind`: `shake`, `glitch`, `vhs`, `blur`, `vignette`, `lut`. `amount`: valor animável, 0 a 100. `speed`: 10 a 400 (%). `file`: `{"path", "relative_path"}` de um `.cube`, só em `lut` (`null` nos outros) | `[]` |
| clipe | `speed_ramp` | velocidade variável: 2 a 10 pontos `{"time", "percent"}`, em ordem. `time`: fração, segundos do arquivo (como nos keyframes; pode ficar fora do trecho usado). `percent`: 25 a 400. Com pontos, `speed` é 1. Igual em todos os clipes vinculados; nunca em fotos | `[]` |
| `transition_out.kind` | | aceita também `whip`, `spin`, `glitch`, `rgb_split`, `light`, `distort`. `direction` vale em `wipe`, `slide`, `whip`, `spin` e `light`; os outros gravam `left` | |
| `caption_style` | `animation` | `none`, `word_by_word`, `bounce`, `beat`, `shake`, `zoom`, `typewriter` | `none` |
| | `animation_speed`, `animation_intensity` | 25 a 400 (%); 0 a 100 | 100; 50 |
| | `scale` | 50 a 200, % sobre `size` | 100 |
| | `offset_y` | −50 a 50, % da altura da tela sobre `position` (positivo desce) | 0 |
| | `spacing` | −10 a 50, % da altura da letra, entre as letras | 0 |
| | `glow` | `#RRGGBB` do brilho de neon, ou `null` | `null` |
| | `shadow` | 0 a 100, ou `null` = a sombra que cada `background` já tinha | `null` |
| | `emphasis` | `#RRGGBB` das palavras marcadas | `#FF3D3D` |
| `captions[]` | `emphasis` | posições, a partir de 0, das palavras marcadas em `text` separado por espaços | `[]` |
| sobreposição | `kind` | aceita também `video` | |
| sobreposição (`video`) | `media_id` | mídia do projeto, com vídeo (não pode ser removida enquanto usada) | `null` |
| | `source_in` | fração, em segundos do arquivo, antes do fim dele | 0 |
| | `loop` | no fim do arquivo, recomeça do zero (não de `source_in`), até `end`; sem ele, o vídeo some quando o arquivo acaba | `false` |
| | `blend` | `normal` ou `screen` (soma a luz: o fundo preto some) | `normal` |
| | `fill` | cobre a tela, sem `position` nem `size` | `false` |

- `effects` em clipe de áudio e campos de vídeo em imagem ou texto só aceitam o valor neutro.
- **Exportação:** transições novas (9.11), legendas animadas (9.12), efeitos e vídeos por cima (9.13) e fotos (9.14) já são desenhados. Uma foto é gravada com `duration` de 3600 s, e o clipe novo começa em 1800 s.
- **Ordem dos efeitos:** a tabela de cores vale primeiro, junto da cor do clipe; os outros, na ordem da lista.

Migração v9→v10: acrescenta os valores neutros (nada muda no vídeo); um v9 que já tenha um desses campos é recusado. Antes de regravar um v9, o original é copiado para `<nome>.v9-backup.aceclip`. A 1.0.0 recusa um v10 pedindo atualização.

## Versão 9 (antiga, só leitura)

Exemplo completo: `tests/fixtures/projects/v9_reference.aceclip`. Acrescenta à v8:

- `caption_style.font_file`: `null` ou `{"path", "relative_path"}` de uma fonte do usuário; com ele, `font` é a família lida do arquivo (qualquer nome).
- `overlays` (lista, na ordem de empilhamento: a última fica por cima): `overlay_id` (UUID), `kind` (`image`/`text`), `start` e `end` (quadros da timeline, `end > start`), `position` (`top_left`, `top`, `top_right`, `left`, `center`, `right`, `bottom_left`, `bottom`, `bottom_right`), `size` (1–100, % do lado menor da tela), `opacity` (0–100), `image` (`{"path", "relative_path"}` numa imagem PNG/JPG/WebP, `null` num texto), `text`, `font`, `font_file` e `color` (`#RRGGBB`; usados só em textos).

Caminhos de imagens e fontes seguem a regra das mídias: absoluto e, se der, relativo à pasta do projeto, usado quando o absoluto sumiu. Migração v8→v9: `overlays: []` e `font_file: null`; um v8 que já tenha um desses campos é recusado.

## Versão 8 (antiga, só leitura)

Exemplo completo: `tests/fixtures/projects/v8_reference.aceclip`. Acrescenta à v7 o objeto obrigatório `caption_style`: `font` (uma de `Anton`, `Impact`, `Arial Black`, `Segoe UI Black`, `Bahnschrift`), `size` (`small`/`medium`/`large`), `position` (`bottom`/`middle`/`top`), `text_color` (`#RRGGBB`), `highlight` (`#RRGGBB` ou `null` para sem destaque), `background` (`outline`/`box`/`none`) e `uppercase`. Guarda os campos, não o nome de um modelo pronto.

Migração v7→v8: acrescenta o estilo padrão (Anton, médio, embaixo, branco, destaque `#F2A81D`, contorno, sem maiúsculas), que gera exatamente o visual de antes; um v7 que já tenha o campo é recusado.

## Versão 7 (antiga, só leitura)

Exemplo completo: `tests/fixtures/projects/v7_reference.aceclip` (a referência v6 com o primeiro corte em clarão). Igual à v6, mas `transition_out.kind` aceita também `fade_black` (escurecer, passa pelo preto), `flash` (clarão, passa pelo branco), `zoom`, `pixelate`, `circle` e `blur`. `direction` continua obrigatório; só `wipe` e `slide` o usam (os outros gravam `left`).

Migração v6→v7: só troca `format_version` (todo arquivo v6 é um v7 válido). Um AceClip anterior recusa um v7 pedindo atualização, em vez de falhar num tipo de transição desconhecido.

## Versão 6 (antiga, só leitura)

Exemplo completo: `tests/fixtures/projects/v6_reference.aceclip` (um teste garante que o AceClip gera exatamente esse conteúdo). Acrescenta à v5 a lista obrigatória `beat_corrections` (pode ser vazia), no máximo uma por mídia, em ordem de `media_id`. Cada correção:

| Campo | Significado e limites |
|---|---|
| `media_id` | a música corrigida (precisa estar em `media`) |
| `offset_ms` | inteiro de −10000 a 10000: soma a todas as batidas (positivo atrasa) |
| `bpm_milli` | `null` = batidas detectadas na análise; inteiro de 30000 a 300000 = andamento fixo em milésimos de BPM (grade com intervalos iguais) |
| `anchor_ms` | com andamento fixo: uma batida da grade em ms do arquivo, antes do deslocamento (≥ 0); sem andamento fixo, sempre 0 |

- O mapa da música (batidas detectadas) **não** vai para o arquivo: fica no cache (`cache/music`). Sem andamento fixo, o deslocamento vale sobre o que a análise atual detectar; com andamento fixo, a grade não depende do cache.
- Uma correção que não muda nada (deslocamento 0 e sem andamento fixo) não é gravada.
- Remover uma mídia remove a correção dela no mesmo passo (desfazer traz de volta).
- As batidas só ajudam a editar (desenho, encaixe e escolha de onde pôr zoom e sons): sozinhas, não mudam a exportação.
- Da Etapa 9.2 à 9.16 o app ignorava este campo e o gravava vazio; desde a 9.19 ele vale de novo.

Migração v5→v6: acrescenta `beat_corrections: []`; um arquivo v5 que já tenha o campo é recusado. Antes de regravar um v5, o original é copiado para `<nome>.v5-backup.aceclip`.

## Versão 5 (antiga, só leitura)

Exemplo completo: `tests/fixtures/projects/v5_reference.aceclip` (um teste garante que o AceClip gera exatamente esse conteúdo). Acrescenta à v4 a lista obrigatória `captions` (pode ser vazia). Cada legenda:

| Campo | Significado e limites |
|---|---|
| `caption_id` | UUID |
| `media_id` | a gravação a que pertence (precisa estar em `media`) |
| `start_ms`, `end_ms` | milissegundos **da gravação**, inteiros; `end_ms > start_ms` |
| `text` | 1 a 200 caracteres, NFC, sem caracteres de controle além da quebra de linha (`\n`) |
| `words` | lista de `{start_ms, end_ms, text}` dentro da legenda e em ordem; vazia quando o texto foi editado |

- As legendas ficam presas ao tempo da gravação, não à timeline: aparecem onde aquele trecho estiver na timeline (passando pelo corte, pela posição e pela velocidade de cada clipe). Clipes vinculados (vídeo e áudio) mostram a legenda uma vez; dois usos separados do mesmo trecho mostram duas.
- Duas legendas da mesma gravação não podem se sobrepor.
- Remover uma mídia remove as legendas dela no mesmo passo (desfazer traz de volta).

Migração v4→v5: acrescenta `captions: []`; um arquivo v4 que já tenha o campo é recusado. Antes de regravar um v4, o original é copiado para `<nome>.v4-backup.aceclip`.

## Versão 4 (antiga, só leitura)

Exemplo completo: `tests/fixtures/projects/v4_reference.aceclip` (um teste garante que o AceClip gera exatamente esse conteúdo). Acrescenta à v3, em **todo** clipe (obrigatórios):

| Campo | Significado e limites |
|---|---|
| `zoom` | valor animável, em % sobre o encaixe, 10 a 400. 100 = a imagem inteira cabe na tela, como até a v3 |
| `focus_x`, `focus_y` | valor animável, 0 a 1000 (décimos de %): o ponto da imagem original que fica no centro da tela. 500/500 = centro |

- Clipes de áudio só aceitam os valores neutros (`zoom` 100, foco 500/500).
- O foco é medido na imagem original (já girada), não na tela: o mesmo valor serve para qualquer resolução do projeto. Não há limite que impeça bordas pretas: com o foco perto da borda, ou zoom abaixo do de cobertura, aparece preto.
- Não existe um retângulo de corte separado: escolher a área visível é zoom + foco.

Trocar o formato do projeto (Etapa 4.5) só muda `resolution`, que existe desde a v1: não há versão nova.

Migração v3→v4: acrescenta o enquadramento neutro (nada muda no vídeo); um arquivo v3 que já tenha esses campos é recusado. Antes de regravar um v3, o original é copiado para `<nome>.v3-backup.aceclip`.

## Versão 3 (antiga, só leitura)

Exemplo completo: `tests/fixtures/projects/v3_reference.aceclip` (um teste garante que o AceClip gera exatamente esse conteúdo). Acrescenta à v2, com todos os campos obrigatórios:

| Onde | Campo | Significado e limites |
|---|---|---|
| clipe | `speed` | fração; velocidade constante de 1/4 a 4 |
| clipe (áudio) | `volume` | valor animável, em %, 0 a 200 (100 = original) |
| clipe (vídeo) | `brightness`, `contrast`, `saturation` | valor animável, -100 a 100 (0 = sem mudança) |
| clipe | `fade_in`, `fade_out` | quadros; juntos não passam da duração. Em áudio é fade de volume; em vídeo, do/para o preto |
| clipe (vídeo) | `transition_out` | `null` ou `{kind: fade/wipe/slide, duration (quadros), direction: left/right/up/down}` na emenda com o clipe seguinte |
| trilha | `muted` (áudio), `hidden` (vídeo), `locked` | booleanos |
| projeto | `markers` | lista de `{marker_id, frame, label (até 60, pode ser vazio), color "#rrggbb"}`, por posição |

- **Valor animável:** `{"base": int, "keyframes": [{"time": fração, "value": int, "interpolation": "linear"|"hold"}]}`. `time` é o instante **no arquivo de origem** (aparar, dividir e mover não deslocam os keyframes); lista vazia = valor fixo `base`. Com keyframes, `base` é ignorado (fica guardado para quando forem removidos); antes do primeiro vale o primeiro e depois do último vale o último; `interpolation` descreve o trecho que **sai** do keyframe.
- **Velocidade:** o trecho usado é `source_in + duração × velocidade`; os dois clipes vinculados têm a mesma velocidade.
- **Transição:** ocupa os quadros `[corte - ⌊d/2⌋, corte + ⌈d/2⌉)`; num clipe com transição nas duas pontas, as janelas não podem se cruzar. Os clipes continuam sem se sobrepor. O da esquerda usa ⌈d/2⌉ quadros além do seu fim e o da direita ⌊d/2⌋ antes do seu início (multiplicados pela velocidade); o arquivo precisa ter essa sobra e o corte precisa ser de clipes encostados, senão o projeto é recusado.
- **Exportação:** desde a 3.9 todos os campos da v3 são aplicados; desde a 4.4, também os da v4.

Migração v2→v3: acrescenta valores neutros (nada muda no vídeo); um arquivo v2 que já tenha esses campos é recusado. Antes de regravar um v2, o original é copiado para `<nome>.v2-backup.aceclip`.

## Versão 2 (antiga, só leitura)

Exemplo completo: `tests/fixtures/projects/v2_reference.aceclip` (um teste garante que o AceClip gera exatamente esse conteúdo). Acrescenta à v1:

- `media`: lista de arquivos usados. Cada um com `media_id` (UUID), `path` (absoluto), `relative_path` (a partir da pasta do projeto, com `/`; `null` se estiver em outra unidade), `size_bytes`, `modified_ns`, `duration`, `video` (ou `null`: `index`, `codec_name`, `width`, `height`, `frame_rate` ou `null`, `variable_frame_rate`, `rotation`) e `audio` (lista: `index`, `codec_name`, `sample_rate`, `channels`, `title`).
- `timeline.tracks`: em ordem (entre as trilhas de vídeo, a posterior fica por cima). Cada uma com `track_id`, `kind` (`video`/`audio`) e `clips`: `clip_id`, `media_id`, `stream_index`, `start` e `duration` (quadros do projeto), `source_in` e `link_id` (ou `null`). O tipo do clipe é o da trilha.
- Valores exatos (`duration` da mídia, `source_in`) são `{"numerator", "denominator"}` inteiros; nunca decimais.
- Os metadados da mídia são gravados: o projeto abre e a timeline é validada **mesmo com o arquivo ausente**.
- Se o caminho absoluto não existir e o relativo apontar para um arquivo com o mesmo tamanho (pasta do projeto movida), ele é usado; o arquivo em disco só muda no próximo salvamento. Religar manualmente ainda não existe.

## Versão 1 (antiga, só leitura)

Exemplo (é o arquivo de referência `tests/fixtures/projects/v1_reference.aceclip`; um teste garante que continua abrindo):

```json
{
  "format_name": "AceClip",
  "format_version": 1,
  "project_id": "6f1c2b7e-3d7a-4c39-9b1e-2a8d5f0c4e11",
  "name": "Edição — Highlights",
  "created_at": "2026-12-05T12:00:00Z",
  "modified_at": "2026-12-05T12:30:15.250000Z",
  "frame_rate": { "numerator": 30000, "denominator": 1001 },
  "resolution": { "width": 1080, "height": 1920 }
}
```

- Todos os campos são obrigatórios; **campos desconhecidos são recusados**. Adicionar ou mudar campos exige nova `format_version` e migração.
- Tipos estritos: números precisam ser inteiros JSON (`"1920"` é recusado).
- Datas gravadas em UTC com sufixo `Z`; na leitura qualquer fuso explícito é aceito, data sem fuso é recusada.
- Arquivo gravado em UTF-8 sem BOM, indentado, caracteres não ASCII legíveis (sem `ç`), com quebra de linha final. Leitura aceita BOM.

## Abertura e gravação
- Extensão `.aceclip` obrigatória (maiúsculas/minúsculas indiferentes).
- **Gravação atômica:** grava em `.<nome>.<aleatório>.tmp` na mesma pasta, `fsync`, depois `os.replace`. Se algo falhar, o arquivo anterior fica intacto e o temporário é removido. `PermissionError` no `replace` (antivírus/indexador) é tentado até 5 vezes.
- A pasta de destino precisa existir; o repositório não cria pastas.
- **Abertura:** limite de 50 MB; ordem de verificação: arquivo existe → UTF-8 → JSON → `format_name` → `format_version` → estrutura → regras do domínio.
- Erros (`app/infrastructure/project_files/errors.py`), todos com mensagem para o usuário e o caminho do arquivo: `ProjectNotFoundError`, `ProjectReadError`, `ProjectFormatError`, `UnsupportedProjectVersionError`, `ProjectWriteError`.
- Ainda não há: backup a cada salvamento normal nem bloqueio contra edição simultânea. A recuperação depois de uma queda (7.4) usa cópias na pasta do app, fora do arquivo do projeto.

## Migrações
- Ao abrir, `JsonProjectRepository.open()` lê `format_version` e aplica as migrações em sequência (N→N+1→…→atual) **em memória**; o arquivo em disco não muda. Depois valida o resultado com o esquema atual e as regras do domínio.
- `open()` devolve `LoadedProject(project, source_version, migrated)`. `load()` devolve só o projeto.
- Migração ausente na cadeia → `UnsupportedProjectVersionError` ("não podem mais ser abertos"). Dado inesperado durante a migração → `ProjectFormatError` indicando as versões. Migração que não atualiza `format_version` → `RuntimeError` (bug do AceClip, não do arquivo).
- Não há conversão para versões **anteriores** (downgrade).
- **Backup antes de sobrescrever (Etapa 1.4, implementado):** ao salvar um projeto migrado **sobre o arquivo original**, `ProjectUseCases` primeiro copia o original para `<nome>.v<versão>-backup.aceclip` (ou `-2`, `-3`... sem nunca sobrescrever backups). Se o backup falhar, o original não é sobrescrito. "Salvar como" em outro arquivo não faz backup (o original fica intacto). O backup é feito uma vez por abertura. Vale também para uma cópia de recuperação deixada por um AceClip anterior.

### Como adicionar uma versão do formato
1. Criar `schema_v{N+1}.py` com o novo esquema; manter os anteriores.
2. Em `codec.py`, apontar `CURRENT_FORMAT_VERSION` e `project_to_document`/`document_to_project` para a nova versão.
3. Em `migrations.py`, escrever uma função pura `_v{N}_to_v{N+1}(document) -> document` que atualiza `format_version` e registrá-la em `MIGRATIONS[N]`.
4. Adicionar `tests/fixtures/projects/v{N+1}_reference.aceclip` e **manter** os arquivos de referência antigos: `test_every_reference_version_still_opens` garante que todos continuam abrindo.
5. Testes específicos da migração (campos convertidos, valores padrão) e atualização deste documento e do CHANGELOG.

`test_real_migration_chain_is_complete` falha se a cadeia tiver buracos; `test_reference_fixture_exists_for_current_version` falha se faltar o arquivo de referência da versão atual.

## Regras do modelo (validadas no domínio)
| Campo | Regra |
|---|---|
| `project_id` | UUID; normalizado para minúsculas sem chaves. Projetos novos usam UUID4. |
| `name` | Texto NFC, sem espaços nas pontas, 1–200 caracteres, sem caracteres de controle. |
| `created_at`, `modified_at` | Data/hora com fuso; `modified_at >= created_at`; alterações nunca fazem `modified_at` voltar no tempo. |
| `frame_rate` | Fração exata `numerador/denominador` (ex.: `30000/1001`), positiva, até 1000 fps, normalizada (`60/2` → `30`). Texto aceita `"30"` ou `"30000/1001"`; decimais como `"29.97"` são recusados por serem ambíguos. |
| `resolution` | Largura e altura inteiras, pares, entre 16 e 16384 px. |

Alterações (`rename`, `change_frame_rate`, `change_resolution`) validam tudo antes de mudar qualquer campo e atualizam `modified_at`.

No v1 ainda não havia marcadores. A migração v1→v2 só acrescenta `media: []` e `timeline: {"tracks": []}`; um arquivo v1 que já tenha esses campos é recusado. Antes de regravar um v1, o original é copiado para `<nome>.v1-backup.aceclip`.
