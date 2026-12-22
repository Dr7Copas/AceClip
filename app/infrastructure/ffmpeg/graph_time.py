"""Tempo escrito nos filtros do FFmpeg."""

from fractions import Fraction


def seconds_text(value: Fraction) -> str:
    """Microssegundos truncados: arredondar para cima faria o FFmpeg pular o quadro pedido."""
    micros = value.numerator * 1_000_000 // value.denominator
    return f"{micros // 1_000_000}.{micros % 1_000_000:06d}"
