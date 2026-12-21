"""Volume medido por quadro em faixas de frequência: a entrada da análise musical."""

from dataclasses import dataclass

SAMPLE_RATE = 22050
HOP = 256  # amostras por quadro: 11,6 ms
FLOOR_DB = -80.0
BANDS = ("low", "mid", "high")  # graves, médios e agudos; "full" é a faixa inteira


class MusicAnalysisError(Exception):
    """A análise da música falhou; mensagem pronta para o usuário."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True, slots=True)
class BandLevels:
    """dB por quadro de ``HOP`` amostras a ``SAMPLE_RATE`` Hz (abaixo de ``FLOOR_DB`` vira
    ``FLOOR_DB``). As faixas podem ter tamanhos um pouco diferentes; vale o menor."""

    low: tuple[float, ...]
    mid: tuple[float, ...]
    high: tuple[float, ...]
    full: tuple[float, ...]

    @property
    def frames(self) -> int:
        return min(len(self.low), len(self.mid), len(self.high), len(self.full))

    def band(self, name: str) -> tuple[float, ...]:
        return getattr(self, name)


def frame_seconds() -> float:
    return HOP / SAMPLE_RATE


def clamp_db(value: float) -> float:
    return FLOOR_DB if value != value else max(FLOOR_DB, value)  # NaN → piso
