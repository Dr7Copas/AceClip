"""Amostra de uma transição no corte do usuário: os últimos quadros do clipe que sai e os
primeiros do que entra, em tamanho pequeno, pelo mesmo grafo da exportação.

Não usa a sobra do arquivo além do corte, então existe amostra até onde a transição não cabe;
por isso o movimento dentro dos clipes não é exatamente o do vídeo final."""

from app.application.use_cases.render_plan import clip_segment
from app.domain.export.plan import RenderPlan, TransitionSegment
from app.domain.project import AceClipProject
from app.domain.timeline import Direction, TrackKind, TransitionKind

SAMPLE_SECONDS = 0.6
SAMPLE_SIDE = 320  # lado maior da imagem
SAMPLE_PICTURES = 12  # quadros guardados, lado a lado, numa imagem só


def sample_plan(
    project: AceClipProject, clip_id: str, kind: TransitionKind, direction: Direction
) -> RenderPlan | None:
    """No corte depois do clipe (ou do vídeo vinculado a ele); None se nada encosta nele."""
    timeline = project.timeline
    left = next((c for c in timeline.group(clip_id) if c.kind is TrackKind.VIDEO), None)
    if left is None:
        return None
    track = timeline.find(left.clip_id)[0]
    right = next((c for c in track.clips if c.start == left.end), None)
    if right is None:
        return None
    rate = project.frame_rate
    frames = max(SAMPLE_PICTURES, round(SAMPLE_SECONDS * rate.as_float()))
    media = project.media_by_id
    leaving = max(left.start, left.end - frames)
    segment = TransitionSegment(
        frames,
        clip_segment(media[left.media_id], left, leaving, frames, rate),
        clip_segment(media[right.media_id], right, right.start, frames, rate),
        kind.value,
        direction.value,
    )
    size = project.resolution
    shrink = min(1.0, SAMPLE_SIDE / max(size.width, size.height))
    width, height = (max(16, round(v * shrink / 2) * 2) for v in (size.width, size.height))
    return RenderPlan(rate, width, height, frames, (segment,), ())
