"""Projeto aberto na janela e os fluxos novo/abrir/salvar/fechar (sem Qt).

Regra única de proteção: antes de substituir ou fechar um projeto com alterações não
salvas (inclusive um projeto novo nunca salvo), o usuário escolhe Salvar, Descartar ou
Cancelar. Falhas são mostradas via ``UserPrompts.show_error`` e os métodos devolvem
``False``; nada aqui levanta erro para a interface.
"""

from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

from app.application.commands.timeline import TimelineCommand, execute
from app.application.ports import CloseDecision, LoadedProjectFile, UserPrompts
from app.application.use_cases.history import History
from app.application.use_cases.project_document import ProjectDocument
from app.application.use_cases.projects import (
    PendingSave,
    ProjectOperationError,
    ProjectUseCases,
)
from app.domain.captions import Caption, CaptionStyle, edit_text, retime
from app.domain.errors import DomainValidationError
from app.domain.media import MediaSource
from app.domain.overlays import Overlay
from app.domain.preferences import path_key
from app.domain.project import (
    AceClipProject,
    FrameRate,
    Marker,
    ProjectState,
    Resolution,
    new_marker_id,
)
from app.domain.project.marker import DEFAULT_COLOR
from app.domain.timeline import fill_canvas

WorkspaceListener = Callable[[ProjectDocument | None], None]


class Workspace:
    def __init__(self, projects: ProjectUseCases, prompts: UserPrompts) -> None:
        self._projects = projects
        self._prompts = prompts
        self._document: ProjectDocument | None = None
        self._listeners: list[WorkspaceListener] = []
        self._last_dir: Path | None = None
        self.history = History()
        # Antes de liberar o projeto: a interface espera um salvamento em background terminar
        # (senão a pergunta seria sobre um projeto que já está sendo salvo).
        self.before_release: Callable[[], None] = lambda: None

    @property
    def document(self) -> ProjectDocument | None:
        return self._document

    @property
    def needs_save_prompt(self) -> bool:
        return self._document is not None and self._document.has_unsaved_changes

    def subscribe(self, listener: WorkspaceListener) -> None:
        """``listener(documento | None)`` é chamado a cada mudança de estado."""
        self._listeners.append(listener)

    # --- fluxos ---
    def new_project(self, name: str, frame_rate: FrameRate, resolution: Resolution) -> bool:
        if not self.release_current():
            return False
        try:
            document = self._projects.create(name, frame_rate, resolution)
        except ProjectOperationError as error:
            self._prompts.show_error("Novo projeto", error.message)
            return False
        self._set_document(document)
        return True

    def open_project(self, path: Path | None = None) -> bool:
        """Sem ``path``, pergunta ao usuário. O projeto atual só é trocado se abrir der certo."""
        if not self.release_current():
            return False
        if path is None:
            path = self._prompts.choose_project_to_open(self._last_dir)
            if path is None:
                return False
        try:
            document = self._projects.open(path)
        except ProjectOperationError as error:
            self._prompts.show_error("Abrir projeto", error.message)
            return False
        self._set_document(document)
        return True

    # --- em duas metades, para a interface fazer o disco em background (Etapa 7.5) ---
    def choose_open(self, path: Path | None = None) -> Path | None:
        """Thread da interface: libera o projeto atual e escolhe o arquivo."""
        if not self.release_current():
            return None
        if path is None:
            path = self._prompts.choose_project_to_open(self._last_dir)
        return path

    def load(self, path: Path) -> tuple[Path, LoadedProjectFile]:
        """Background. Levanta ``ProjectOperationError``."""
        return self._projects.load(path)

    def finish_open(self, path: Path, loaded: LoadedProjectFile) -> None:
        self._set_document(self._projects.adopt(path, loaded))

    def choose_save(self, as_new: bool = False) -> PendingSave | None:
        """Thread da interface: escolhe o destino (Salvar como, ou projeto nunca salvo) e
        gera os bytes. None se o usuário cancelou ou não há projeto."""
        document = self._document
        if document is None:
            return None
        target = document.path
        if as_new or target is None:
            folder = document.path.parent if document.path else (self._last_dir or Path.home())
            target = self._prompts.choose_save_path(
                folder / f"{safe_file_name(document.display_name)}.aceclip"
            )
            if target is None:
                return None
        try:
            return self._projects.prepare_save(document, target)
        except ProjectOperationError as error:
            self._prompts.show_error("Salvar projeto", error.message)
            return None

    def write_save(self, pending: PendingSave) -> Path | None:
        """Background. Levanta ``ProjectOperationError``."""
        return self._projects.write_save(pending)

    def finish_save(self, document: ProjectDocument, pending: PendingSave, backup: Path | None):
        """Thread da interface. ``document`` é o que estava aberto ao começar."""
        self._projects.finish_save(document, pending, backup)
        if document is self._document:
            self._notify()

    def save(self) -> bool:
        document = self._document
        if document is None:
            return False
        if document.path is None:
            return self.save_as()
        return self._write(lambda: self._projects.save(document))

    def save_as(self) -> bool:
        document = self._document
        if document is None:
            return False
        folder = document.path.parent if document.path else (self._last_dir or Path.home())
        suggested = folder / f"{safe_file_name(document.display_name)}.aceclip"
        target = self._prompts.choose_save_path(suggested)
        if target is None:
            return False
        return self._write(lambda: self._projects.save_as(document, target))

    def restore(
        self, project: AceClipProject, original: Path | None, pending_backup_version: int | None
    ) -> bool:
        """Projeto recuperado de uma queda: aberto como não salvo; o arquivo do usuário só
        muda quando ele salvar (com o backup de formato antigo, se pendente)."""
        if not self.release_current():
            return False
        self._set_document(
            ProjectDocument(project, original, None, pending_backup_version=pending_backup_version)
        )
        return True

    def close_project(self) -> bool:
        if not self.release_current():
            return False
        if self._document is not None:
            self._set_document(None)
        return True

    # --- mídia ---
    def add_media(
        self, document: ProjectDocument, sources: Sequence[MediaSource]
    ) -> tuple[int, int]:
        """Adiciona as mídias lidas ao documento, ignorando arquivos que já estão nele.

        Devolve (adicionadas, repetidas). Se ``document`` não for mais o aberto (a leitura
        terminou depois que o usuário trocou de projeto), não faz nada.
        """
        if document is not self._document:
            return 0, 0
        before = document.project.state()
        known = {path_key(source.path) for source in document.project.media}
        added = skipped = 0
        for source in sources:
            if path_key(source.path) in known:
                skipped += 1
                continue
            document.project.add_media(source)
            known.add(path_key(source.path))
            added += 1
        if added:
            self.history.record("importar mídia", before)  # o lote inteiro é uma ação
            self._notify()
        return added, skipped

    def remove_media(self, media_id: str) -> bool:
        return self.remove_many_media([media_id])

    def remove_many_media(self, media_ids: list[str]) -> bool:
        """Tira as que não estão em uso, num só desfazer; um aviso só para as que ficaram."""
        document = self._document
        if document is None:
            return False
        before = document.project.state()
        refused: list[str] = []
        for media_id in media_ids:
            try:
                document.project.remove_media(media_id)
            except DomainValidationError as error:
                refused.append(str(error))
        if len(refused) < len(media_ids):
            self.history.record("remover mídia", before)
            self._notify()
        if refused:
            message = refused[0]
            if len(media_ids) > 1:
                message = f"{len(refused)} de {len(media_ids)} mídias ficaram. {message}"
            self._prompts.show_error("Remover mídia", message)
        return not refused

    # --- timeline ---
    def run_timeline(self, command: TimelineCommand) -> bool:
        """Aplica um comando no projeto aberto; regra violada vira mensagem ao usuário."""
        document = self._document
        if document is None:
            return False
        before = document.project.state()
        try:
            execute(document.project, command)
        except DomainValidationError as error:
            self._prompts.show_error("Timeline", str(error))
            return False
        if document.project.state() != before:
            self.history.record(command.label, before)
        self._notify()
        return True

    def apply_edit(self, label: str, change: Callable[[ProjectState], ProjectState]) -> bool:
        """Edição que mexe em mais de uma coisa (ex.: clipes, marcadores e sobreposições de
        um corte que fecha o espaço), num só passo de desfazer."""
        return self._edit(
            label, lambda project: project.restore(change(project.state())), "Timeline"
        )

    # --- formato ---
    def change_format(self, resolution: Resolution, fill: bool) -> bool:
        """Troca a resolução do projeto (ex.: para vertical) num só passo de desfazer.

        Com ``fill``, os clipes sem enquadramento próprio passam a cobrir a nova tela."""
        document = self._document
        if document is None:
            return False
        project = document.project
        before = project.state()
        old = (project.resolution.width, project.resolution.height)
        try:
            project.change_resolution(resolution)
            if fill:
                new = (resolution.width, resolution.height)
                project.set_timeline(fill_canvas(project.timeline, project.media_by_id, old, new))
        except DomainValidationError as error:
            project.restore(before)
            self._prompts.show_error("Formato do projeto", str(error))
            return False
        if project.state() != before:
            self.history.record("mudar formato", before)
        self._notify()
        return True

    # --- marcadores ---
    def add_marker(self, frame: int, label: str = "", color: str = DEFAULT_COLOR) -> bool:
        return self._edit_markers(
            "adicionar marcador",
            lambda project: project.add_marker(Marker(new_marker_id(), frame, label, color)),
        )

    def remove_marker(self, marker_id: str) -> bool:
        return self._edit_markers(
            "remover marcador", lambda project: project.remove_marker(marker_id)
        )

    def update_marker(
        self, marker_id: str, *, label: str | None = None, color: str | None = None
    ) -> bool:
        def change(project: AceClipProject) -> None:
            current = next((m for m in project.markers if m.marker_id == marker_id), None)
            if current is None:
                raise DomainValidationError("Marcador não encontrado")
            updated = Marker(
                marker_id,
                current.frame,
                current.label if label is None else label,
                current.color if color is None else color,
            )
            if updated != current:
                project.remove_marker(marker_id)
                project.add_marker(updated)

        return self._edit_markers("editar marcador", change)

    # --- legendas ---
    def replace_captions(self, media_ids: set[str], captions: tuple[Caption, ...]) -> bool:
        """Legendas geradas da fala: trocam as dessas mídias num só passo de desfazer."""
        return self._edit(
            "gerar legendas",
            lambda project: project.replace_captions(media_ids, captions),
            "Legendas",
        )

    def edit_caption_text(self, caption_id: str, text: str) -> bool:
        return self._edit(
            "editar legenda",
            lambda project: project.update_caption(edit_text(_caption(project, caption_id), text)),
            "Legendas",
        )

    def set_caption_emphasis(self, caption_id: str, emphasis: tuple[int, ...]) -> bool:
        """Palavras em destaque de uma legenda, pela posição no texto."""
        return self._edit(
            "destacar palavras",
            lambda project: project.update_caption(
                replace(_caption(project, caption_id), emphasis=emphasis)
            ),
            "Legendas",
        )

    def retime_caption(self, caption_id: str, start_ms: int, end_ms: int) -> bool:
        return self._edit(
            "ajustar tempo da legenda",
            lambda project: project.update_caption(
                retime(_caption(project, caption_id), start_ms, end_ms)
            ),
            "Legendas",
        )

    def remove_caption(self, caption_id: str) -> bool:
        return self._edit(
            "remover legenda", lambda project: project.remove_caption(caption_id), "Legendas"
        )

    def remove_captions(self, caption_ids: set[str]) -> bool:
        return self._edit(
            "remover legendas", lambda project: project.remove_captions(caption_ids), "Legendas"
        )

    def set_caption_style(self, style: CaptionStyle) -> bool:
        """Estilo das legendas do projeto, num passo de desfazer."""
        return self._edit(
            "estilo das legendas", lambda project: project.set_caption_style(style), "Legendas"
        )

    def set_overlays(self, label: str, overlays: tuple[Overlay, ...]) -> bool:
        """Sobreposições do projeto (a lista inteira, na ordem de empilhamento), num passo
        de desfazer chamado ``label``."""
        return self._edit(label, lambda project: project.set_overlays(overlays), "Sobreposições")

    def _edit_markers(self, label: str, change: Callable[[AceClipProject], None]) -> bool:
        return self._edit(label, change, "Marcador")

    def _edit(self, label: str, change: Callable[[AceClipProject], None], title: str) -> bool:
        document = self._document
        if document is None:
            return False
        before = document.project.state()
        try:
            change(document.project)
        except DomainValidationError as error:  # o projeto valida antes de mudar
            self._prompts.show_error(title, str(error))
            return False
        if document.project.state() != before:
            self.history.record(label, before)
            self._notify()
        return True

    # --- desfazer / refazer ---
    def undo(self) -> bool:
        return self._travel(self.history.undo)

    def redo(self) -> bool:
        return self._travel(self.history.redo)

    def _travel(self, step: Callable[[ProjectState], ProjectState | None]) -> bool:
        document = self._document
        if document is None:
            return False
        state = step(document.project.state())
        if state is None:
            return False
        document.project.restore(state)
        self._notify()
        return True

    def release_current(self) -> bool:
        """Pode descartar o projeto atual? Pergunta se houver alterações não salvas."""
        self.before_release()
        if not self.needs_save_prompt:
            return True
        assert self._document is not None
        decision = self._prompts.ask_unsaved_changes(self._document.display_name)
        if decision is CloseDecision.SAVE:
            return self.save()
        return decision is CloseDecision.DISCARD

    # --- interno ---
    def _write(self, operation: Callable[[], object]) -> bool:
        try:
            operation()
        except ProjectOperationError as error:
            self._prompts.show_error("Salvar projeto", error.message)
            return False
        self._notify()
        return True

    def _set_document(self, document: ProjectDocument | None) -> None:
        self._document = document
        self.history.clear()  # o histórico é do documento aberto; salvar não o apaga
        self._notify()

    def _notify(self) -> None:
        if self._document is not None and self._document.path is not None:
            self._last_dir = self._document.path.parent
        for listener in list(self._listeners):
            listener(self._document)


_FORBIDDEN_IN_FILE_NAMES = '<>:"/\\|?*'
# Nomes de dispositivo do Windows: reservados mesmo com extensão (ex.: CON.aceclip no Windows 10).
_RESERVED_DEVICE_NAMES = frozenset(
    ["CON", "PRN", "AUX", "NUL"] + [f"{p}{n}" for p in ("COM", "LPT") for n in range(1, 10)]
)


def _caption(project: AceClipProject, caption_id: str) -> Caption:
    for caption in project.captions:
        if caption.caption_id == caption_id:
            return caption
    raise DomainValidationError("Legenda não encontrada")


def safe_file_name(name: str) -> str:
    cleaned = "".join("_" if c in _FORBIDDEN_IN_FILE_NAMES or ord(c) < 32 else c for c in name)
    cleaned = cleaned.strip().rstrip(".")
    if cleaned.split(".")[0].rstrip().upper() in _RESERVED_DEVICE_NAMES:
        cleaned = f"_{cleaned}"
    return cleaned or "Projeto"
