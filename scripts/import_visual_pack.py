"""Põe em ``resources\\library`` as imagens escolhidas do Brackeys VFX Bundle.

Uso: ``.venv\\Scripts\\python.exe scripts\\import_visual_pack.py PASTA``, com ``PASTA`` sendo o
``brackeys_vfx_bundle`` extraído. Só troca os registros e arquivos deste pacote; os outros
ficam como estão. ``import_asset_packs.py`` refaz a pasta toda: rode este depois dele.
As folhas de animação (``flipbooks`` e ``predrawn``) ficam de fora: ver
``docs/ASSETS_FONTES.md``. Nada é baixado aqui.
"""

import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "resources" / "library"
PREFIX = "brackeys-"
LICENSE = "Brackeys-VFX-Bundle-LICENSE.txt"
# família do pacote: (nome, identificador, categoria, números escolhidos, palavras de busca)
# os números que faltam são quase iguais a outro da mesma família
IMAGES = {
    "circle": ("Anel de luz", "anel", "Brilhos", "01 02 03 05", "círculo onda choque"),
    "effect": ("Raios em volta", "raios", "Impactos", "01 02 03", "burst foco"),
    "flare": ("Reflexo de lente", "reflexo", "Brilhos", "01", "flare lente"),
    "light": ("Halo", "halo", "Brilhos", "01 03", "luz círculo"),
    "spotlight": ("Ponto de luz", "ponto-de-luz", "Brilhos", "01 03 05 08", "glow brilho"),
    "star": ("Estrela de luz", "estrela", "Brilhos", "02 03 04 05 07 08 09", "brilho star"),
    "trace": ("Risco de luz", "risco", "Brilhos", "01 03 05", "trilha trace"),
    "window": ("Luz de janela", "janela", "Brilhos", "01 04", "window sombra"),
    "dirt": ("Respingo", "respingo", "Fumaça e poeira", "01 02 03", "sujeira terra dirt"),
    "smoke": ("Fumaça", "fumaca", "Fumaça e poeira", "01 03 04 05 07_strong 08 10",
              "smoke nuvem poeira"),
    "fire": ("Faíscas de fogo", "faiscas", "Fogo", "01", "fire brasa"),
    "flame": ("Chama", "chama", "Fogo", "01 02 05 06", "flame fogo"),
    "muzzle": ("Clarão de tiro", "clarao", "Impactos", "01 02 04", "muzzle arma disparo"),
    "scorch": ("Estouro de luz", "estouro", "Impactos", "01 03", "scorch impacto"),
    "scratch": ("Marca de garra", "garra", "Impactos", "01", "scratch garra corte"),
    "slash": ("Arco de golpe", "arco", "Impactos", "02 03 04", "slash espada corte"),
    "spark": ("Raio elétrico", "raio", "Raios e magia", "01 02 03 05 06 07",
              "relâmpago eletricidade lightning"),
    "magic": ("Símbolo mágico", "magia", "Raios e magia", "01 02 03 04 05", "magic runa mira"),
    "twirl": ("Redemoinho", "redemoinho", "Raios e magia", "01 03 04", "twirl giro portal"),
    "symbol": ("Símbolo", "simbolo", "Símbolos", "01 02", "coração estrela like"),
}  # fmt: skip


def entries(folder: Path) -> list[tuple[Path, dict]]:
    found = []
    for family, (name, slug, category, numbers, words) in IMAGES.items():
        for order, number in enumerate(numbers.split(), 1):
            identifier = f"{PREFIX}{slug}-{order}"
            found.append((folder / f"{family}_{number}_a.png", {
                "id": identifier, "name": f"{name} {order}", "category": category,
                "kind": "imagem", "format": "png", "file": f"images/brackeys/{slug}-{order}.png",
                "source_url": "https://brackeysgames.itch.io/brackeys-vfx-bundle",
                # o pacote não diz qual textura é de quem
                "author": "Kenney e Picster, reunidos por Brackeys",
                "license": "CC0-1.0",
                "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
                "commercial_use": True, "redistribution_allowed": True,
                "modification_allowed": True, "attribution_required": False,
                "attribution_text": "Kenney, Picster e Brackeys (CC0-1.0)",
                "integration_status": "APPROVED", "acquired": "2026-12-22",
                "original_name": f"{family}_{number}_a", "keywords": [family, *words.split()],
                "changes": "nenhuma, além do nome do arquivo",
            }))  # fmt: skip
    return found


def main(pack: Path) -> int:
    manifest = TARGET / "asset_manifest.json"
    data = json.loads(manifest.read_text(encoding="utf-8"))
    kept = [a for a in data["assets"] if not a["id"].startswith(PREFIX)]
    wanted = entries(pack / "particles" / "alpha")
    missing = [source.name for source, _ in wanted if not source.is_file()]
    if missing:
        print("Faltam no pacote:", ", ".join(missing))
        return 1
    images = TARGET / "images" / "brackeys"
    shutil.rmtree(images, ignore_errors=True)
    images.mkdir(parents=True)
    for source, item in wanted:
        target = TARGET / item["file"]
        shutil.copyfile(source, target)
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        kept.append(item | {"file_hash": f"sha256:{digest}"})
    shutil.copyfile(pack / "LICENSE & CREDITS.txt", TARGET / "licenses" / LICENSE)
    text = json.dumps(data | {"assets": kept}, ensure_ascii=False, indent=1)
    manifest.write_text(text + "\n", encoding="utf-8", newline="\n")
    size = sum(f.stat().st_size for f in images.iterdir())
    print(f"{len(wanted)} imagens, {size / 2**20:.1f} MB; {len(kept)} recursos no manifesto")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1])))
