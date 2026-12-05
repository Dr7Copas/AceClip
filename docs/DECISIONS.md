# Decisões

- Nome oficial único: AceClip.
- Desktop Windows 10/11 x64.
- Python + PySide6 como base inicial.
- FFmpeg como base de mídia/renderização.
- IA modular e opcional, priorizando execução local.
- Detecção de GPU NVIDIA/AMD/Intel com fallback CPU.
- Projetos não destrutivos `.aceclip`.
- Repositório GitHub inicialmente privado.
- Desenvolvimento em Python 3.12 (mínimo suportado continua 3.11).
- FFmpeg de desenvolvimento: build GPL do Gyan via winget. **Pendente:** decidir build LGPL ou GPL para distribuição antes da Fase 8.
- Encoders devem ser validados por encode de teste: o FFmpeg lista `*_amf`/`*_qsv` mesmo sem GPU AMD/Intel (validado em 2026-12-05: só NVENC funcionou nesta máquina).
