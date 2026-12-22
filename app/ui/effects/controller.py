"""Liga a seção Efeitos do painel ao projeto: cada mudança é um passo de desfazer, e a tabela
de cores é conferida antes de entrar."""

from collections.abc import Callable
from pathlib import Path

from app.application.commands.timeline import SetEffects
from app.application.ports import UserPrompts
from app.application.use_cases import Workspace
from app.application.use_cases.luts import check_lut_file
from app.domain.errors import DomainValidationError
from app.domain.timeline import ClipEffect, TrackKind
from app.ui.screens.effects_section import EffectsSection


def connect_effects(
    section: EffectsSection,
    workspace: Workspace,
    prompts: UserPrompts,
    refresh: Callable[[], None],
    show_status: Callable[[str], None],
) -> None:
    def change(clip_id: str, effects: tuple[ClipEffect, ...]) -> None:
        if not workspace.run_timeline(SetEffects(clip_id, effects)):
            refresh()  # recusada: os controles voltam ao que o projeto tem

    def everywhere(clip_id: str, effects: tuple[ClipEffect, ...]) -> None:
        document = workspace.document
        if document is None:
            return
        track, _ = document.project.timeline.find(clip_id)
        if track.kind is TrackKind.VIDEO and workspace.run_timeline(
            SetEffects(clip_id, effects, whole_track=True)
        ):
            what = "Efeitos aplicados em" if effects else "Efeitos tirados de"
            show_status(f"{what} {len(track.clips)} clipe(s) da trilha.")

    def choose_lut(clip_id: str) -> None:
        paths: list[Path] = prompts.choose_media_files(None, "Tabela de cores (.cube)", "lut")
        if paths:
            try:
                check_lut_file(paths[0])
            except DomainValidationError as error:
                prompts.show_error("Tabela de cores", str(error))
            else:
                section.use_lut(clip_id, paths[0])
                return
        refresh()

    section.changed.connect(change)
    section.everywhere_requested.connect(everywhere)
    section.lut_requested.connect(choose_lut)
