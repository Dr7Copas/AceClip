"""Atalhos do teclado: ações, teclas padrão e as trocas feitas pelo usuário.

Uma tecla é um texto como ``Ctrl+Shift+S``. Guardam-se só as trocas; o resto segue o padrão,
mesmo que ele mude numa versão nova. Ao trocar, um conflito é recusado; ao ler, a escolha do
usuário vence um padrão que use a mesma tecla.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from app.domain.errors import DomainValidationError


@dataclass(frozen=True)
class ShortcutAction:
    action_id: str
    label: str
    defaults: tuple[str, ...]  # a primeira é a principal


SHORTCUT_ACTIONS = (
    ShortcutAction("play", "Play/Pause", ("Space",)),
    ShortcutAction("split", "Dividir no cursor", ("Q", "S", "Ctrl+B")),
    ShortcutAction("cut_left", "Apagar à esquerda do cursor", ("Shift+Q",)),
    ShortcutAction("cut_right", "Apagar à direita do cursor", ("W",)),
    ShortcutAction("delete", "Apagar clipe", ("Del", "Backspace")),
    ShortcutAction("delete_close", "Apagar clipe e juntar", ("Shift+Del",)),
    ShortcutAction("marker", "Pôr marcador", ("M",)),
    ShortcutAction("undo", "Desfazer", ("Ctrl+Z",)),
    ShortcutAction("redo", "Refazer", ("Ctrl+Y", "Ctrl+Shift+Z")),
    ShortcutAction("new", "Novo projeto", ("Ctrl+N",)),
    ShortcutAction("open", "Abrir projeto", ("Ctrl+O",)),
    ShortcutAction("save", "Salvar", ("Ctrl+S",)),
    ShortcutAction("save_as", "Salvar como", ("Ctrl+Shift+S",)),
    ShortcutAction("import", "Importar mídia", ("Ctrl+I",)),
    ShortcutAction("export", "Exportar vídeo", ("Ctrl+E",)),
    ShortcutAction("settings", "Configurações", ("Ctrl+,",)),
    ShortcutAction("quit", "Sair", ("Ctrl+Q",)),
)
_BY_ID = {action.action_id: action for action in SHORTCUT_ACTIONS}
_MODIFIERS = ("Ctrl", "Shift", "Alt", "Num")
_FIXED = frozenset(
    {"esc", "return", "enter", "tab", "backtab", "left", "right", "up", "down", "home", "end"}
    | {"pgup", "pgdown"}
)  # andar na timeline e nas janelas
_TEXT = frozenset({"Ctrl+A", "Ctrl+C", "Ctrl+V", "Ctrl+X"})

# (ação, teclas), em ordem; teclas vazias = sem atalho
CustomShortcuts = tuple[tuple[str, tuple[str, ...]], ...]


def normalized_key(key: str) -> str:
    """A mesma tecla sempre com o mesmo texto. Levanta ``DomainValidationError``."""
    if not isinstance(key, str) or not key.strip() or ", " in key:
        raise DomainValidationError("Use uma tecla só, com ou sem Ctrl, Shift e Alt.")
    key = key.strip()
    base = "+" if key == "+" or key.endswith("++") else key.rsplit("+", 1)[-1]
    found = [part for part in key[: len(key) - len(base)].split("+") if part]
    if not base or any(part.capitalize() not in _MODIFIERS for part in found):
        raise DomainValidationError(f"“{key}” não pode ser usada como atalho.")
    modifiers = {part.capitalize() for part in found}
    base = base[0].upper() + base[1:]
    return "+".join([*(m for m in _MODIFIERS if m in modifiers), base])


def _check_allowed(key: str) -> None:
    base = key.rsplit("+", 1)[-1] or "+"
    menu = key.startswith("Alt+") and (len(base) == 1 or base == "F4")
    if base.lower() in _FIXED or key in _TEXT or menu:
        raise DomainValidationError(f"“{key}” é reservada e não pode ser trocada.")


def cleaned_shortcuts(raw: Mapping[str, tuple[str, ...]]) -> CustomShortcuts:
    """Só o que dá para usar: um arquivo de outra versão, ou editado à mão, não derruba as
    outras configurações."""
    kept, taken = [], set()
    for action in SHORTCUT_ACTIONS:
        if action.action_id not in raw:
            continue
        keys = []
        for key in raw[action.action_id]:
            try:
                key = normalized_key(key)
                _check_allowed(key)
            except DomainValidationError:
                continue
            if key not in taken:
                taken.add(key)
                keys.append(key)
        if keys or not raw[action.action_id]:
            kept.append((action.action_id, tuple(keys)))
    return tuple(kept)


def effective_shortcuts(custom: CustomShortcuts) -> dict[str, tuple[str, ...]]:
    """As teclas de cada ação; nenhuma aparece em duas."""
    chosen = dict(custom)
    taken = {key for keys in chosen.values() for key in keys}
    return {
        action.action_id: chosen.get(
            action.action_id, tuple(key for key in action.defaults if key not in taken)
        )
        for action in SHORTCUT_ACTIONS
    }


def with_shortcut(custom: CustomShortcuts, action_id: str, key: str | None) -> CustomShortcuts:
    """Troca a tecla (``None`` = sem atalho). A tecla padrão traz de volta o padrão inteiro.
    Recusa teclas reservadas e já usadas, dizendo por quem."""
    changed = {name: keys for name, keys in custom if name != action_id}
    if key is None:
        changed[action_id] = ()
        return cleaned_shortcuts(changed)
    key = normalized_key(key)
    _check_allowed(key)
    others = effective_shortcuts(cleaned_shortcuts(changed))
    for other, keys in others.items():
        if other != action_id and key in keys:
            raise DomainValidationError(f"“{key}” já é usada por “{_BY_ID[other].label}”.")
    if key != _BY_ID[action_id].defaults[0]:
        changed[action_id] = (key,)
    return cleaned_shortcuts(changed)
