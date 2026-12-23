"""Velocidade variável no FFmpeg: a imagem por uma conta de tempo, o som em blocos emendados.

O ``atempo`` só tem uma velocidade por vez, e mudá-la no caminho atrasa o som aos poucos (até
200 ms medidos). Aqui cada bloco começa no lugar certo e dura o número exato de amostras; a
leitura passa um pouco das bordas e os blocos se cruzam, para a emenda não estalar."""

from collections.abc import Sequence
from fractions import Fraction
from itertools import pairwise

from app.domain.timeline.speed import Ramp, source_after, speed_map

BLOCK = Fraction(1, 5)  # segundos de tela
MAX_BLOCKS = 100
CROSS = Fraction(1, 50)
WARM_UP = Fraction(3, 50)  # o atempo começa fora do ritmo
_SLOT = 9  # variável das expressões do FFmpeg

Nodes = Sequence[tuple[Fraction, Fraction]]


def piecewise(nodes: Nodes, now: str) -> str:
    """Linha por partes que passa pelos nós (de → para), em árvore; as pontas continuam."""
    pieces = [
        f"({float(y):.6f}+({now}-{float(x):.6f})*{float((y2 - y) / (x2 - x)):.9f})"
        for (x, y), (x2, y2) in pairwise(nodes)
        if x2 > x
    ]
    limits = [x2 for (x, _y), (x2, _y2) in pairwise(nodes) if x2 > x]

    def choose(low: int, high: int) -> str:
        if low == high:
            return pieces[low]
        middle = (low + high) // 2
        limit = f"{float(limits[middle]):.6f}"
        return f"if(lt({now},{limit}),{choose(low, middle)},{choose(middle + 1, high)})"

    return choose(0, len(pieces) - 1)


def picture_time(ramp: Ramp, start: Fraction, end: Fraction) -> str:
    """Para o ``setpts``: do instante do arquivo (contado do trecho) ao de tela, em segundos."""
    nodes = [(source - start, screen) for source, screen in speed_map(ramp).nodes(start, end)]
    return piecewise(nodes, "(T-STARTT)")


def with_source_time(expression: str, ramp: Ramp, start: Fraction, end: Fraction, now: str) -> str:
    """``expression`` usa ``SOURCE_TIME``; a conta do instante do arquivo é feita uma vez."""
    nodes = [(screen, source) for source, screen in speed_map(ramp).nodes(start, end)]
    return f"(0*st({_SLOT},{piecewise(nodes, now)})+{expression})"


SOURCE_TIME = f"ld({_SLOT})"


def audio_blocks(ramp: Ramp, start: Fraction, duration: Fraction) -> list[Fraction]:
    """Divisas dos blocos em segundos de tela: curtos onde a velocidade muda, um só antes e
    um só depois."""
    times = speed_map(ramp)
    zero = times.to_screen(start)
    first = min(duration, max(Fraction(0), times.to_screen(ramp[0].time) - zero))
    last = max(first, min(duration, times.to_screen(ramp[-1].time) - zero))
    edges = {Fraction(0), first, last, duration}
    if last > first:
        count = max(1, min(MAX_BLOCKS, round((last - first) / BLOCK)))
        edges |= {first + (last - first) * n / count for n in range(count + 1)}
    ordered = sorted(edges)
    # um pedaço curto demais não tem som próprio: junta-se ao vizinho
    kept = [ordered[0]]
    for edge in ordered[1:-1]:
        if edge - kept[-1] >= BLOCK / 2 and duration - edge >= BLOCK / 2:
            kept.append(edge)
    return [*kept, duration]


def audio_chain(
    ramp: Ramp, start: Fraction, duration: Fraction, rate: int, label: str, tempo
) -> str:
    """Do som do arquivo a partir de ``start`` ao som de tela, com a duração exata."""
    edges = audio_blocks(ramp, start, duration)
    count = len(edges) - 1
    half = round(CROSS * rate / 2)
    parts = "".join(f"[{label}p{n}]" for n in range(count))
    chains = [f"asplit={count}{parts}"]
    for n, (begin, finish) in enumerate(pairwise(edges)):
        source = source_after(start, begin, Fraction(1), ramp) - start
        source_end = source_after(start, finish, Fraction(1), ramp) - start
        speed = (source_end - source) / (finish - begin)
        warm = min(WARM_UP, source / speed)
        before, after = (half if n else 0), (half if n < count - 1 else 0)
        length = round(finish * rate) - round(begin * rate) + before + after
        fades = ""
        if before:
            fades += f",afade=t=in:curve=qsin:ns={2 * half}"
        if after:
            fades += f",afade=t=out:curve=qsin:ss={length - 2 * half}:ns={2 * half}"
        chains.append(
            f"[{label}p{n}]"
            f"atrim=start={float(source - warm * speed):.6f}"
            f":end={float(source_end + (CROSS + WARM_UP) * speed):.6f},asetpts=PTS-STARTPTS,"
            f"{tempo(speed)}atrim=start_sample={max(0, round(warm * rate) - before)},"
            f"asetpts=PTS-STARTPTS,apad,atrim=end_sample={length}{fades},"
            f"adelay=delays={round(begin * rate) - before}S:all=1[{label}q{n}]"
        )
    mixed = "".join(f"[{label}q{n}]" for n in range(count))
    if count > 1:
        mixed += f"amix=inputs={count}:normalize=0:dropout_transition=0,"
    return ";\n".join(chains) + ";\n" + mixed
