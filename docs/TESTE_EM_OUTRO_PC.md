# Teste em outro PC (Etapa 8.4)

O teste no Windows limpo é feito por um amigo do usuário, com o instalador da versão 0.9.0. O ideal é um PC sem Python, sem FFmpeg e, se der, sem placa NVIDIA. Windows 10 (1809 ou mais novo) ou 11, 64 bits, com ~1 GB livre (mais 574 MB para o modelo de legendas).

## Roteiro
1. Abrir o `AceClip_Setup.exe`. O Windows avisa que o programa é desconhecido, porque ele não tem assinatura digital: **Mais informações › Executar assim mesmo**. Só faça isso com o arquivo recebido direto de quem fez o AceClip.
2. Instalar e abrir o AceClip pelo menu Iniciar.
3. Criar um projeto, importar um vídeo curto e colocá-lo na timeline.
4. Tocar, cortar e desfazer.
5. Exportar e abrir o MP4 num player.
6. Salvar, fechar o AceClip e abrir o arquivo `.aceclip` com dois cliques.
7. Opcional: Arquivo › Modelos de IA…, instalar o modelo e gerar legendas de um vídeo de ~1 minuto. Sem placa de vídeo é lento.

## O que mandar de volta
- Até qual passo funcionou, e uma foto ou captura de qualquer erro.
- Windows 10 ou 11, processador e placa de vídeo.
- Se algo falhou: `aceclip.log`, na pasta `%LOCALAPPDATA%\AceClip\logs`. O log contém os nomes das pastas e dos vídeos usados; quem manda pode olhar antes.

Para remover: Configurações do Windows › Aplicativos › AceClip. Projetos, configurações e modelos ficam em `%LOCALAPPDATA%\AceClip` e `%APPDATA%\AceClip`.

## Resultado
2026-12-22: o usuário informou que funcionou. Não foram informados o Windows, o processador, a placa de vídeo nem quais passos foram feitos; por isso, exportar e gerar legendas sem placa NVIDIA num PC limpo continua sem confirmação.
