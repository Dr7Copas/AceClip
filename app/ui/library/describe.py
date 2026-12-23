"""Como os itens da Biblioteca e os dados deles aparecem escritos."""

from app.application.use_cases.library import USER_CATEGORY
from app.domain.library import AssetFacts, LibraryItem, LibraryKind, Origin
from app.ui.formatting import format_duration

NO_LICENSE = "Licença não informada"
COUNTS = {
    LibraryKind.SOUND: ("som", "sons"),
    LibraryKind.IMAGE: ("imagem", "imagens"),
    LibraryKind.VIDEO: ("vídeo", "vídeos"),
    LibraryKind.FONT: ("fonte", "fontes"),
}


def describe(item: LibraryItem, missing: bool) -> str:
    if item.origin is Origin.PACK:
        return f"{item.name}  ·  {item.category}"
    if item.origin is Origin.ACECLIP:
        group = "AceClip"
    else:
        group = "seu" if item.category in ("", USER_CATEGORY) else item.category
    text = f"{item.name}  ·  {group}"
    return f"{text}  ·  arquivo não encontrado" if missing else text


def facts_text(facts: AssetFacts, alpha: str = "com canal de transparência") -> str:
    parts = []
    if facts.duration:
        short = f"{facts.duration:.1f} s".replace(".", ",")
        parts.append(short if facts.duration < 60 else format_duration(facts.duration))
    if facts.width:
        parts.append(f"{facts.width}×{facts.height}")
    if facts.has_alpha:
        parts.append(alpha)
    return "  ·  ".join(parts)


def font_style(family: str, size: int) -> str:
    """Folha de estilo com a fonte. O nome vem de dentro de um arquivo baixado: com sinais que
    fechariam o texto, ele poderia acrescentar regras, e então não é usado."""
    if any(c in "'\"\\;{}()" or not c.isprintable() for c in family):
        return ""
    return f"font-family: '{family}'; font-size: {size}px;"


def duty(item: LibraryItem) -> str:
    """Autor, licença e crédito numa linha, sempre à vista no painel."""
    if item.origin is Origin.ACECLIP:
        return "Gerado pelo AceClip"
    if item.origin is Origin.PACK:
        rule = "crédito obrigatório" if item.attribution_required else "crédito opcional"
        return f"{item.author}  ·  {item.license}  ·  {rule}"
    about = [item.author, item.license or NO_LICENSE]
    if item.attribution_required:
        about.append("crédito obrigatório")
    return "  ·  ".join(filter(None, about))


def details(item: LibraryItem) -> str:
    """Dados, link e caminho (os do programa não mostram onde ficam)."""
    path = str(item.path) if item.origin is Origin.USER else ""
    return "\n".join(filter(None, (facts_text(item.facts), item.source_url, path)))


def counted(kinds: list[LibraryKind]) -> str:
    """ "3 sons, 1 imagem" (vazio se não há nada)."""
    parts = []
    for kind, (one, many) in COUNTS.items():
        number = kinds.count(kind)
        if number:
            parts.append(f"{number} {one if number == 1 else many}")
    return ", ".join(parts)
