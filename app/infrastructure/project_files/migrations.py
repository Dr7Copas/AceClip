"""Migrações explícitas do formato ``.aceclip``, uma versão por vez (N → N+1).

Para criar uma nova versão, veja "Como adicionar uma versão" em ``docs/PROJECT_FORMAT.md``.

Contrato de cada migração:
- recebe uma cópia do documento na versão N (dict já com ``format_version == N``);
- devolve o documento na versão N+1, com ``format_version`` atualizado;
- é pura: não lê arquivos, relógio nem rede;
- não precisa validar o resultado: a validação completa acontece depois da última etapa.
"""

import copy
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.infrastructure.project_files.codec import CURRENT_FORMAT_VERSION, read_format_version
from app.infrastructure.project_files.errors import (
    ProjectFormatError,
    UnsupportedProjectVersionError,
)

Document = dict[str, Any]
Migration = Callable[[Document], Document]


def _v1_to_v2(document: Document) -> Document:
    """A v2 acrescenta mídia e timeline; projetos v1 não tinham nenhuma das duas."""
    present = [key for key in ("media", "timeline") if key in document]
    if present:  # a v1 recusava campos desconhecidos: não sobrescrever em silêncio
        raise ValueError(f"campo desconhecido na versão 1: {', '.join(present)}")
    return {**document, "format_version": 2, "media": [], "timeline": {"tracks": []}}


_V3_TRACK_DEFAULTS = {"muted": False, "hidden": False, "locked": False}
_V3_CLIP_DEFAULTS = {
    "speed": {"numerator": 1, "denominator": 1},
    "volume": {"base": 100, "keyframes": []},
    "brightness": {"base": 0, "keyframes": []},
    "contrast": {"base": 0, "keyframes": []},
    "saturation": {"base": 0, "keyframes": []},
    "fade_in": 0,
    "fade_out": 0,
    "transition_out": None,
}


def _v2_to_v3(document: Document) -> Document:
    """A v3 só acrescenta campos com valores neutros (nada muda no vídeo)."""
    if "markers" in document:
        raise ValueError("campo desconhecido na versão 2: markers")
    for track in document["timeline"]["tracks"]:
        _add_defaults(track, _V3_TRACK_DEFAULTS)
        for clip in track["clips"]:
            _add_defaults(clip, _V3_CLIP_DEFAULTS)
    return {**document, "format_version": 3, "markers": []}


_V4_CLIP_DEFAULTS = {
    "zoom": {"base": 100, "keyframes": []},
    "focus_x": {"base": 500, "keyframes": []},
    "focus_y": {"base": 500, "keyframes": []},
}


def _v3_to_v4(document: Document) -> Document:
    """A v4 só acrescenta o enquadramento neutro (imagem encaixada e centralizada)."""
    for track in document["timeline"]["tracks"]:
        for clip in track["clips"]:
            _add_defaults(clip, _V4_CLIP_DEFAULTS, version=3)
    return {**document, "format_version": 4}


def _v4_to_v5(document: Document) -> Document:
    """A v5 acrescenta as legendas; projetos v4 não tinham nenhuma."""
    if "captions" in document:
        raise ValueError("campo desconhecido na versão 4: captions")
    return {**document, "format_version": 5, "captions": []}


def _v5_to_v6(document: Document) -> Document:
    """A v6 acrescenta as correções de batidas; projetos v5 não tinham nenhuma."""
    if "beat_corrections" in document:
        raise ValueError("campo desconhecido na versão 5: beat_corrections")
    return {**document, "format_version": 6, "beat_corrections": []}


def _v6_to_v7(document: Document) -> Document:
    """A v7 só aceita mais tipos de transição: um projeto v6 vale como está."""
    return {**document, "format_version": 7}


def _v7_to_v8(document: Document) -> Document:
    """A v8 acrescenta o estilo das legendas; projetos v7 usavam o visual padrão."""
    if "caption_style" in document:
        raise ValueError("campo desconhecido na versão 7: caption_style")
    default = {
        "font": "Anton", "size": "medium", "position": "bottom", "text_color": "#FFFFFF",
        "highlight": "#F2A81D", "background": "outline", "uppercase": False,
    }  # fmt: skip
    return {**document, "format_version": 8, "caption_style": default}


def _v8_to_v9(document: Document) -> Document:
    """A v9 acrescenta as sobreposições e a fonte do usuário no estilo das legendas."""
    style = document.get("caption_style")
    if "overlays" in document or not isinstance(style, dict) or "font_file" in style:
        raise ValueError("campo desconhecido na versão 8: overlays ou caption_style.font_file")
    return {
        **document, "format_version": 9, "caption_style": {**style, "font_file": None},
        "overlays": [],
    }  # fmt: skip


_V10_STYLE_DEFAULTS = {
    "animation": "none", "animation_speed": 100, "animation_intensity": 50, "scale": 100,
    "offset_y": 0, "spacing": 0, "glow": None, "shadow": None, "emphasis": "#FF3D3D",
}  # fmt: skip
_V10_OVERLAY_DEFAULTS = {
    "media_id": None, "source_in": {"numerator": 0, "denominator": 1}, "loop": False,
    "blend": "normal", "fill": False,
}  # fmt: skip


def _v9_to_v10(document: Document) -> Document:
    """A v10 só acrescenta campos com valores neutros (nada muda no vídeo)."""
    for source in document["media"]:
        if source["video"] is not None:
            _add_defaults(source["video"], {"still": False}, version=9)
    for track in document["timeline"]["tracks"]:
        for clip in track["clips"]:
            _add_defaults(clip, {"effects": [], "speed_ramp": []}, version=9)
    for caption in document["captions"]:
        _add_defaults(caption, {"emphasis": []}, version=9)
    _add_defaults(document["caption_style"], _V10_STYLE_DEFAULTS, version=9)
    for overlay in document["overlays"]:
        _add_defaults(overlay, _V10_OVERLAY_DEFAULTS, version=9)
    return {**document, "format_version": 10}


def _v10_to_v11(document: Document) -> Document:
    """A v11 só acrescenta o enquadramento empilhado (nenhum)."""
    for track in document["timeline"]["tracks"]:
        for clip in track["clips"]:
            _add_defaults(clip, {"stack": None}, version=10)
    return {**document, "format_version": 11}


def _v11_to_v12(document: Document) -> Document:
    """A v12 só acrescenta o fundo borrado (desligado: as bordas continuam pretas)."""
    for track in document["timeline"]["tracks"]:
        for clip in track["clips"]:
            _add_defaults(clip, {"blur_background": False}, version=11)
    return {**document, "format_version": 12}


def _add_defaults(target: Document, defaults: Document, version: int = 2) -> None:
    present = sorted(key for key in defaults if key in target)
    if present:  # versões antigas recusavam campos desconhecidos: não sobrescrever em silêncio
        raise ValueError(f"campo desconhecido na versão {version}: {', '.join(present)}")
    target.update(copy.deepcopy(defaults))


# versão de origem -> função que leva à versão seguinte
MIGRATIONS: Mapping[int, Migration] = {
    1: _v1_to_v2,
    2: _v2_to_v3,
    3: _v3_to_v4,
    4: _v4_to_v5,
    5: _v5_to_v6,
    6: _v6_to_v7,
    7: _v7_to_v8,
    8: _v8_to_v9,
    9: _v9_to_v10,
    10: _v10_to_v11,
    11: _v11_to_v12,
}


@dataclass(frozen=True)
class MigrationResult:
    document: Document
    source_version: int
    applied: tuple[int, ...]  # versões de origem de cada etapa aplicada

    @property
    def migrated(self) -> bool:
        return bool(self.applied)


def migrate_to_current(
    data: object,
    path: Path | None = None,
    *,
    migrations: Mapping[int, Migration] = MIGRATIONS,
    current_version: int = CURRENT_FORMAT_VERSION,
) -> MigrationResult:
    """Leva um documento de qualquer versão suportada até ``current_version``.

    O documento original nunca é alterado.
    """
    source_version = read_format_version(data, path, current_version=current_version)
    assert isinstance(data, dict)  # garantido por read_format_version

    if source_version == current_version:
        return MigrationResult(data, source_version, ())

    document: Document = copy.deepcopy(data)
    applied: list[int] = []
    version = source_version
    while version < current_version:
        migration = migrations.get(version)
        if migration is None:
            raise UnsupportedProjectVersionError(
                f"Projetos no formato versão {version} não podem mais ser abertos "
                "por esta versão do AceClip.",
                path,
                version,
            )
        try:
            document = migration(document)
        except (KeyError, TypeError, ValueError) as error:
            raise ProjectFormatError(
                f"Não foi possível converter o projeto da versão {version} para "
                f"{version + 1}: {error}",
                path,
            ) from error
        if not isinstance(document, dict) or document.get("format_version") != version + 1:
            raise RuntimeError(
                f"Migração {version}→{version + 1} não atualizou format_version corretamente"
            )
        applied.append(version)
        version += 1

    return MigrationResult(document, source_version, tuple(applied))


def check_migration_chain(
    migrations: Mapping[int, Migration] = MIGRATIONS,
    current_version: int = CURRENT_FORMAT_VERSION,
) -> None:
    """Garante que as migrações formam uma cadeia contínua até a versão atual.

    Levanta ``ValueError`` descrevendo o problema. Usado pelos testes.
    """
    if not migrations:
        return
    versions = sorted(migrations)
    expected = list(range(versions[0], current_version))
    if versions != expected:
        raise ValueError(f"Cadeia de migrações incompleta: existem {versions}, esperado {expected}")
