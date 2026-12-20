"""Modelos de IA que o AceClip sabe instalar: origem, tamanho, SHA-256 e licença.

Só dados conferidos: o tamanho e o SHA-256 são os publicados na origem (conferidos no
download da Etapa 4.1). Um arquivo só é aceito se bater com os dois.
"""

from dataclasses import dataclass
from urllib.parse import urlsplit


class ModelError(Exception):
    """Instalar, conferir ou remover um modelo falhou (mensagem pronta para o usuário)."""


@dataclass(frozen=True)
class ModelSpec:
    model_id: str  # também é o nome da pasta do modelo
    name: str
    purpose: str
    file_name: str  # só ASCII: o whisper.cpp não abre caminho com acento
    url: str
    size: int  # bytes
    sha256: str
    license_name: str
    license_url: str

    def __post_init__(self) -> None:
        if not self.file_name.isascii() or "/" in self.file_name or "\\" in self.file_name:
            raise ValueError(f"nome de arquivo inválido: {self.file_name!r}")
        if urlsplit(self.url).scheme != "https":
            raise ValueError("o download precisa ser por HTTPS")
        if self.size <= 0 or len(self.sha256) != 64:
            raise ValueError("tamanho e SHA-256 são obrigatórios")

    @property
    def host(self) -> str:
        return urlsplit(self.url).hostname or ""


WHISPER_TURBO = ModelSpec(
    model_id="whisper",
    name="Whisper large-v3-turbo (q5_0)",
    purpose="Transcrição da fala (destaques; legendas nas próximas etapas)",
    file_name="ggml-large-v3-turbo-q5_0.bin",
    url="https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q5_0.bin",
    size=574_041_195,
    sha256="394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2",
    license_name="MIT",
    license_url="https://huggingface.co/ggerganov/whisper.cpp",
)

CATALOG: tuple[ModelSpec, ...] = (WHISPER_TURBO,)
