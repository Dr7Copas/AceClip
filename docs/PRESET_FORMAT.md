# Formato `.acepreset`

JSON UTF-8, até 256 KB, com versão própria, independente do formato do projeto. Leitura e gravação em `app/infrastructure/presets/codec.py`. Campos a mais, tipos errados ou valores fora dos limites fazem o arquivo ser recusado inteiro; uma versão maior pede para atualizar o app.

| Campo | Significado e limites |
|---|---|
| `format_name`, `format_version` | `AceClip Preset`, `1` |
| `name`, `description` | 1 a 60 e 0 a 300 caracteres |
| `effects` | `null`, ou lista com `kind` (`shake`, `glitch`, `vhs`, `blur`, `vignette`, `lut`; no máximo um de cada), `amount` (0 a 100), `speed` (10 a 400) e `file` (só em `lut`) |
| `color` | `null`, ou `brightness`, `contrast` e `saturation` (−100 a 100) |
| `motion` | `null`, ou `zoom_percent` (0 a 100), `shake` (0 a 10) e `duration_ms` (200 a 3000); zoom ou tremida acima de 0 |
| `transition` | `null`, ou `kind` (os 15 do projeto), `duration_ms` (20 a 10000) e `direction` |
| `caption_style` | `null`, ou os campos do `caption_style` do projeto v10; `font_file` é um texto ou `null` |

- **`null` é "não mexe nisso".** `"effects": []` é outra coisa: tira os efeitos do clipe.
- Pelo menos uma parte precisa existir. Não há keyframes: são instantes de um arquivo específico.
- A duração da transição é em tempo; ao aplicar, vira quadros na taxa do projeto (no mínimo 1).
- **Arquivos do usuário** (tabela `.cube` e fonte) nunca vão dentro do preset. No arquivo exportado fica só o nome deles. Ao importar, qualquer pasta escrita no arquivo é ignorada, inclusive de rede: o AceClip procura o nome ao lado do `.acepreset` e, no caso da fonte, também na Biblioteca.
- Os presets do usuário ficam em `<dados>/presets/<identificador>.acepreset`, com o caminho completo desses arquivos. Um que não puder ser lido some da lista, com aviso no log, mas continua no disco.
