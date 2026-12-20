"""Sinais medidos numa faixa de mídia, prontos para pontuar destaques.

São medições (dB, segundos com casas decimais), não posições de edição: ``float`` aqui é
aceitável; as sugestões convertem para ``Fraction`` na saída.
"""

from dataclasses import dataclass

SILENCE_FLOOR_LUFS = -70.0  # valor usado para "sem som" (o medidor devolve -inf)


class AnalysisError(Exception):
    """A análise falhou; mensagem pronta para o usuário."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True, slots=True)
class MediaSignals:
    duration: float  # segundos
    loudness_step: float  # segundos entre medições de volume
    loudness: tuple[float, ...]  # volume momentâneo (LUFS, janela de 400 ms)
    scene_cuts: tuple[tuple[float, float], ...] = ()  # (instante, força 0–100)
    silences: tuple[tuple[float, float], ...] = ()  # (início, fim)

    def __post_init__(self) -> None:
        if self.duration < 0 or self.loudness_step <= 0:
            raise ValueError("duração ou passo inválidos")
        for start, end in self.silences:
            if end < start:
                raise ValueError("silêncio com fim antes do início")

    def loudness_per_second(self) -> list[float]:
        """Maior volume de cada segundo (o pico importa mais que a média num destaque)."""
        seconds = max(0, int(self.duration + 0.999))
        result = [SILENCE_FLOOR_LUFS] * seconds
        for index, value in enumerate(self.loudness):
            second = int(index * self.loudness_step)
            if second < seconds:
                result[second] = max(result[second], max(value, SILENCE_FLOOR_LUFS))
        return result
