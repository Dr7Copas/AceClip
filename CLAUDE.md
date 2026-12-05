# Instruções permanentes — AceClip

Você está desenvolvendo o AceClip, editor de vídeo desktop para Windows 10/11 x64.

Antes de alterar: leia README.md e os documentos relevantes em docs/, inspecione o código real, identifique riscos e apresente um plano curto.

## Arquitetura
- Separe domínio, aplicação, infraestrutura e interface.
- Widgets não contêm regras de negócio nem executam renderização diretamente.
- Timeline e formato de projeto independem da UI.
- Tarefas longas executam em background, com progresso, cancelamento, logs e erros.
- Edição não destrutiva: preserve as mídias originais.
- IA, GPU, FFmpeg, cache e armazenamento devem ser modulares.
- Detecte suporte real dos encoders; use fallback CPU.

## Qualidade
- Não crie módulos monolíticos ou arquivos gigantes.
- Não apresente placeholders como funcionalidades prontas.
- Não declare tarefas concluídas sem executar testes.
- Adicione testes, trate erros e atualize documentação.
- Respeite licenças de dependências, codecs, modelos e assets.
- Nunca inclua credenciais, vídeos pessoais, modelos pesados ou builds no Git.

## Identidade imutável
Aplicativo/interface `AceClip`; executável `AceClip.exe`; instalador `AceClip_Setup.exe`; extensão `.aceclip`; pasta e repositório `AceClip`.

## Fluxo de trabalho
1. Analisar.
2. Planejar arquivos e riscos.
3. Implementar em etapas pequenas.
4. Executar testes e verificações.
5. Corrigir regressões.
6. Relatar arquivos alterados, testes, resultados e limitações.

Nunca afirme que uma função está pronta se apenas a interface foi criada.
