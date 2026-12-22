"""Liga a janela Presets ao projeto e aos arquivos ``.acepreset``."""

import logging
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QWidget

from app.application.ports import UserPrompts
from app.application.use_cases import Workspace
from app.application.use_cases.auto_motion import video_track_options
from app.application.use_cases.presets import (
    AppliedPreset,
    PresetTarget,
    PresetUseCases,
    clip_look,
    missing_files,
    plan_preset,
    video_of,
    with_preset_extension,
)
from app.domain.errors import DomainValidationError
from app.domain.presets import Preset, PresetError, PresetPart
from app.domain.project import AceClipProject
from app.ui.presets.describe import result_text
from app.ui.presets.dialog import PresetsDialog
from app.ui.presets.edit_dialog import TimelineLook, ask_preset_with_dialog
from app.ui.timeline.widget import TimelineWidget

TITLE = "Presets"
LABEL = "aplicar preset"  # sem o nome, que pode vir de fora: o desfazer tem dica em HTML
UNDO = "Desfazer (Ctrl+Z) volta tudo de uma vez."
MISSING_LUT = "A tabela de cores {name} não foi encontrada. Localize-a ou desmarque Efeitos."
MISSING_FONT = (
    "A fonte {name} não foi encontrada. Adicione-a na Biblioteca (Fontes) ou desmarque as legendas."
)
AskPreset = Callable[[Preset | None, TimelineLook, QWidget], Preset | None]

_logger = logging.getLogger(__name__)


class PresetsController(QObject):
    applied = Signal(str)  # texto para a barra de status

    def __init__(
        self,
        presets: PresetUseCases,
        workspace: Workspace,
        view: TimelineWidget,
        prompts: UserPrompts,
        window: QWidget,
        ask_preset: AskPreset = ask_preset_with_dialog,
    ) -> None:
        super().__init__(window)
        self._presets = presets
        self._workspace = workspace
        self._view = view
        self._prompts = prompts
        self._window = window
        self.ask_preset = ask_preset
        self._last: str | None = None  # o último usado nesta sessão, para repetir
        self._last_dir: Path | None = None
        self._result: AppliedPreset | None = None
        self.dialog: PresetsDialog | None = None

    def open(self) -> bool:
        project = self._project()
        if project is None or self.dialog is not None:
            return False
        dialog = PresetsDialog(self._targets(project), self._presets.can_save, self._window)
        self.dialog = dialog
        dialog.changed.connect(self.refresh)
        for signal, action in (
            (dialog.save_requested, self._save_new), (dialog.edit_requested, self._edit),
            (dialog.duplicate_requested, self._duplicate),
            (dialog.delete_requested, self._delete), (dialog.import_requested, self._import),
            (dialog.export_requested, self._export), (dialog.locate_requested, self._locate),
        ):  # fmt: skip
            signal.connect(lambda do=action: self._guarded(do))
        dialog.finished.connect(self._closed)
        dialog.show_presets(self._presets.all(), self._last)
        dialog.open()
        return True

    def refresh(self) -> None:
        """Refaz a conta: o que o preset mudaria com as escolhas de agora."""
        project, dialog = self._project(), self.dialog
        self._result = None
        if project is None or dialog is None:
            return
        preset = dialog.current()
        if preset is None:
            dialog.show_result("", False)
            return
        preset, parts = self._presets.resolved(preset), dialog.parts()
        for part, path in missing_files(preset, parts):
            lut = part is PresetPart.EFFECTS
            name = path.name if lut else preset.caption_style.font
            message = MISSING_LUT if lut else MISSING_FONT
            dialog.show_result(message.format(name=name), False, lut_missing=lut)
            return
        try:
            result = plan_preset(
                project, preset, parts, dialog.chosen_target(), dialog.replace_motion.isChecked()
            )
        except DomainValidationError as error:
            dialog.show_result(str(error), False)
            return
        state = project.state()
        changes = result.applied_to(state) != state
        self._result = result if changes else None
        text = result_text(result)
        dialog.show_result(text if changes else f"{text} Já está assim no projeto.", changes)

    # --- arquivos ---
    def _save_new(self) -> None:
        made = self.ask_preset(None, self._look(), self.dialog)
        if made is not None:
            self._show(self._presets.save(made))

    def _edit(self) -> None:
        made = self.ask_preset(self.dialog.current(), self._look(), self.dialog)
        if made is not None:
            self._show(self._presets.save(made))

    def _duplicate(self) -> None:
        self._show(self._presets.duplicate(self.dialog.current()))

    def _delete(self) -> None:
        preset = self.dialog.current()
        question = f"Apagar o preset “{preset.name}”? Isto não pode ser desfeito."
        if self._prompts.confirm(TITLE, question):
            self._presets.delete(preset)
            self._show(None)

    def _import(self) -> None:
        paths = self._prompts.choose_media_files(self._last_dir, "Importar preset", "preset")
        brought, failed = None, []
        for path in paths:
            self._last_dir = path.parent
            try:
                brought = self._presets.bring(path)
            except PresetError as error:
                failed.append(f"{path.name}: {error}")
        if brought is not None:
            self._show(brought)
        if failed:
            self._prompts.show_error(TITLE, "\n".join(failed))

    def _export(self) -> None:
        preset = self.dialog.current()
        folder = self._last_dir or Path.home()
        target = self._prompts.choose_preset_path(folder / f"{file_name(preset.name)}.acepreset")
        if target is None:
            return
        chosen, target = target, with_preset_extension(target)
        if target != chosen and target.exists():  # o sistema perguntou por outro nome
            question = f"{target.name} já existe. Substituir?"
            if not self._prompts.confirm(TITLE, question):
                return
        self._last_dir = target.parent
        apart = self._presets.export(preset, target)
        text = f"Preset gravado em {target.name}."
        if apart:
            text += (
                f" {' e '.join(apart)} não vai junto: para usar em outro computador, leve o "
                "arquivo na mesma pasta, se a licença dele permitir."
            )
        self.dialog.show_result(text, self._result is not None)

    def _locate(self) -> None:
        paths = self._prompts.choose_media_files(self._last_dir, "Tabela de cores (.cube)", "lut")
        if paths:
            self._show(self._presets.locate_lut(self.dialog.current(), paths[0]))

    # --- interno ---
    def _guarded(self, action: Callable[[], None]) -> None:
        if self.dialog is None:
            return
        try:
            action()
        except (PresetError, DomainValidationError) as error:
            _logger.warning("Preset: %s", error)
            self._prompts.show_error(TITLE, str(error))

    def _show(self, preset: Preset | None) -> None:
        self.dialog.show_presets(self._presets.all(), preset.preset_id if preset else None)

    def _project(self) -> AceClipProject | None:
        document = self._workspace.document
        return None if document is None else document.project

    def _look(self) -> TimelineLook:
        project = self._project()
        clip = video_of(project, self._view.selected_id)
        look = None if clip is None else clip_look(project, clip, self._view.playhead)
        return TimelineLook(look, project.caption_style)

    def _targets(self, project: AceClipProject) -> list[tuple[str, PresetTarget]]:
        clip = video_of(project, self._view.selected_id)
        found = []
        if clip is not None:
            name = project.media_by_id[clip.media_id].display_name
            found.append((f"No clipe selecionado ({name})", PresetTarget(clip_id=clip.clip_id)))
        for track_id, name in video_track_options(project.timeline):
            found.append((f"Em todos os clipes de {name}", PresetTarget(track_id=track_id)))
        return found

    def _closed(self, accepted: int) -> None:
        dialog, result = self.dialog, self._result
        self.dialog = self._result = None
        if dialog is None:
            return
        preset = dialog.current()
        dialog.deleteLater()
        if not accepted or result is None or preset is None:
            return
        self._last = preset.preset_id
        if self._workspace.apply_edit(LABEL, result.applied_to):
            self.applied.emit(f"{preset.name}: {result_text(result)} {UNDO}")


def file_name(name: str) -> str:
    """O nome do preset sem o que o Windows recusa num arquivo."""
    clean = "".join("-" if c in '<>:"/\\|?*' else c for c in name).strip(" .")
    return clean or "preset"
