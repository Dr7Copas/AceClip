"""Peças usadas pelas transições montadas: tempo, força por quadro e marcação de cor."""

from fractions import Fraction

from app.infrastructure.ffmpeg.graph_time import seconds_text

LEVELS = 8  # graus de desfoque ou de separação entre zero e o máximo
FINISH = "setsar=1,format=yuv420p"
UNTAGGED = "setparams=colorspace=unknown:color_primaries=unknown:color_trc=unknown"


def cut(label: str, frames: int) -> str:
    """Troca seca no meio da janela."""
    return f"[{label}a][{label}b]overlay=enable='gte(n,{frames}/2)'"


def eased(progress: str) -> str:
    """Começa e termina devagar (cúbica); 0 → 1."""
    return f"if(lt({progress},0.5),4*pow({progress},3),1-4*pow(1-{progress},3))"


def levels(frames: int, filter_for, peak: int = 2) -> str:
    """Um filtro por grau de força, ligado só nos quadros dele: estes filtros não aceitam
    um valor que mude com o tempo. A força sobe até o meio da janela e desce."""
    groups: dict[int, list[tuple[int, int]]] = {}
    for n in range(frames):
        level = round(min(2 * n / frames, 2 - 2 * n / frames) ** peak * LEVELS)
        if level:
            groups.setdefault(level, []).append((n, n + 1))
    return "".join(
        f"{filter_for(level / LEVELS)}:enable='{windows(spans)}',"
        for level, spans in sorted(groups.items())
    )


def windows(spans: list[tuple[int, int]]) -> str:
    """Condição verdadeira nos quadros [início, fim) de qualquer um dos intervalos."""
    merged: list[list[int]] = []
    for start, end in spans:
        if end <= start:
            continue
        if merged and merged[-1][1] == start:
            merged[-1][1] = end
        else:
            merged.append([start, end])
    return "+".join(f"between(n,{start},{end - 1})" for start, end in merged)


def px(value: float) -> str:
    return f"{max(0.1, value):.3f}"


def clock(frames: int, rate: Fraction) -> str:
    return seconds_text(frames / rate)


def frame_number(rate: Fraction, time: str = "t") -> str:
    """O número do quadro na janela, começando em 0."""
    return f"round({time}*{rate})"


def tag_from(label: str) -> str:
    """Devolve à imagem processada a marcação de cor do original ``[{label}g]``: os planos
    dela trocam os do original. Com marcações diferentes, o FFmpeg converteria as cores de
    um dos dois (e dos clipes vizinhos) sozinho."""
    names = [f"{label}{plane}" for plane in ("Y", "U", "V")]
    # um plano sozinho é "cinza de faixa cheia" para o FFmpeg: sem dizer a faixa dos dois
    # lados, ele converteria os valores
    limited = ";\n".join(f"[{name}f]setparams=range=tv[{name}]" for name in names)
    full, ready = "".join(f"[{n}f]" for n in names), "".join(f"[{n}]" for n in names)
    return (
        f"setparams=range=pc,extractplanes=y+u+v{full};\n{limited};\n"
        f"[{label}g]{ready}mergeplanes=format=yuv420p:"
        "map0s=1:map0p=0:map1s=2:map1p=0:map2s=3:map2p=0"
    )
