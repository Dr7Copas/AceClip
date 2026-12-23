"""Modo vertical (antes "Gameplay Clips"): de uma gravação longa a um clipe pronto para exportar.

As etapas são as do editor (projeto, importação, destaques, legendas, exportação); aqui
ficam as regras do fluxo, e a interface só as encadeia.
"""

from pathlib import Path

from app.application.commands.timeline import AddHighlights
from app.application.use_cases.workspace import safe_file_name
from app.domain.highlights import Highlight
from app.domain.media import MediaSource
from app.domain.preferences import path_key
from app.domain.project import MAX_NAME_LENGTH, AceClipProject, Resolution
from app.domain.timeline import Layout

GAMEPLAY_RESOLUTION = Resolution(1080, 1920)  # vertical, para Shorts, Reels e TikTok
CLIP_SUFFIX = " - clipe"


def project_name_for(recording: Path) -> str:
    name = " ".join(recording.stem.split()) or "Clipe vertical"
    return name[:MAX_NAME_LENGTH].rstrip() or "Clipe vertical"


def recording_in(project: AceClipProject, recording: Path) -> MediaSource | None:
    """A gravação já importada (o mesmo arquivo, com outra grafia de caminho inclusive)."""
    wanted = path_key(recording)
    return next((s for s in project.media if path_key(s.path) == wanted), None)


def clip_command(
    media_id: str, highlights: list[Highlight], layout: Layout | None = None
) -> AddHighlights:
    """Os destaques escolhidos, em ordem, com o enquadramento escolhido na tela do preview ou,
    sem nenhum, cobrindo a tela pelo centro (sem bordas pretas)."""
    ranges = tuple((h.start, h.end) for h in highlights)
    return AddHighlights(media_id, ranges, fill=True, layout=layout)


def clip_output(source: MediaSource) -> Path:
    """Sugestão de arquivo: ao lado da gravação, nunca por cima dela."""
    return source.path.with_name(f"{safe_file_name(source.path.stem)}{CLIP_SUFFIX}.mp4")


def unavailable_reason(*reasons: str | None) -> str | None:
    """Por que o fluxo não pode começar: o primeiro motivo de importação, análise ou
    exportação indisponível (sem FFmpeg, sem modelo...); None = pode."""
    return next((reason for reason in reasons if reason), None)
