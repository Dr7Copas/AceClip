"""Gera ``resources\\library`` a partir dos pacotes baixados e conferidos à mão.

Uso: ``.venv\\Scripts\\python.exe scripts\\import_asset_packs.py PASTA``, com ``PASTA`` contendo
``sfxkit``, ``kint``, ``kui``, ``barty`` (clones do GitHub), ``gamejam`` (o ZIP do itch.io
extraído) e ``fonts``. Converte os WAV para OGG, copia as licenças e escreve
``asset_manifest.json``. Fontes, licenças e motivos: ``docs/ASSETS_FONTES.md``. Nenhum pacote é
baixado aqui.
"""

import hashlib
import json
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.asset_names import BASES, GAME_JAM, GAME_JAM_GROUPS, GROUPS, KENNEY, MODIFIERS  # noqa: E402

from app.infrastructure.ffmpeg import find_ffmpeg  # noqa: E402
from app.infrastructure.fonts import font_family  # noqa: E402

TARGET = ROOT / "resources" / "library"
ACQUIRED = "2026-12-22"
# A timeline arredonda a duração para baixo em quadros inteiros: um clique de 12 ms daria zero
# quadros. O silêncio no fim passa de um quadro a 24 fps, então só ele é arredondado fora.
PADDING_SECONDS = 0.05
PADDED = "50 ms de silêncio no fim"
CHANGES = f"convertido de WAV para OGG; {PADDED}"
CC0 = ("CC0-1.0", "https://creativecommons.org/publicdomain/zero/1.0/")
OFL = ("OFL-1.1", "https://openfontlicense.org/")
APACHE = ("Apache-2.0", "https://www.apache.org/licenses/LICENSE-2.0")
FONTS = {
    "bebasneue": ("ofl", "Dharma Type", OFL, "Cinema"),
    "bangers": ("ofl", "The Bangers Project Authors", OFL, "Gaming"),
    "poppins": ("ofl", "The Poppins Project Authors", OFL, "Moderna"),
    "creepster": ("ofl", "Font Diner, Inc", OFL, "Terror"),
    "pressstart2p": ("ofl", "The Press Start 2P Project Authors", OFL, "Retrô"),
    "luckiestguy": ("apache", "Astigmatic", APACHE, "Gaming"),
    "permanentmarker": ("apache", "Font Diner, Inc", APACHE, "Manuscrita"),
}


def portuguese(name: str) -> str:
    """ "Whoosh, fast and hard" → "Whoosh rápido e forte": base e modificadores traduzidos."""
    base, _, rest = name.partition(", ")
    words = [MODIFIERS[part] for part in rest.split(", ")] if rest else []
    return " ".join([BASES[base], *words])


def entry(identifier, name, category, kind, file, author, licence, url, **extra) -> dict:
    return {
        "id": identifier, "name": name, "category": category, "kind": kind,
        "format": Path(file).suffix[1:], "file": file, "source_url": url, "author": author,
        "license": licence[0], "license_url": licence[1], "commercial_use": True,
        "redistribution_allowed": True, "modification_allowed": True,
        "attribution_required": False, "attribution_text": f"{author} ({licence[0]})",
        "integration_status": "APPROVED", "acquired": ACQUIRED, **extra,
    }  # fmt: skip


def sfx_kit(folder: Path) -> list[tuple[Path, dict]]:
    url = "https://github.com/wyzowl/sfx-kit"
    found = []
    for sound in json.loads((folder / "sounds.json").read_text(encoding="utf-8"))["sounds"]:
        item = entry(
            f"wyzowl-{sound['id']}", portuguese(sound["name"]), GROUPS[sound["category"]], "som",
            f"sounds/wyzowl/{sound['id']}.ogg", "Wyzowl", CC0, url,
            original_name=sound["name"], keywords=sound["tags"],
            sync_seconds=sound["sync"]["at"], changes=CHANGES,
        )  # fmt: skip
        found.append((folder / sound["file"], item))
    return found


def kenney(folder: Path, pack: str, url: str) -> list[tuple[Path, dict]]:
    found = []
    for path in sorted((folder / "addons").rglob("*.wav")):
        match = re.fullmatch(r"([a-z]+)_?(\d*)", path.stem)
        family, number = match[1], int(match[2] or 1)
        # muitas variações quase iguais: até 3 de cada (as chaves da UI Audio são 38)
        if number > (6 if family == "switch" and pack == "ui" else 3):
            continue
        # os dois pacotes têm "click" e "switch": letra no segundo para não repetir o nome
        label = f"{number}B" if pack == "ui" else str(number)
        item = entry(
            f"kenney-{pack}-{path.stem.replace('_', '-')}", f"{KENNEY[family]} {label}",
            "Interface", "som", f"sounds/kenney/{pack}-{path.stem}.ogg", "Kenney", CC0, url,
            original_name=path.stem, keywords=[family, "ui"],
            changes=CHANGES,
        )  # fmt: skip
        found.append((path, item))
    return found


def motion_graphics(folder: Path) -> list[tuple[Path, dict]]:
    base = folder / "skills" / "sound-effects"
    found, counts = [], {}
    names = {"whoosh": "Whoosh", "riser": "Subida", "impact": "Impacto", "pop": "Pop",
             "click": "Clique", "tick": "Tique", "typing": "Digitação", "ding": "Sino",
             "transition": "Passagem", "glitch": "Glitch", "ui-blip": "Bipe",
             "ambience": "Som de sala"}  # fmt: skip
    for line in (base / "LICENSES.md").read_text(encoding="utf-8").splitlines():
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if len(cells) != 5 or not cells[0].endswith(".ogg"):
            continue
        file, group, _seconds, author, link = cells
        url = re.search(r"\((https://[^)]+)\)", link)[1]
        path = base / "sfx" / file
        # os da Kenney de interface já vêm dos pacotes originais
        if re.search(r"kenney.nl/assets/(interface-sounds|ui-audio)", url) or not path.is_file():
            continue
        counts[group] = counts.get(group, 0) + 1
        author = re.split(r" via | \(", author)[0].rstrip(",")
        item = entry(
            f"cc0-{path.stem}" if "kit" not in file else f"cc0-kit-{path.stem}",
            f"{names[group]} {counts[group]} ({author})", GROUPS[group], "som",
            f"sounds/cc0/{file.replace('/', '-')}", author, CC0, url,
            original_name=path.stem, keywords=[group, *path.stem.split("-")],
            changes=f"aparado e normalizado por Barty-Bart/motion-graphics; {PADDED}",
        )  # fmt: skip
        found.append((path, item))
    return found


def game_jam(folder: Path) -> list[tuple[Path, dict]]:
    found = []
    for path in sorted(folder.rglob("*.wav")):
        found.append((path, entry(
            f"handpress-{path.stem.replace('_', '-')}", GAME_JAM[path.stem],
            GAME_JAM_GROUPS[path.parent.name], "som", f"sounds/handpress/{path.stem}.ogg",
            "HandPress", CC0, "https://handpress.itch.io/game-jam-audio-kit",
            original_name=path.stem, keywords=["game", "jogo", *path.stem.split("_")],
            changes=CHANGES,
        )))  # fmt: skip
    return found


def fonts(folder: Path) -> list[tuple[Path, dict]]:
    found = []
    for name, (tree, author, licence, category) in FONTS.items():
        (path,) = (folder / name).glob("*.ttf")
        found.append((path, entry(
            f"fonte-{name}", font_family(path), category, "fonte", f"fonts/{path.name}", author,
            licence, f"https://github.com/google/fonts/tree/main/{tree}/{name}",
            original_name=path.stem, keywords=["fonte", "letra"], changes="nenhuma",
        )))  # fmt: skip
        (text,) = (folder / name).glob("*.txt")
        shutil.copyfile(text, TARGET / "licenses" / f"{path.stem}-LICENSE.txt")
    return found


def place(source: Path, item: dict, ffmpeg: Path) -> dict:
    target = TARGET / item["file"]
    target.parent.mkdir(parents=True, exist_ok=True)
    if item["kind"] == "fonte":
        shutil.copyfile(source, target)
    else:
        command = [str(ffmpeg), "-v", "error", "-nostdin", "-y", "-i", str(source), "-map_metadata",
                   "-1", "-fflags", "+bitexact", "-flags:a", "+bitexact", "-ar", "48000",
                   "-af", f"apad=pad_dur={PADDING_SECONDS}",
                   "-c:a", "libvorbis", "-q:a", "6", str(target)]  # fmt: skip
        subprocess.run(command, check=True, capture_output=True, timeout=60)
    return item | {"file_hash": "sha256:" + hashlib.sha256(target.read_bytes()).hexdigest()}


def main(packs: Path) -> int:
    ffmpeg = find_ffmpeg().binaries.ffmpeg
    shutil.rmtree(TARGET, ignore_errors=True)
    (TARGET / "licenses").mkdir(parents=True)
    github = "https://github.com/"
    wanted = [
        *sfx_kit(packs / "sfxkit"),
        *kenney(packs / "kint", "interface", github + "Calinou/kenney-interface-sounds"),
        *kenney(packs / "kui", "ui", github + "Calinou/kenney-ui-audio"),
        *motion_graphics(packs / "barty"),
        *game_jam(packs / "gamejam"),
        *fonts(packs / "fonts"),
    ]
    for source, name in (
        ("sfxkit/LICENSE", "SFX-Kit-LICENSE.txt"),
        ("kint/LICENSE.txt", "Kenney-Interface-Sounds-LICENSE.txt"),
        ("kui/LICENSE.txt", "Kenney-UI-Audio-LICENSE.txt"),
        ("gamejam/LICENSE-CC0.txt", "Game-Jam-Audio-Kit-LICENSE.txt"),
        ("barty/skills/sound-effects/LICENSES.md", "Motion-Graphics-SFX-LICENSES.txt"),
    ):
        shutil.copyfile(packs / source, TARGET / "licenses" / name)
    with ThreadPoolExecutor(8) as pool:
        items = list(pool.map(lambda pair: place(*pair, ffmpeg), wanted))
    seen: dict[str, str] = {}
    kept = []
    for item in items:
        if item["file_hash"] in seen:
            print(f"repetido: {item['id']} = {seen[item['file_hash']]}")
            (TARGET / item["file"]).unlink()
            continue
        seen[item["file_hash"]] = item["id"]
        kept.append(item)
    assert len({item["id"] for item in kept}) == len(kept)
    text = json.dumps({"version": 1, "assets": kept}, ensure_ascii=False, indent=1)
    (TARGET / "asset_manifest.json").write_text(text + "\n", encoding="utf-8", newline="\n")
    size = sum(f.stat().st_size for f in TARGET.rglob("*") if f.is_file())
    print(f"{len(kept)} recursos, {size / 2**20:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1])))
