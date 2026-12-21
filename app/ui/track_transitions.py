"""Liga "Em todos os cortes" e "Tirar de todos" (seção Transição) ao comando de trilha:
um passo de desfazer, e a linha de status diz quantos cortes mudaram e quantos ficaram de
fora."""

from collections.abc import Callable

from app.application.commands.timeline import SetTrackTransitions
from app.application.ports import UserPrompts
from app.application.use_cases import Workspace
from app.domain.errors import DomainValidationError
from app.domain.timeline import Transition
from app.domain.timeline.track_transitions import TrackTransitions
from app.ui.screens.transition_section import TransitionSection

SKIPPED = " {n} sem espaço nos clipes ou sem sobra do arquivo além do corte"
KEPT = " (ficaram como estavam)."
DROPPED = "; {n} desses perderam a transição que tinham, que deixou de caber."


def track_message(result: TrackTransitions, transition: Transition | None) -> str:
    if transition is None:
        return f"Transições tiradas de {result.changed} corte(s) da trilha."
    text = f"Transição aplicada em {result.changed} de {result.cuts} corte(s) da trilha."
    if not result.skipped:
        return text
    tail = DROPPED.format(n=result.dropped) if result.dropped else KEPT
    return text + SKIPPED.format(n=result.skipped) + tail


def connect_track_transitions(
    section: TransitionSection,
    workspace: Workspace,
    prompts: UserPrompts,
    show_status: Callable[[str], None],
) -> None:
    def run(clip_id: str, transition: Transition | None) -> None:
        document = workspace.document
        if document is None:
            return
        command = SetTrackTransitions(clip_id, transition)
        try:
            result = command.result(document.project)
        except DomainValidationError as error:
            prompts.show_error("Timeline", str(error))
            return
        if workspace.run_timeline(command):
            show_status(track_message(result, transition))

    section.apply_all_requested.connect(run)
    section.clear_all_requested.connect(lambda clip_id: run(clip_id, None))
