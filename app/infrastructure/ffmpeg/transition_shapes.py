"""Transições por máscara (9.25): o clipe que entra aparece dentro de uma forma que cresce.

Cada forma é um campo: para cada ponto, de 0 a 1, a altura da transição em que ele troca de
clipe. A conta por pixel é feita numa máscara pequena, ampliada e só então recortada em borda
nítida.
"""

from math import hypot

from app.infrastructure.ffmpeg.transition_parts import (
    FINISH,
    UNTAGGED,
    clock,
    frame_number,
    tag_from,
)

_SHORT = 180  # menor lado da máscara
_SHARPEN = 3  # a borda ampliada volta a ficar nítida
# posição a partir do centro, em unidades do menor lado. Nos planos de cor, ``X`` e ``W`` são os
# deles (metade), e ``SW`` traz de volta à medida da imagem.
_X = f"((X-W/2)/SW/{_SHORT})"
_Y = f"((Y-H/2)/SH/{_SHORT})"
_R = f"hypot({_X},{_Y})"


def _masked(field, softness: float = 0.012):
    """``field(meia largura, meia altura, direção, instante)`` → expressão do campo."""

    def body(label, direction, frames, rate, size) -> str:
        width, height = size
        short = min(size)
        small = [max(2, round(side * _SHORT / short / 2) * 2) for side in size]
        now = f"({frame_number(rate, 'T')}/{frames})"
        half = [side / _SHORT / 2 for side in small]
        gain = 128 / softness
        level = f"{now}*{1 + 2 * softness:.4f}-{softness:.4f}-({field(*half, direction, now)})"
        value = f"clip(128+{gain / _SHARPEN:.2f}*({level}),0,255)"
        edge = f"'clip((val-128)*{_SHARPEN}+128,0,255)'"
        return (
            f"color=c=black:s={small[0]}x{small[1]}:r={rate}:d={clock(frames + 2, rate)},"
            f"format=yuv420p,geq=lum='{value}':cb='{value}':cr='{value}',"
            f"scale={width}:{height}:flags=bilinear,lutyuv=y={edge}:u={edge}:v={edge}[{label}m];\n"
            # empilhar põe os dois clipes na mesma marcação de cor; sem marcação, a máscara
            # não é convertida por engano
            f"[{label}a][{label}b]vstack,split[{label}p][{label}q];\n"
            f"[{label}p]crop=iw:ih/2:0:0[{label}g];\n"
            f"[{label}q]{UNTAGGED},split[{label}c][{label}d];\n"
            f"[{label}c]crop=iw:ih/2:0:0[{label}e];\n[{label}d]crop=iw:ih/2:0:ih/2[{label}f];\n"
            f"[{label}e][{label}f][{label}m]maskedmerge,{tag_from(label)},{FINISH}"
        )

    return body


def _diamond(wide, tall, direction, now) -> str:
    return f"(abs({_X})+abs({_Y}))/{wide + tall:.5f}"


def _heart(wide, tall, direction, now) -> str:
    """Um quadrado de ponta e dois círculos que passam pelo centro."""
    square, lean = f"(abs({_X})+abs({_Y}))", f"(abs({_X})-{_Y})"
    circle = f"({_X}*{_X}+{_Y}*{_Y})/max({lean},0.0001)"
    return f"if(gt({lean},0),min({square},{circle}),{square})/{wide + tall:.5f}"


def _star(wide, tall, direction, now) -> str:
    """Cinco pontas; as reentrâncias ficam a 45% da ponta."""
    fifth = "(2*PI/5)"
    turned = f"abs(mod(atan2({_X},-{_Y})+2*PI+{fifth}/2,{fifth})-{fifth}/2)"
    return f"{_R}*(cos({turned})+2.404*sin({turned}))/{hypot(wide, tall) / 0.45:.5f}"


def _checker(wide, tall, direction, now) -> str:
    """Metade das casas cresce primeiro; a outra metade, depois."""
    column, row = f"floor({_X}/0.2+100)", f"floor({_Y}/0.2+100)"
    inside = f"2*max(abs({_X}/0.2+100-{column}-0.5),abs({_Y}/0.2+100-{row}-0.5))"
    return f"0.5*mod({column}+{row},2)+0.5*{inside}"


def _dots(wide, tall, direction, now) -> str:
    """Bolinhas que crescem, começando pela esquerda."""
    across, down = (f"({v}/0.14+100-floor({v}/0.14+100)-0.5)" for v in (_X, _Y))
    return f"0.55*(0.5+{_X}/{2 * wide:.5f})+0.45*hypot({across},{down})/0.7072"


def _spiral(wide, tall, direction, now) -> str:
    far = hypot(wide, tall)
    arm = f"mod(atan2({_Y},{_X})/(2*PI)+1+3*{_R},1)"
    return f"0.35*{arm}+0.65*{_R}/{far:.5f}"


def _liquid(wide, tall, direction, now) -> str:
    """Uma frente de ondas que escorre na direção escolhida."""
    sideways = direction in ("left", "right")
    along, across, half = (_X, _Y, wide) if sideways else (_Y, _X, tall)
    place = f"(0.5+{along}/{2 * half:.5f})"
    if direction in ("left", "up"):
        place = f"(1-{place})"
    waves = (
        f"0.075*sin(7*{across}+5*{now})+0.045*sin(15*{across}-9*{now}+1)"
        f"+0.02*sin(29*{across}+12*{now}+2)"
    )
    return f"0.14+0.72*{place}+{waves}"


def _ink(wide, tall, direction, now) -> str:
    """Manchas que se espalham do centro para fora."""
    blots = (
        f"sin(6*{_X}+2.2*sin(5*{_Y}+1))+sin(7*{_Y}+2*sin(6*{_X}+2))+0.5*sin(17*{_X}+3*sin(13*{_Y}))"
    )
    return f"0.21+0.084*({blots})+0.58*{_R}/{hypot(wide, tall):.5f}"


SHAPES = {
    "diamond": _masked(_diamond),
    "heart": _masked(_heart),
    "star": _masked(_star),
    "checker": _masked(_checker, 0.03),
    "dots": _masked(_dots, 0.03),
    "spiral": _masked(_spiral, 0.02),
    "liquid": _masked(_liquid),
    "ink": _masked(_ink, 0.04),
}
