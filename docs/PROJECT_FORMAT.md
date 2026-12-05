# Formato `.aceclip`

Documento JSON UTF-8 com extensão `.aceclip`. Campos obrigatórios: `format_name` (`AceClip`), `format_version` e `project_id`. Datas ISO 8601 com timezone. Mídias são referenciadas por caminho/metadados, sem incorporar originais. Validar ao abrir, salvar atomicamente e implementar migrações explícitas.

## Situação
- **Modelo de domínio (Etapa 1.1, implementado):** `app/domain/project/` — `AceClipProject`, `FrameRate`, `Resolution`. Dataclasses puras, sem dependência de formato de arquivo.
- **Serialização e repositório (Etapa 1.2, implementado):** `app/infrastructure/project_files/` — `JsonProjectRepository.save/load`, esquema v1 em pydantic, gravação atômica em `app/infrastructure/filesystem/atomic_write.py`.
- **Migrações:** ainda não implementadas (Etapa 1.3). Hoje só existe a versão 1; versões maiores são recusadas com pedido de atualização do app.

## Versão 1 (atual)

Exemplo (é o arquivo de referência `tests/fixtures/projects/v1_reference.aceclip`; um teste garante que o AceClip grava exatamente esse conteúdo):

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
- Ainda não há: backup da versão anterior, recuperação após falha, bloqueio contra edição simultânea.

## Regras do modelo (validadas no domínio)
| Campo | Regra |
|---|---|
| `project_id` | UUID; normalizado para minúsculas sem chaves. Projetos novos usam UUID4. |
| `name` | Texto NFC, sem espaços nas pontas, 1–200 caracteres, sem caracteres de controle. |
| `created_at`, `modified_at` | Data/hora com fuso; `modified_at >= created_at`; alterações nunca fazem `modified_at` voltar no tempo. |
| `frame_rate` | Fração exata `numerador/denominador` (ex.: `30000/1001`), positiva, até 1000 fps, normalizada (`60/2` → `30`). Texto aceita `"30"` ou `"30000/1001"`; decimais como `"29.97"` são recusados por serem ambíguos. |
| `resolution` | Largura e altura inteiras, pares, entre 16 e 16384 px. |

Alterações (`rename`, `change_frame_rate`, `change_resolution`) validam tudo antes de mudar qualquer campo e atualizam `modified_at`.

Mídia, trilhas e marcadores **ainda não existem** no modelo; entram na Fase 2 junto com uma migração de formato.
