# Formato `.aceclip`

Documento JSON UTF-8 com extensão `.aceclip`. Campos obrigatórios: `format_name` (`AceClip`), `format_version` e `project_id`. Datas ISO 8601 com timezone. Mídias são referenciadas por caminho/metadados, sem incorporar originais. Validar ao abrir, salvar atomicamente e implementar migrações explícitas. O modelo inicial está em `app/domain/project/project.py`; repositório e serialização ainda precisam ser implementados.
