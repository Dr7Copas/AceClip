# Formato `.aceclip`

Documento JSON UTF-8 com extensão `.aceclip`. Campos obrigatórios: `format_name` (`AceClip`), `format_version` e `project_id`. Datas ISO 8601 com timezone. Mídias são referenciadas por caminho/metadados, sem incorporar originais. Validar ao abrir, salvar atomicamente e implementar migrações explícitas.

## Situação
- **Modelo de domínio (Etapa 1.1, implementado):** `app/domain/project/` — `AceClipProject`, `FrameRate`, `Resolution`. Dataclasses puras, sem dependência de formato de arquivo.
- **Serialização, repositório e migrações:** ainda não implementados (Etapas 1.2 e 1.3, em `app/infrastructure`). `format_name`/`format_version` pertencem a essa camada, não ao domínio.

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
