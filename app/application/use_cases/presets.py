"""Presets: guardar, importar, exportar e aplicar na timeline.

Aplicar monta um estado novo do projeto (clipes e estilo das legendas), para haver um só passo
de desfazer. O que não cabe é contado, não escondido."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from fractions import Fraction
from functools import lru_cache
from pathlib import Path

from app.application.ports.preset_store import PresetStore
from app.application.use_cases.auto_motion import MotionPlan, plan_auto_motion, punch_clip
from app.application.use_cases.luts import check_lut_file
from app.domain.captions import CaptionStyle
from app.domain.errors import DomainValidationError
from app.domain.library import LibraryError
from app.domain.presets import (
    BUILTIN_PRESETS,
    ColorLook,
    Preset,
    PresetError,
    PresetPart,
    TransitionLook,
    free_name,
    new_preset_id,
)
from app.domain.project import AceClipProject
from app.domain.project.project import ProjectState
from app.domain.timeline import (
    AnimatedValue,
    Clip,
    Timeline,
    TimelineError,
    TrackKind,
    validate_against_media,
)
from app.domain.timeline import set_transition as put_transition
from app.domain.timeline.bulk import cut_frames, with_clips
from app.domain.timeline.ripple import track_name
from app.domain.timeline.track_transitions import set_track_transitions

PRESET_EXTENSION = ".acepreset"
CLIP_PARTS = frozenset(PresetPart) - {PresetPart.CAPTIONS}
Fonts = Callable[[], list[tuple[str, Path]]]  # (família, arquivo) da Biblioteca


@dataclass(frozen=True)
class PresetTarget:
    """Um clipe de vídeo ou uma trilha inteira; nenhum dos dois serve só às legendas."""

    clip_id: str | None = None
    track_id: str | None = None


@dataclass(frozen=True)
class AppliedPreset:
    timeline: Timeline
    caption_style: CaptionStyle
    clips: int = 0  # com cor ou efeitos do preset
    moving: int = 0  # com zoom ou tremida nova
    already_moving: int = 0  # com movimento próprio, deixados como estavam
    transitions: int = 0
    transitions_skipped: int = 0  # cortes em que ela não coube
    transitions_dropped: int = 0  # desses, os que perderam a transição antiga
    crowded: int = 0  # cortes sem movimento, perto demais de outro
    limited: int = 0  # em que o zoom parou no máximo
    too_short: bool = False  # um clipe só, curto demais para o movimento
    no_cut_after: bool = False  # um clipe só, sem outro encostado depois para a transição
    no_cuts: bool = False  # a trilha não tem cortes
    captions: bool = False

    def applied_to(self, state: ProjectState) -> ProjectState:
        return replace(state, timeline=self.timeline, caption_style=self.caption_style)


@dataclass(frozen=True)
class ClipLook:
    """O que dá para guardar de um clipe. Uma força ou cor com keyframes vira o valor lido."""

    effects: tuple
    color: ColorLook
    transition: TransitionLook | None
    had_keyframes: bool = False


def video_of(project: AceClipProject, clip_id: str | None) -> Clip | None:
    """O clipe de vídeo do grupo (selecionar o áudio vale para o vídeo vinculado)."""
    if clip_id is None or not any(c.clip_id == clip_id for c in project.timeline.clips()):
        return None
    group = project.timeline.group(clip_id)
    return next((c for c in group if c.kind is TrackKind.VIDEO), None)


def clip_look(project: AceClipProject, clip: Clip, frame: int) -> ClipLook:
    """Lido no cursor, ou no começo do clipe se o cursor estiver fora dele."""
    inside = frame if clip.start <= frame < clip.end else clip.start
    time = clip.source_at(inside, project.frame_rate)
    color = (clip.brightness, clip.contrast, clip.saturation)
    transition = clip.transition_out
    return ClipLook(
        tuple(replace(e, amount=_fixed(e.amount, time)) for e in clip.effects),
        ColorLook(*(_fixed(value, time).base for value in color)),
        None if transition is None else TransitionLook.of(transition, project.frame_rate),
        any(v.animated for v in (*color, *(e.amount for e in clip.effects))),
    )


def _fixed(value: AnimatedValue, time: Fraction) -> AnimatedValue:
    return AnimatedValue(round(value.value_at(time)))


def missing_files(preset: Preset, parts: Iterable[PresetPart]) -> list[tuple[PresetPart, Path]]:
    wanted = set(parts)
    return [
        (part, path)
        for part, path in preset.files()
        if part in wanted and not (path.is_absolute() and path.is_file())
    ]


def plan_preset(
    project: AceClipProject,
    preset: Preset,
    parts: Iterable[PresetPart],
    target: PresetTarget,
    replace_motion: bool = False,
) -> AppliedPreset:
    """Levanta ``DomainValidationError`` (nada escolhido, arquivo faltando, trilha travada)."""
    chosen = set(parts) & set(preset.parts)
    if not chosen:
        raise DomainValidationError("Marque pelo menos uma parte do preset.")
    for _part, path in missing_files(preset, chosen):
        raise DomainValidationError(f"O arquivo {path.name} deste preset não foi encontrado.")
    if preset.lut is not None and PresetPart.EFFECTS in chosen:
        _check_lut(preset.lut)
    result = AppliedPreset(project.timeline, project.caption_style)
    if PresetPart.CAPTIONS in chosen:
        result = replace(result, caption_style=preset.caption_style, captions=True)
    if chosen & CLIP_PARTS:
        clips = _targets(project, target)
        if PresetPart.MOTION in chosen:  # primeiro: a conta parte do projeto como está
            result = _with_motion(project, preset, clips, target, replace_motion, result)
        result = _with_look(preset, clips, chosen, result)
        if PresetPart.TRANSITION in chosen:
            result = _with_transition(project, preset, clips, target, result)
    return result


def _check_lut(path: Path) -> None:
    """A janela refaz a conta a cada clique, e ler uma tabela grande leva quase um segundo: o
    mesmo arquivo só é lido de novo se mudar."""
    try:
        stat = path.stat()
    except OSError:
        check_lut_file(path)  # diz o motivo
        return
    _checked_lut(path, stat.st_size, stat.st_mtime_ns)


@lru_cache(maxsize=8)
def _checked_lut(path: Path, _size: int, _modified: int) -> None:
    check_lut_file(path)  # um erro não fica guardado


def _targets(project: AceClipProject, target: PresetTarget) -> tuple[Clip, ...]:
    if target.track_id is not None:
        tracks = (t for t in project.timeline.tracks if t.track_id == target.track_id)
        track = next(tracks, None)
        if track is None or track.kind is not TrackKind.VIDEO or not track.clips:
            raise DomainValidationError("Escolha uma trilha de vídeo com clipes.")
        clips = track.clips
    else:
        clip = video_of(project, target.clip_id)
        if clip is None:
            raise DomainValidationError("Selecione um clipe de vídeo na timeline.")
        clips = (clip,)
        track = project.timeline.find(clip.clip_id)[0]
    if track.locked:
        name = track_name(project.timeline, track.track_id)
        raise TimelineError(f"A trilha {name} está travada. Destrave-a para continuar.")
    return clips


def _with_motion(
    project, preset: Preset, clips, target: PresetTarget, replace_motion: bool, result
) -> AppliedPreset:
    if target.track_id is not None:
        plan = MotionPlan(
            target.track_id, interval_ms=0, motion=preset.motion, replace_animated=replace_motion
        )
        moved = plan_auto_motion(project, {}, plan)
    else:
        moved = punch_clip(project, clips[0], preset.motion, replace_motion)
    return replace(
        result, timeline=moved.timeline, moving=moved.clips, already_moving=moved.skipped,
        crowded=moved.crowded,
        limited=moved.limited, no_cuts=target.track_id is not None and not cut_frames(clips),
        too_short=target.track_id is None and not (moved.clips or moved.skipped),
    )  # fmt: skip


def _with_look(preset: Preset, clips, chosen: set[PresetPart], result) -> AppliedPreset:
    values = {}
    if PresetPart.EFFECTS in chosen:
        values["effects"] = preset.effects
    if PresetPart.COLOR in chosen:
        for name in ("brightness", "contrast", "saturation"):
            values[name] = AnimatedValue(getattr(preset.color, name))
    if not values:
        return result
    ids = {clip.clip_id for clip in clips}
    changes = {c.clip_id: replace(c, **values) for c in result.timeline.clips() if c.clip_id in ids}
    return replace(result, timeline=with_clips(result.timeline, changes), clips=len(changes))


def _with_transition(project, preset: Preset, clips, target: PresetTarget, result) -> AppliedPreset:
    rate, media = project.frame_rate, project.media_by_id
    transition = preset.transition.at(rate)
    timeline, first = result.timeline, clips[0]
    if target.track_id is not None:
        if not cut_frames(clips):
            return replace(result, no_cuts=True)
        found = set_track_transitions(timeline, first.clip_id, transition, media, rate)
        return replace(
            result, timeline=found.timeline, transitions=found.changed,
            transitions_skipped=found.skipped, transitions_dropped=found.dropped,
        )  # fmt: skip
    track = timeline.find(first.clip_id)[0]
    if not any(clip.start == first.end for clip in track.clips):
        return replace(result, no_cut_after=True)
    try:
        changed = put_transition(timeline, first.clip_id, transition)
        validate_against_media(changed, media, rate)
    except TimelineError:  # trilha travada e falta de corte já foram vistas: só não cabe
        return replace(result, transitions_skipped=1)
    return replace(result, timeline=changed, transitions=1)


def with_preset_extension(path: Path) -> Path:
    if path.suffix.lower() == PRESET_EXTENSION:
        return path
    return path.with_name(path.name + PRESET_EXTENSION)


class PresetUseCases:
    def __init__(
        self,
        store: PresetStore | None,
        fonts: Fonts = list,
        font_family: Callable[[Path], str] | None = None,  # levanta LibraryError
    ) -> None:
        self._store = store
        self._font_family = font_family
        self.fonts = fonts

    @property
    def can_save(self) -> bool:
        return self._store is not None

    def all(self) -> list[Preset]:
        """Os do AceClip primeiro; depois os do usuário, por nome."""
        mine = self._store.load() if self._store is not None else []
        return [*BUILTIN_PRESETS, *sorted(mine, key=lambda preset: preset.name.casefold())]

    def save(self, preset: Preset) -> Preset:
        """Grava um preset novo ou editado. Um do AceClip vira uma cópia do usuário."""
        store = self._writable()
        if preset.builtin:
            preset = replace(preset, builtin=False, preset_id=new_preset_id())
        others = {p.name for p in self.all() if p.preset_id != preset.preset_id}
        preset = replace(preset, name=free_name(preset.name, others))
        store.save(preset)
        return preset

    def duplicate(self, preset: Preset) -> Preset:
        return self.save(replace(preset, builtin=False, preset_id=new_preset_id()))

    def delete(self, preset: Preset) -> None:
        if preset.builtin:
            raise PresetError("Os presets do AceClip não podem ser apagados.")
        self._writable().delete(preset.preset_id)

    def export(self, preset: Preset, target: Path) -> list[str]:
        """Devolve os nomes dos arquivos que não vão junto (tabela de cores, fonte)."""
        self._writable().export(preset, target)
        return [path.name for _part, path in preset.files()]

    def bring(self, path: Path) -> Preset:
        """Importa. Um arquivo de que ele depende é procurado ao lado do ``.acepreset`` e, se
        for fonte, também na Biblioteca; se não aparecer, o preset entra com ele faltando."""
        preset = self._writable().read(path)
        for part, needed in preset.files():
            beside = path.with_name(needed.name)
            if beside.is_file() and self._is_right(preset, part, beside):
                preset = preset.located(part, beside)
        return self.save(self.resolved(preset))

    def _is_right(self, preset: Preset, part: PresetPart, path: Path) -> bool:
        """Uma fonte trocada ou estragada sairia com outra letra sem aviso: melhor faltar."""
        if part is not PresetPart.CAPTIONS:
            return True  # a tabela de cores é conferida ao aplicar
        try:
            family = self._font_family(path) if self._font_family else None
        except LibraryError:
            return False
        return family == preset.caption_style.font

    def resolved(self, preset: Preset) -> Preset:
        """Uma fonte que saiu do lugar (ou não veio junto) é procurada pelo nome na Biblioteca."""
        for part, _path in missing_files(preset, [PresetPart.CAPTIONS]):
            family = preset.caption_style.font
            found = next((file for name, file in self.fonts() if name == family), None)
            if found is not None:
                preset = preset.located(part, found)
        return preset

    def locate_lut(self, preset: Preset, path: Path) -> Preset:
        """O usuário mostrou onde está a tabela de cores que faltava."""
        check_lut_file(path)
        return self.save(preset.located(PresetPart.EFFECTS, path))

    def _writable(self) -> PresetStore:
        if self._store is None:
            raise PresetError("Não há pasta para guardar presets nesta sessão.")
        return self._store
