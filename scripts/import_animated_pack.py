"""Põe em ``resources\\library`` as animações escolhidas do Brackeys VFX Bundle.

Uso: ``.venv\\Scripts\\python.exe -I scripts\\import_animated_pack.py PASTA``, com ``PASTA`` sendo o
``brackeys_vfx_bundle`` extraído e o FFmpeg no PATH. Cada folha de quadros (``predrawn``) vira um
vídeo sem perda, com transparência (PNG em MOV), e uma imagem de amostra. Só troca os registros
e arquivos destas animações: rode depois de ``import_visual_pack.py``. Nada é baixado aqui.
"""

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "resources" / "library"
PREFIX = "animado-"
RATE = 30
SMALLEST = 400  # altura mínima, em pixels: as menores crescem por um fator inteiro
# folha: (nome, identificador, categoria, colunas, linhas, palavras de busca)
SHEETS = {
    "explosion": ("Explosão", "explosao", "Impactos", 6, 5, "explosion estouro bomba"),
    "big_hit": ("Impacto de faíscas", "impacto", "Impactos", 6, 5, "hit golpe faísca"),
    "vortex": ("Vórtice", "vortice", "Raios e magia", 6, 5, "portal magia redemoinho"),
    "charge": ("Carga de energia", "carga", "Raios e magia", 7, 6, "charge energia raio"),
    "electric_ring": ("Anel elétrico", "anel-eletrico", "Raios e magia", 6, 5, "electric raio"),
    "lightstreaks": ("Linhas de velocidade", "velocidade", "Brilhos", 6, 5, "speed anime corrida"),
    "fire_ring": ("Anel de fogo", "anel-de-fogo", "Fogo", 6, 5, "fire ring"),
    "fire_point": ("Bola de fogo", "bola-de-fogo", "Fogo", 6, 5, "fire chama pixel"),
    "dithered_fire": ("Chão em chamas", "chamas", "Fogo", 6, 5, "fire fogo pixel"),
    "wavy_purple": ("Chama roxa", "chama-roxa", "Fogo", 6, 5, "purple magia aura"),
    "wavy_blue": ("Chama azul", "chama-azul", "Fogo", 6, 5, "blue magia aura"),
}  # fmt: skip


def frames(sheet: Path, columns: int, rows: int) -> list[QImage]:
    """Os quadros da folha, sem os vazios do fim."""
    image = QImage(str(sheet)).convertToFormat(QImage.Format.Format_RGBA8888)
    width, height = image.width() // columns, image.height() // rows
    found = [
        image.copy(n % columns * width, n // columns * height, width, height)
        for n in range(columns * rows)
    ]
    while found and not any(bytes(found[-1].constBits())[3::4]):
        found.pop()
    factor = -(-SMALLEST // height)
    size = Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation
    return [f.scaled(width * factor, height * factor, *size) for f in found]


def weight(image: QImage) -> int:
    return sum(bytes(image.constBits())[3::4])


def convert(sheet: Path, columns: int, rows: int, target: Path) -> None:
    pictures = frames(sheet, columns, rows)
    with tempfile.TemporaryDirectory() as folder:
        for number, picture in enumerate(pictures):
            picture.save(f"{folder}/{number:03}.png")
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-framerate", str(RATE), "-i", f"{folder}/%03d.png",
             "-c:v", "png", "-pred", "mixed", "-compression_level", "9", "-pix_fmt", "rgba",
             "-fflags", "+bitexact", "-flags:v", "+bitexact", str(target)],
            check=True,
        )  # fmt: skip
    fullest = max(pictures, key=weight)
    smooth = Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
    fullest.scaled(240, 120, *smooth).save(str(target.with_suffix(".png")))


def main(pack: Path) -> int:
    manifest = TARGET / "asset_manifest.json"
    data = json.loads(manifest.read_text(encoding="utf-8"))
    kept = [a for a in data["assets"] if not a["id"].startswith(PREFIX)]
    videos = TARGET / "videos" / "brackeys"
    shutil.rmtree(videos, ignore_errors=True)
    videos.mkdir(parents=True)
    for sheet, (name, slug, category, columns, rows, words) in SHEETS.items():
        target = videos / f"{slug}.mov"
        convert(pack / "predrawn" / f"{sheet}_{columns}x{rows}.png", columns, rows, target)
        kept.append({
            "id": f"{PREFIX}{slug}", "name": name, "category": category, "kind": "video",
            "format": "mov", "file": f"videos/brackeys/{slug}.mov",
            "sample": f"videos/brackeys/{slug}.png",
            "source_url": "https://codemanu.itch.io/vfx-free-pack",
            "author": "CodeManu, reunido por Brackeys",
            # o texto da página diz domínio público, e o campo dela, CC BY: vale a mais exigente
            "license": "CC-BY-4.0",
            "license_url": "https://creativecommons.org/licenses/by/4.0/",
            "commercial_use": True, "redistribution_allowed": True,
            "modification_allowed": True, "attribution_required": True,
            "attribution_text": f"“{name}”: VFX Free Pack, de CodeManu (CC BY 4.0), adaptado",
            "integration_status": "APPROVED_WITH_ATTRIBUTION", "acquired": "2026-12-22",
            "original_name": f"{sheet}_{columns}x{rows}",
            "keywords": ["animação", "pixel art", *words.split()],
            "changes": "folha de quadros convertida em vídeo a 30 quadros por segundo",
            "file_hash": f"sha256:{hashlib.sha256(target.read_bytes()).hexdigest()}",
        })  # fmt: skip
    text = json.dumps(data | {"assets": kept}, ensure_ascii=False, indent=1)
    manifest.write_text(text + "\n", encoding="utf-8", newline="\n")
    size = sum(f.stat().st_size for f in videos.iterdir())
    print(f"{len(SHEETS)} animações, {size / 2**20:.1f} MB; {len(kept)} recursos no manifesto")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1])))
