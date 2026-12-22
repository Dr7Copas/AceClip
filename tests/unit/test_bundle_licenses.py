"""Licenças que vão junto com o executável (Etapa 8.2)."""

import re

from scripts.bundle_licenses import ROOT, collect, runtime_distributions

NOTICES = (ROOT / "resources" / "licenses" / "AVISOS_DE_TERCEIROS.txt").read_text("utf-8")


def normalized(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def test_runtime_distributions_follow_the_dependencies_without_dev_tools():
    names = {normalized(d.metadata["Name"]) for d in runtime_distributions()}
    assert {"pyside6", "shiboken6", "pydantic", "pydantic-core"} <= names
    assert not names & {"pytest", "ruff", "pyinstaller", "aceclip"}


def test_every_bundled_distribution_is_in_the_notices():
    text = normalized(NOTICES)
    for distribution in runtime_distributions():
        name = normalized(distribution.metadata["Name"])
        family = name.split("-")[0]  # PySide6-Essentials/Addons ficam em "PySide6"
        assert name in text or family in text, name


def test_collect_copies_the_texts_and_appends_the_versions(tmp_path):
    ffmpeg = tmp_path / "ffmpeg-9.1" / "bin"
    ffmpeg.mkdir(parents=True)
    (ffmpeg.parent / "README.txt").write_text(
        "Source Code: https://github.com/FFmpeg/FFmpeg/commit/74e4393595\n", encoding="utf-8"
    )
    target = tmp_path / "licenses"
    collect(target, ffmpeg, "1.2.3", "9.1-full")
    names = {p.name for p in target.iterdir()}
    assert {"AVISOS_DE_TERCEIROS.txt", "GPL-3.0.txt", "LGPL-3.0.txt", "AceClip-LICENSE.txt",
            "Python-LICENSE.txt", "FFmpeg-README.txt", "pydantic-LICENSE.txt"} <= names  # fmt: skip
    credits = (target / "CREDITOS_DA_BIBLIOTECA.txt").read_text(encoding="utf-8")
    assert "HandPress" in credits and "Wyzowl" in credits and "SIL" not in credits
    assert "OFL-1.1" in credits and "Biblioteca-Bangers-Regular-LICENSE.txt" in names
    assert "Biblioteca-SFX-Kit-LICENSE.txt" in names
    cited = set(re.findall(r"[\w.-]+-LICENSE\.txt|[\w.-]+-3\.0\.txt", NOTICES))
    assert cited and cited <= names, cited - names  # todo arquivo citado nos avisos existe
    notices = (target / "AVISOS_DE_TERCEIROS.txt").read_text(encoding="utf-8")
    assert notices.startswith(NOTICES.rstrip("\n"))
    assert "- AceClip 1.2.3" in notices
    assert (
        "- FFmpeg 9.1-full (código-fonte: https://github.com/FFmpeg/FFmpeg/commit/74e4393595)"
        in (notices)
    )
    assert "GNU LESSER GENERAL PUBLIC LICENSE" in (target / "LGPL-3.0.txt").read_text("utf-8")
    assert "GNU GENERAL PUBLIC LICENSE" in (target / "GPL-3.0.txt").read_text("utf-8")


def test_only_packages_that_went_into_the_bundle_are_listed(tmp_path):
    ffmpeg = tmp_path / "bin"
    ffmpeg.mkdir()
    bundle = tmp_path / "_internal"
    (bundle / "PySide6").mkdir(parents=True)
    (bundle / "PySide6" / "Qt6Core.dll").write_bytes(b"x")  # do PySide6-Essentials
    target = tmp_path / "licenses"
    collect(target, ffmpeg, "1.0.0", "9.1", bundle)
    notices = (target / "AVISOS_DE_TERCEIROS.txt").read_text(encoding="utf-8")
    assert "- PySide6_Essentials " in notices and "- pydantic " in notices
    assert "WebEngine" not in notices.split("Versões usadas neste build")[1]
