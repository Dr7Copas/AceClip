"""O que o formato v10 já guarda e a exportação ainda não faz.

Exportar ignorando em silêncio entregaria um vídeo diferente do projeto: a exportação
recusa. Cada etapa do Bloco B (9.13 e 9.14) tira daqui o que passar a fazer."""

from app.domain.overlays import OverlayKind
from app.domain.project import AceClipProject


def not_rendered(project: AceClipProject) -> tuple[str, ...]:
    """Nomes, para o usuário, dos recursos usados que a exportação ainda não faz."""
    clips = tuple(project.timeline.clips())
    media = project.media_by_id
    found = []
    if any(clip.effects for clip in clips):
        found.append("efeitos nos clipes")
    if any(overlay.kind is OverlayKind.VIDEO for overlay in project.overlays):
        found.append("vídeos por cima")
    videos = (media[clip.media_id].info.video for clip in clips)
    if any(video is not None and video.still for video in videos):
        found.append("fotos na timeline")
    return tuple(found)
