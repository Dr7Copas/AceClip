# Formato `.aceclip`

Documento JSON UTF-8 com extensão `.aceclip`. Campos obrigatórios: `format_name` (`AceClip`), `format_version` e `project_id`. Datas ISO 8601 com timezone. Mídias são referenciadas por caminho/metadados, sem incorporar originais. Validar ao abrir, salvar atomicamente e implementar migrações explícitas.

## Situação
- **Modelo de domínio (Etapa 1.1, implementado):** `app/domain/project/` (`AceClipProject`, `Resolution`) e `app/domain/frame_rate.py` (`FrameRate`). Dataclasses puras, sem dependência de formato de arquivo.
- **Serialização e repositório (Etapa 1.2, implementado):** `app/infrastructure/project_files/` — `JsonProjectRepository.save/load`, esquema v1 em pydantic, gravação atômica em `app/infrastructure/filesystem/atomic_write.py`.
- **Migrações (Etapa 1.3):** `app/infrastructure/project_files/migrations.py`. Versões maiores que a atual são recusadas com pedido de atualização do app.
- **Versão 2 (Etapa 2.4, atual):** mídia e timeline.

## Versão 2 (atual)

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
- Ainda não há: backup a cada salvamento normal, recuperação após falha (autosave), bloqueio contra edição simultânea.

## Migrações
- Ao abrir, `JsonProjectRepository.open()` lê `format_version` e aplica as migrações em sequência (N→N+1→…→atual) **em memória**; o arquivo em disco não muda. Depois valida o resultado com o esquema atual e as regras do domínio.
- `open()` devolve `LoadedProject(project, source_version, migrated)`. `load()` devolve só o projeto.
- Migração ausente na cadeia → `UnsupportedProjectVersionError` ("não podem mais ser abertos"). Dado inesperado durante a migração → `ProjectFormatError` indicando as versões. Migração que não atualiza `format_version` → `RuntimeError` (bug do AceClip, não do arquivo).
- Não há conversão para versões **anteriores** (downgrade).
- **Backup antes de sobrescrever (Etapa 1.4, implementado):** ao salvar um projeto migrado **sobre o arquivo original**, `ProjectUseCases` primeiro copia o original para `<nome>.v<versão>-backup.aceclip` (ou `-2`, `-3`... sem nunca sobrescrever backups). Se o backup falhar, o original não é sobrescrito. "Salvar como" em outro arquivo não faz backup (o original fica intacto). O backup é feito uma vez por abertura.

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

Marcadores ainda não existem. A migração v1→v2 só acrescenta `media: []` e `timeline: {"tracks": []}`; um arquivo v1 que já tenha esses campos é recusado. Antes de regravar um v1, o original é copiado para `<nome>.v1-backup.aceclip`.
