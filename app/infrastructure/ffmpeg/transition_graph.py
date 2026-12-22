"""Desenho das transições: dos quadros ``[a]`` (clipe que sai) e ``[b]`` (que entra), com o
mesmo tamanho e a mesma contagem, para ``frames`` quadros misturados.

As simples são do ``xfade``. As da 9.11 são montadas com filtros comuns, sem expressão por
pixel (que custa cerca de 15 vezes mais). Regras das montadas:
- o primeiro quadro é o clipe que sai, intacto: nada pula quando a janela começa;
- toda medida é uma fração do tamanho da tela: o preview pequeno e a exportação são iguais;
- o número do quadro sai do tempo (``_frame``): o ``n`` dos filtros começa em 0 no
  ``enable`` e em 1 nas posições, e misturar os dois erra a troca por um quadro;
- nada é sorteado: os números do glitch são fixos, e repetir dá o mesmo resultado.
"""

from fractions import Fraction
from itertools import pairwise

from app.domain.export.plan import RenderError
from app.infrastructure.ffmpeg.graph_time import seconds_text

# nomes do ``xfade`` conferidos no FFmpeg 9.1 (``ffmpeg -h filter=xfade``)
_XFADE = {
    "fade": "fade",
    "fade_black": "fadeblack",
    "flash": "fadewhite",
    "zoom": "zoomin",
    "pixelate": "pixelize",
    "circle": "circleopen",
    "blur": "hblur",
}
_XFADE_DIRECTIONAL = {"wipe": "wipe", "slide": "slide"}
_LEVELS = 8  # graus de desfoque ou de separação entre zero e o máximo
_FINISH = "setsar=1,format=yuv420p"

# glitch: por passo, se já é o clipe que entra, e o topo e o desvio de cada faixa (em % da
# altura e da largura). O primeiro passo é quase nada e o do meio é o mais forte.
_GLITCH_BANDS = (22, 9, 14)  # altura de cada faixa, %
_GLITCH_STEPS = (
    (0, 1, ((62, 2), (12, -1), (35, 1))),
    (0, 3, ((8, -7), (70, 9), (44, -4))),
    (1, 5, ((51, 12), (20, -15), (80, 8))),
    (0, 6, ((30, -16), (5, 11), (66, -12))),
    (1, 6, ((70, 14), (40, -18), (15, 10))),
    (1, 3, ((18, -8), (84, 7), (55, 5))),
    (1, 1, ((40, 2), (64, -2), (3, 1))),
)


def transition_chain(
    kind: str,
    direction: str,
    frames: int,
    rate: Fraction,
    size: tuple[int, int],
    label: str,
) -> str:
    """Do par ``[{label}a][{label}b]`` para ``[{label}]``."""
    own = _OWN.get(kind)
    if own is not None:
        body = own(label, direction, frames, rate, size)
    else:
        name = _xfade_name(kind, direction)
        body = (
            f"[{label}a][{label}b]xfade=transition={name}:duration={_time(frames, rate)}:offset=0"
        )
    return f"{body},trim=end_frame={frames},setpts=PTS-STARTPTS[{label}]"


def _xfade_name(kind: str, direction: str) -> str:
    # "wipeleft" move para a esquerda (o novo entra pela direita)
    if kind in _XFADE_DIRECTIONAL:
        return f"{_XFADE_DIRECTIONAL[kind]}{direction}"
    try:
        return _XFADE[kind]
    except KeyError:
        raise RenderError(f"Transição desconhecida: {kind}") from None


def _whip(label, direction, frames, rate, size) -> str:
    """Chicote: os dois clipes passam lado a lado, acelerando e freando, com o borrão na
    direção do movimento."""
    width, height = size
    moved = _eased(f"{_frame(rate)}/{frames}")
    sideways = direction in ("left", "right")
    axis, full = ("x", "W") if sideways else ("y", "H")
    sign = "-" if direction in ("left", "up") else ""
    other = "" if sign else "-"
    length = width if sideways else height
    blur = _levels(
        frames,
        lambda force: (
            f"gblur=sigma={_px(length * 0.045 * force)}:sigmaV=0"
            if sideways
            else f"gblur=sigma=0:sigmaV={_px(length * 0.045 * force)}"
        ),
    )
    return (
        f"[{label}a]split[{label}1][{label}2];\n"
        f"[{label}1][{label}2]overlay={axis}='{sign}{full}*({moved})':eval=frame[{label}3];\n"
        f"[{label}3][{label}b]overlay={axis}='{other}{full}*(1-({moved}))':eval=frame,"
        f"{blur}{_FINISH}"
    )


def _spin(label, direction, frames, rate, size) -> str:
    """Giro de um quarto de volta em cada clipe, com o zoom que esconde os cantos."""
    width, height = size
    # ``perspective`` só tem o contador, e ele começa em 1
    turn = f"(PI*({_eased(f'(in-1)/{frames}')}))"
    angle = f"if(lt(in-1,{frames}/2),{turn},{turn}-PI)"
    if direction in ("right", "down"):
        angle = f"(-({angle}))"
    ratio = max(width, height) / min(width, height)
    zoom = f"(abs(cos({angle}))+{ratio:.6f}*abs(sin({angle})))"
    corners = []
    for index, (x, y) in enumerate(((-1, -1), (1, -1), (-1, 1), (1, 1))):
        across, down = f"({x}*W/2)", f"({y}*H/2)"
        corners.append(f"x{index}='W/2+({across}*cos({angle})-{down}*sin({angle}))/{zoom}'")
        corners.append(f"y{index}='H/2+({across}*sin({angle})+{down}*cos({angle}))/{zoom}'")
    blur = _levels(frames, lambda force: f"gblur=sigma={_px(min(size) * 0.02 * force)}")
    return (
        f"{_cut(label, frames)},"
        f"perspective={':'.join(corners)}:sense=source:eval=frame,{blur}{_FINISH}"
    )


def _glitch(label, direction, frames, rate, size) -> str:
    """Falha digital: os clipes se alternam, com faixas deslocadas e cores separadas."""
    width, height = size
    count = len(_GLITCH_STEPS)
    # do quadro 1 em diante: o quadro 0 fica intacto
    edges = [1 + round(i * (frames - 1) / count) for i in range(count + 1)]
    spans = [(a, b) for a, b in pairwise(edges)]

    def pick(values, rest="0") -> str:
        text = rest
        for (start, end), value in reversed(list(zip(spans, values, strict=True))):
            if end > start:
                text = f"if(between({_frame(rate)},{start},{end - 1}),{value},{text})"
        return text

    entering = _windows([span for span, step in zip(spans, _GLITCH_STEPS, strict=True) if step[0]])
    base = f"[{label}a][{label}b]overlay=enable='{entering or 0}'"
    names = [f"{label}{index}" for index in range(len(_GLITCH_BANDS) + 1)]
    lines = [f"{base},split={len(names)}" + "".join(f"[{name}]" for name in names)]
    below = names[0]
    for index, band in enumerate(_GLITCH_BANDS):
        tall = max(2, round(height * band / 100 / 2) * 2)
        tops = pick([round(height * step[2][index][0] / 200) * 2 for step in _GLITCH_STEPS])
        moves = pick([round(width * step[2][index][1] / 200) * 2 for step in _GLITCH_STEPS])
        name = names[index + 1]
        lines.append(f"[{name}]crop=w=iw:h={tall}:x=0:y='{tops}'[{name}c]")
        lines.append(f"[{below}][{name}c]overlay=x='{moves}':y='{tops}':eval=frame[{name}o]")
        below = f"{name}o"
    shifts = ""
    for force in sorted({step[1] for step in _GLITCH_STEPS}):
        when = _windows(
            [s for s, step in zip(spans, _GLITCH_STEPS, strict=True) if step[1] == force]
        )
        if when:
            shifts += _split_colors(width * force * 0.0025, when) + ","
    lines.append(_in_rgb(f"[{below}]", shifts, _windows(spans), label))
    return ";\n".join(lines)


def _rgb_split(label, direction, frames, rate, size) -> str:
    """As cores se afastam, os clipes trocam no meio e as cores se juntam."""
    mix = max(1, round(frames * 0.4))
    start = (frames - mix) // 2
    shifts = _levels(
        frames, lambda force: _split_colors(size[0] * 0.03 * force).rstrip(","), peak=1
    )
    return (
        f"[{label}a][{label}b]xfade=transition=fade:duration={_time(mix, rate)}:"
        f"offset={_time(start, rate)},format=yuv420p[{label}m];\n"
        + _in_rgb(f"[{label}m]", shifts, f"between(n,1,{frames})", label)
    )


def _light(label, direction, frames, rate, size) -> str:
    """Uma faixa de luz atravessa a tela e troca o clipe por trás dela."""
    width, height = size
    sideways = direction in ("left", "right")
    length = width if sideways else height
    band = max(4, round(length * 0.45) * 2)  # começa e termina fora da tela
    whole = length + band
    lead = Fraction(band, 2 * whole) * frames / rate
    sweep = Fraction(length, whole) * frames / rate
    place = f"({_frame(rate)}/{frames})*{whole}-{band}"
    if direction in ("left", "up"):
        place = f"{length}-({_frame(rate)}/{frames})*{whole}"
    across, shape = ("x", f"{band}:{height}") if sideways else ("y", f"{width}:{band}")
    small, axis = ("256x2", "X/W") if sideways else ("2x256", "Y/H")
    seconds = _time(frames + 2, rate)
    return (
        f"color=c=0xFFF1D6:s={small}:r={rate}:d={seconds},format=rgba,"
        f"geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='255*pow(sin(PI*{axis}),4)',"
        f"scale={shape}:flags=bicubic[{label}l];\n"
        f"[{label}a][{label}b]xfade=transition=wipe{direction}:"
        f"duration={seconds_text(sweep)}:offset={seconds_text(lead)},format=yuv420p[{label}w];\n"
        f"[{label}w][{label}l]overlay={across}='{place}':eval=frame,{_FINISH}"
    )


def _distort(label, direction, frames, rate, size) -> str:
    """A imagem ondula como água enquanto um clipe vira o outro."""
    width, height = size
    # em pixels; o mapa de 8 bits vai a 127, o que cabe até em 4K
    reach = min(127.0, max(size) * 0.033)
    now = f"({_frame(rate, 'T')}/{frames})"
    force = f"pow(sin(PI*{now}),2)"
    seconds = _time(frames + 2, rate)
    maps = []
    for name, wave in (
        ("x", f"sin(2*PI*(3*Y/H+2*{now}))*cos(2*PI*X/W)"),
        ("y", f"sin(2*PI*(2.5*X/W+1.5*{now}))"),
    ):
        value = f"128+{reach:.3f}*{force}*{wave}"
        maps.append(
            f"color=c=black:s=128x72:r={rate}:d={seconds},format=yuv444p,"
            f"geq=lum='{value}':cb='{value}':cr='{value}',"
            f"scale={width}:{height}:flags=bicubic[{label}{name}]"
        )
    mix = max(1, round(frames * 0.5))
    start = (frames - mix) // 2
    return (
        ";\n".join(maps) + f";\n[{label}a][{label}b]xfade=transition=fade:"
        f"duration={_time(mix, rate)}:offset={_time(start, rate)},format=yuv420p,"
        f"split[{label}g][{label}m];\n[{label}m]{_UNTAGGED},format=yuv444p[{label}n];\n"
        f"[{label}n][{label}x][{label}y]displace=edge=mirror,format=yuv420p,"
        f"{_tag_from(label)},{_FINISH}"
    )


# A mesma matriz na ida e na volta: sem isso, um vídeo bt709 volta como bt601 e muda de cor.
_TO_RGB = "scale=in_color_matrix=bt709:in_range=tv:out_range=pc,format=gbrp"
_FROM_RGB = "scale=out_color_matrix=bt709:in_range=pc:out_range=tv,format=yuv420p"


_UNTAGGED = "setparams=colorspace=unknown:color_primaries=unknown:color_trc=unknown"


def _in_rgb(source: str, filters: str, when: str, label: str) -> str:
    """Os filtros em RGB, postos por cima do original só nos quadros ``when``: os outros
    saem intactos."""
    return (
        f"{source}split=3[{label}k][{label}g][{label}r];\n"
        f"[{label}r]{_TO_RGB},{filters}{_FROM_RGB},{_tag_from(label)}[{label}s];\n"
        f"[{label}k][{label}s]overlay=enable='{when or 0}',{_FINISH}"
    )


def _tag_from(label: str) -> str:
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


_OWN = {
    "whip": _whip,
    "spin": _spin,
    "glitch": _glitch,
    "rgb_split": _rgb_split,
    "light": _light,
    "distort": _distort,
}


def _cut(label: str, frames: int) -> str:
    """Troca seca no meio da janela."""
    return f"[{label}a][{label}b]overlay=enable='gte(n,{frames}/2)'"


def _eased(progress: str) -> str:
    """Começa e termina devagar (cúbica); 0 → 1."""
    return f"if(lt({progress},0.5),4*pow({progress},3),1-4*pow(1-{progress},3))"


def _levels(frames: int, filter_for, peak: int = 2) -> str:
    """Um filtro por grau de força, ligado só nos quadros dele: estes filtros não aceitam
    um valor que mude com o tempo. A força sobe até o meio da janela e desce."""
    groups: dict[int, list[tuple[int, int]]] = {}
    for n in range(frames):
        level = round(min(2 * n / frames, 2 - 2 * n / frames) ** peak * _LEVELS)
        if level:
            groups.setdefault(level, []).append((n, n + 1))
    return "".join(
        f"{filter_for(level / _LEVELS)}:enable='{_windows(spans)}',"
        for level, spans in sorted(groups.items())
    )


def _windows(spans: list[tuple[int, int]]) -> str:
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


def _split_colors(pixels: float, when: str | None = None) -> str:
    shift = min(255, max(1, round(pixels)))
    enable = "" if when is None else f":enable='{when}'"
    return f"rgbashift=rh=-{shift}:bh={shift}{enable}"


def _px(value: float) -> str:
    return f"{max(0.1, value):.3f}"


def _time(frames: int, rate: Fraction) -> str:
    return seconds_text(frames / rate)


def _frame(rate: Fraction, time: str = "t") -> str:
    """O número do quadro na janela, começando em 0."""
    return f"round({time}*{rate})"
