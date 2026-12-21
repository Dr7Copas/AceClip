"""Garante as regras de dependência entre camadas descritas em docs/ARCHITECTURE.md.

Analisa os imports com ``ast`` (sem executar os módulos).
"""

import ast
import sys
from pathlib import Path

import pytest

APP_ROOT = Path(__file__).resolve().parents[2] / "app"

# camada -> prefixos de módulos do app que ela NÃO pode importar
# (app.modules e app.ai não existem desde a Etapa 6.1; as regras ficam para se voltarem)
FORBIDDEN = {
    "app.domain": (
        "app.application",
        "app.infrastructure",
        "app.ui",
        "app.modules",
        "app.core",
        "app.ai",
    ),
    "app.application": ("app.ui", "app.modules", "app.core"),
    "app.infrastructure": ("app.application", "app.ui", "app.modules", "app.core"),
    "app.ui": ("app.infrastructure", "app.core"),
    "app.modules": ("app.infrastructure", "app.core"),
    "app.ai": ("app.ui", "app.modules", "app.core"),
}

# Bibliotecas de terceiros permitidas no domínio, por módulo, com prazo.
# Decisão (DECISIONS.md): domínio em dataclasses puras. Hoje não há exceções.
DOMAIN_THIRD_PARTY_EXCEPTIONS: dict[str, set[str]] = {}


def _module_name(path: Path) -> str:
    relative = path.relative_to(APP_ROOT.parent).with_suffix("")
    parts = relative.parts[:-1] if relative.name == "__init__" else relative.parts
    return ".".join(parts)


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module)
        elif isinstance(node, ast.ImportFrom) and node.level > 0:
            raise AssertionError(f"Use imports absolutos em {path}")
    return found


def _app_modules() -> list[tuple[str, Path]]:
    return sorted((_module_name(path), path) for path in APP_ROOT.rglob("*.py"))


def _is_within(module: str, prefix: str) -> bool:
    return module == prefix or module.startswith(prefix + ".")


@pytest.mark.parametrize(("module", "path"), _app_modules(), ids=lambda value: str(value))
def test_layer_dependencies(module, path):
    layer = next((prefix for prefix in FORBIDDEN if _is_within(module, prefix)), None)
    if layer is None:
        return
    violations = sorted(
        imported
        for imported in _imports(path)
        for forbidden in FORBIDDEN[layer]
        if _is_within(imported, forbidden)
    )
    assert not violations, f"{module} ({layer}) não pode importar: {violations}"


@pytest.mark.parametrize(
    ("module", "path"),
    [(name, path) for name, path in _app_modules() if _is_within(name, "app.domain")],
    ids=lambda value: str(value),
)
def test_domain_uses_only_stdlib(module, path):
    allowed = DOMAIN_THIRD_PARTY_EXCEPTIONS.get(module, set())
    third_party = sorted(
        imported
        for imported in _imports(path)
        if (root := imported.split(".")[0]) != "app"
        and root not in sys.stdlib_module_names
        and root not in allowed
    )
    assert not third_party, f"Domínio deve usar só a biblioteca padrão: {module} -> {third_party}"


def test_rules_detect_a_violation(tmp_path):
    # Garante que o verificador realmente encontra imports proibidos.
    sample = tmp_path / "sample.py"
    sample.write_text("from app.ui.main_window import MainWindow\n", encoding="utf-8")
    assert any(_is_within(name, "app.ui") for name in _imports(sample))
