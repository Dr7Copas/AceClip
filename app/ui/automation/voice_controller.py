"""Liga a janela "Música e voz" à leitura do áudio (em background) e ao projeto."""

from app.application.use_cases.voice_mix import (
    MixSettings,
    TrackRole,
    VoiceMix,
    mix_tracks,
    plan_voice_mix,
    without_animation,
)
from app.domain.project import AceClipProject
from app.domain.timeline import Timeline
from app.ui.automation.controller import UNAVAILABLE, TimelineAutomation, clip_count
from app.ui.automation.voice_dialog import VoiceDialog

TITLE = "Música e voz"
NO_AUDIO = "Coloque na timeline um clipe com som antes."


class VoiceMixController(TimelineAutomation):
    READ_TITLE = "Ler áudio para música e voz"
    LABEL = "música e voz"
    REMOVE_LABEL = "voltar ao volume fixo"

    def _create(self, project: AceClipProject) -> VoiceDialog | None:
        tracks = mix_tracks(project)
        if self.loader.waveforms is None or not tracks:
            self._prompts.show_error(TITLE, UNAVAILABLE if tracks else NO_AUDIO)
            return None
        return VoiceDialog(tracks, self._window)

    def _calculate(self, project: AceClipProject, settings: MixSettings) -> None:
        reason = _missing_choice(settings)
        if reason:
            self.dialog.show_result(reason, False)
            return
        if not self._levels_ready(project, settings.tracks(TrackRole.VOICE)):
            return
        mix = plan_voice_mix(project, self.loader.levels, settings)
        if mix.target_db is not None:
            self.dialog.show_target(mix.target_db)
        changed = clip_count(mix.lowered_clips + mix.leveled_clips)
        self._show(mix, mix.lowered, f"Volume ajustado em {changed}.")
        self.dialog.show_result(_summary(mix, settings), mix.timeline != project.timeline)

    def _fixed(self, project: AceClipProject, settings: MixSettings) -> tuple[Timeline, str]:
        chosen = settings.tracks(TrackRole.VOICE) | settings.tracks(TrackRole.LOWER)
        mix = without_animation(project, chosen)
        return mix.timeline, f"{clip_count(mix.leveled_clips)} no volume fixo."


def _missing_choice(settings: MixSettings) -> str:
    if settings.duck is None and not settings.level:
        return "Marque o que fazer: abaixar a música, nivelar a voz ou os dois."
    if not settings.tracks(TrackRole.VOICE):
        return "Diga qual trilha é a voz."
    if settings.duck is not None and not settings.tracks(TrackRole.LOWER):
        return "Diga qual trilha abaixar quando há fala, ou desmarque essa parte."
    return ""


def _summary(mix: VoiceMix, settings: MixSettings) -> str:
    parts = []
    if settings.duck is not None:
        times = len(mix.lowered)
        if not times:
            parts.append("Nenhuma fala encontrada: aproxime o limite de volume de -45 dB.")
        elif not mix.lowered_clips:
            parts.append("Nenhum clipe a abaixar onde há fala.")
        else:
            parts.append(
                f"A música abaixa {times} {'vez' if times == 1 else 'vezes'}, em "
                f"{clip_count(mix.lowered_clips)}."
            )
    if settings.level:
        if mix.level_range is None:
            parts.append("Nenhuma frase para nivelar.")
        else:
            low, high = mix.level_range
            parts.append(
                f"{mix.phrases} frases, hoje de {low:.0f} a {high:.0f} dB, vão para "
                f"{mix.target_db} dB."
            )
        if mix.limited:
            parts.append(f"{mix.limited} continuam mais baixas: o volume máximo é 200%.")
    if mix.skipped:
        parts.append(f"{clip_count(mix.skipped)} com volume já animado: sem mudança.")
    return " ".join(parts)
