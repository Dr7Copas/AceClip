"""Monta ``dist\\AceClip\\licenses``: os avisos de terceiros (com as versões deste build) e
os textos das licenças de tudo o que vai junto com o AceClip."""

import importlib.metadata as metadata
import json
import re
import shutil
import sys
from pathlib import Path

from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parents[1]
NOTICES = "AVISOS_DE_TERCEIROS.txt"
CREDITS = "CREDITOS_DA_BIBLIOTECA.txt"
_COMMIT_RE = re.compile(r"github\.com/FFmpeg/FFmpeg/commit/([0-9a-f]+)")


def runtime_distributions(root: str = "aceclip") -> list[metadata.Distribution]:
    """O pacote do AceClip e tudo de que ele depende para rodar (sem os extras de dev)."""
    seen: dict[str, metadata.Distribution] = {}
    pending = [root]
    while pending:
        name = pending.pop()
        key = name.lower().replace("_", "-")
        if key in seen:
            continue
        distribution = metadata.distribution(name)
        seen[key] = distribution
        for text in distribution.requires or []:
            requirement = Requirement(text)
            if requirement.marker is None or requirement.marker.evaluate({"extra": ""}):
                pending.append(requirement.name)
    return [d for k, d in sorted(seen.items()) if k != root]


def license_files(distribution: metadata.Distribution) -> list[Path]:
    return [
        Path(str(distribution.locate_file(f)))
        for f in distribution.files or []
        if "licenses" in f.parts and not f.name.startswith("LicenseRef-")
    ]


def in_bundle(distribution: metadata.Distribution, bundle: Path | None) -> bool:
    """O PyInstaller levou o pacote? Pacotes com DLL/PYD contam se ao menos uma foi junto
    (PySide6-WebEngine, por exemplo, fica de fora); os só de Python sempre contam."""
    binaries = [f for f in distribution.files or [] if f.suffix.lower() in (".dll", ".pyd")]
    if bundle is None or not binaries:
        return True
    return any((bundle / Path(*f.parts)).is_file() for f in binaries)


def ffmpeg_source_commit(readme: Path) -> str | None:
    match = _COMMIT_RE.search(readme.read_text(encoding="utf-8", errors="replace"))
    return match.group(1) if match else None


def library_credits(library: Path) -> str:
    """Autor, licença, origem e mudanças de cada recurso da Biblioteca."""
    assets = json.loads((library / "asset_manifest.json").read_text(encoding="utf-8"))["assets"]
    lines = ["Créditos dos sons, imagens, vídeos e fontes da Biblioteca do AceClip", ""]
    for asset in assets:
        duty = "obrigatório" if asset["attribution_required"] else "opcional"
        lines += [
            f"{asset['name']} (original: {asset['original_name']})",
            f"  Autor: {asset['author']}. Licença: {asset['license']}, {asset['license_url']}",
            f"  Origem: {asset['source_url']}. Mudanças: {asset['changes']}. Crédito {duty}.",
        ]
    return "\n".join(lines) + "\n"


def collect(
    target: Path,
    ffmpeg_dir: Path,
    aceclip_version: str,
    ffmpeg_version: str,
    bundle: Path | None = None,
) -> None:
    """``ffmpeg_dir``: a pasta ``bin`` do FFmpeg copiado (o README do build fica acima).
    ``bundle``: o ``_internal`` do executável, para listar só os pacotes que foram junto."""
    target.mkdir(parents=True, exist_ok=True)
    for source in (ROOT / "resources" / "licenses").glob("*.txt"):
        shutil.copy2(source, target / source.name)
    library = ROOT / "resources" / "library"
    for source in (library / "licenses").glob("*.txt"):
        shutil.copy2(source, target / f"Biblioteca-{source.name}")
    (target / CREDITS).write_text(library_credits(library), encoding="utf-8")
    shutil.copy2(ROOT / "LICENSE", target / "AceClip-LICENSE.txt")
    shutil.copy2(Path(sys.base_prefix) / "LICENSE.txt", target / "Python-LICENSE.txt")
    lines = [
        "",
        "",
        "Versões usadas neste build",
        "--------------------------",
        f"- AceClip {aceclip_version}",
        f"- Python {sys.version.split()[0]}",
    ]
    for distribution in runtime_distributions():
        if not in_bundle(distribution, bundle):
            continue
        name = distribution.metadata["Name"]
        lines.append(f"- {name} {distribution.version}")
        for license_file in license_files(distribution):
            shutil.copy2(license_file, target / f"{name}-{license_file.stem}.txt")
    readme = ffmpeg_dir.parent / "README.txt"
    commit = ffmpeg_source_commit(readme) if readme.is_file() else None
    if readme.is_file():
        shutil.copy2(readme, target / "FFmpeg-README.txt")
    source = f" (código-fonte: https://github.com/FFmpeg/FFmpeg/commit/{commit})" if commit else ""
    lines.append(f"- FFmpeg {ffmpeg_version}{source}")
    notices = target / NOTICES
    notices.write_text(
        notices.read_text(encoding="utf-8").rstrip("\n") + "\n".join(lines) + "\n",
        encoding="utf-8",
    )
