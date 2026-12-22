"""O que o formato v10 já guarda e a exportação ainda não faz.

Exportar ignorando em silêncio entregaria um vídeo diferente do projeto: a exportação
recusa. Cada etapa do Bloco B (9.11 a 9.14) tira daqui o que passar a fazer."""

from app.domain.captions import DEFAULT_CAPTION_STYLE, CaptionStyle
from app.domain.overlays import OverlayKind
from app.domain.project import AceClipProject
from app.domain.timeline import TransitionKind

_TRANSITIONS = frozenset(
    {
        TransitionKind.WHIP, TransitionKind.SPIN, TransitionKind.GLITCH,
        TransitionKind.RGB_SPLIT, TransitionKind.LIGHT, TransitionKind.DISTORT,
    }
)  # fmt: skip
_CAPTION_FIELDS = (
    "animation", "scale", "offset_y", "spacing", "glow", "shadow",
)  # fmt: skip


def not_rendered(project: AceClipProject) -> tuple[str, ...]:
    """Nomes, para o usuário, dos recursos usados que a exportação ainda não faz."""
    clips = tuple(project.timeline.clips())
    media = project.media_by_id
    found = []
    if any(clip.effects for clip in clips):
        found.append("efeitos nos clipes")
    if any(c.transition_out is not None and c.transition_out.kind in _TRANSITIONS for c in clips):
        found.append("transições novas")
    if project.captions and _animated(project.caption_style):
        found.append("legendas animadas")
    if any(overlay.kind is OverlayKind.VIDEO for overlay in project.overlays):
        found.append("vídeos por cima")
    videos = (media[clip.media_id].info.video for clip in clips)
    if any(video is not None and video.still for video in videos):
        found.append("fotos na timeline")
    return tuple(found)


def _animated(style: CaptionStyle) -> bool:
    return any(
        getattr(style, name) != getattr(DEFAULT_CAPTION_STYLE, name) for name in _CAPTION_FIELDS
    )
