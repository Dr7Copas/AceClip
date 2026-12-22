"""O que o formato v10 já guarda e a exportação ainda não faz.

Exportar ignorando em silêncio entregaria um vídeo diferente do projeto: a exportação
recusa. A 9.14 tira daqui o que falta."""

from app.domain.project import AceClipProject


def not_rendered(project: AceClipProject) -> tuple[str, ...]:
    """Nomes, para o usuário, dos recursos usados que a exportação ainda não faz."""
    clips = tuple(project.timeline.clips())
    media = project.media_by_id
    found = []
    videos = (media[clip.media_id].info.video for clip in clips)
    if any(video is not None and video.still for video in videos):
        found.append("fotos na timeline")
    return tuple(found)
