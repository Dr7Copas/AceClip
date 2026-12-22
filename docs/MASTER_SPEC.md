# AceClip — Especificação Mestre

## Objetivo
Editor desktop Windows 10/11 x64 para gameplays, clipes curtos, edits musicais e edição manual multipista. Deve combinar automação revisável e controle manual completo.

## Modos
1. **Gameplay Clips:** importar gravações longas, analisar cenas/áudio/movimento, sugerir highlights, transcrever fala, gerar legendas e reencadrar para vertical.
2. **Music Edits** (retirado na 9.2, a pedido do usuário)**:** analisar BPM, batidas, downbeats, drops, pausas e energia; sugerir cortes, transições e variações sincronizadas.
3. **Manual Editor:** timeline multipista de vídeo, áudio, texto e efeitos, com cortes, keyframes, transformações, velocidade, snapping, undo/redo e marcadores.

## Recursos transversais
- Biblioteca de efeitos, overlays, transições, fontes, templates, presets e efeitos sonoros.
- Exportação MP4, MOV, MKV e WebM conforme suporte real.
- Presets YouTube, TikTok, Shorts, Reels e formatos personalizados.
- Legendas automáticas editáveis, com alinhamento por palavra quando suportado.
- IA modular, opcional e local sempre que viável.
- Detecção NVIDIA/AMD/Intel e uso de NVENC/AMF/Quick Sync somente após validar suporte real; fallback CPU.

## Restrições
- Automação automática e semiautomática, sempre revisável.
- Não prometer reconhecimento infalível de kills/vitórias em qualquer jogo.
- Preservar arquivos originais; projetos não destrutivos.
- Modelos grandes opcionais, fora do repositório e do instalador base.
- Registrar origem e licença dos recursos externos.

## Identidade
AceClip; `AceClip.exe`; `AceClip_Setup.exe`; `.aceclip`; pasta e repositório `AceClip`.
