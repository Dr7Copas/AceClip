"""Liga a janela "Zoom e tremida" ao projeto (e à leitura do áudio, só se for preciso)."""

from app.application.use_cases.auto_motion import (
    AutoMotion,
    MotionPlan,
    plan_auto_motion,
    video_track_options,
    without_motion,
)
from app.application.use_cases.voice_mix import mix_tracks
from app.domain.project import AceClipProject
from app.domain.timeline import Timeline
from app.ui.automation.controller import TimelineAutomation, clip_count
from app.ui.automation.motion_dialog import MotionDialog

TITLE = "Zoom e tremida"
NO_VIDEO = "Coloque um vídeo na timeline antes."


class MotionController(TimelineAutomation):
    READ_TITLE = "Ler áudio para zoom e tremida"
    LABEL = "zoom e tremida"
    REMOVE_LABEL = "voltar ao enquadramento fixo"

    def _create(self, project: AceClipProject) -> MotionDialog | None:
        videos = video_track_options(project.timeline)
        if not videos:
            self._prompts.show_error(TITLE, NO_VIDEO)
            return None
        has_beats = bool(self.beat_frames())
        return MotionDialog(videos, mix_tracks(project), self._window, has_beats=has_beats)

    def _calculate(self, project: AceClipProject, settings: MotionPlan) -> None:
        reason = _missing_choice(settings)
        if reason:
            self.dialog.show_result(reason, False)
            return
        if settings.loud_track_id and not self._levels_ready(project, {settings.loud_track_id}):
            return
        result = plan_auto_motion(project, self.loader.levels, settings, self.beat_frames())
        self._show(result, result.ranges, f"Efeito em {clip_count(result.clips)}.")
        self.dialog.show_result(_summary(result), result.timeline != project.timeline)

    def _fixed(self, project: AceClipProject, settings: MotionPlan) -> tuple[Timeline, str]:
        result = without_motion(project, settings.track_id)
        return result.timeline, f"{clip_count(result.clips)} no enquadramento fixo."


def _missing_choice(settings: MotionPlan) -> str:
    if not (settings.on_cuts or settings.on_beats) and settings.loud_track_id is None:
        return "Marque quando: nos cortes, nas batidas ou nos sons fortes."
    if not settings.motion.zoom_percent and not settings.motion.shake:
        return "Marque o efeito: zoom, tremida ou os dois."
    return ""


def _summary(result: AutoMotion) -> str:
    total = result.cuts + result.loud + result.beats
    in_beats = f"{result.beats} em batidas, " if result.beats else ""
    if total:
        parts = [
            f"{total} {'efeito' if total == 1 else 'efeitos'}, em {clip_count(result.clips)}: "
            f"{in_beats}{result.cuts} em cortes e {result.loud} em sons fortes."
        ]
    else:
        parts = ["Nenhum momento encontrado."] if not result.skipped else []
    if result.crowded:
        crowded = "1 corte ficou" if result.crowded == 1 else f"{result.crowded} cortes ficaram"
        parts.append(f"{crowded} sem efeito pelo tempo mínimo entre efeitos.")
    if result.shortened:
        parts.append("O efeito foi encurtado para caber entre as batidas.")
    if result.hurried:
        few = "1 batida ficou" if result.hurried == 1 else f"{result.hurried} batidas ficaram"
        parts.append(f"{few} sem efeito por falta de tempo até a próxima ou até o corte.")
    if result.limited:
        parts.append(f"Em {result.limited}, o zoom parou no máximo de 400%.")
    if result.skipped:
        parts.append(f"{clip_count(result.skipped)} com enquadramento já animado: sem mudança.")
    return " ".join(parts)
