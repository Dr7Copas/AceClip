"""Transições de movimento da 9.25: a troca acontece no meio, escondida pelo movimento."""

from app.infrastructure.ffmpeg.transition_parts import (
    FINISH,
    clock,
    cut,
    eased,
    frame_number,
    levels,
    px,
)

_CORNERS = ((-1, -1), (1, -1), (-1, 1), (1, 1))


def _looking_at(zoom: str, across: str = "0", down: str = "0") -> str:
    """``perspective`` que aproxima ``zoom`` vezes e desloca (em frações da tela)."""
    corners = []
    for index, (x, y) in enumerate(_CORNERS):
        corners.append(f"x{index}='W/2+W*({across})+({x}*W/2)/({zoom})'")
        corners.append(f"y{index}='H/2+H*({down})+({y}*H/2)/({zoom})'")
    return f"perspective={':'.join(corners)}:sense=source:eval=frame"


def _force(frames: int) -> str:
    """0 no começo, 1 no meio, 0 no fim. O contador do ``perspective`` começa em 1."""
    return f"min(2*(in-1)/{frames},2-2*(in-1)/{frames})"


def _punch(label, direction, frames, rate, size) -> str:
    """O clipe avança depressa, troca no ponto mais perto e o outro recua até o lugar."""
    zoom = f"(1+1.6*pow({_force(frames)},3))"
    blur = levels(frames, lambda force: f"gblur=sigma={px(min(size) * 0.018 * force)}")
    return f"{cut(label, frames)},{_looking_at(zoom)},{blur}{FINISH}"


def _shake(label, direction, frames, rate, size) -> str:
    """A câmera treme cada vez mais, troca de clipe e se acalma. O zoom esconde as bordas."""
    force, seconds = _force(frames), f"((in-1)/({rate}))"
    across = f"0.05*{force}*sin(2*PI*8.3*{seconds}+1)"
    down = f"0.05*{force}*sin(2*PI*10.7*{seconds}+2)"
    blur = levels(frames, lambda level: f"gblur=sigma={px(min(size) * 0.006 * level)}")
    return f"{cut(label, frames)},{_looking_at(f'(1+0.14*{force})', across, down)},{blur}{FINISH}"


def _on_black(label: str, frames: int, across: str, down: str, extra: str = "") -> str:
    """O clipe da vez encolhido no centro de uma tela preta. O preto é feito da própria
    imagem, para ter a mesma marcação de cor."""
    return (
        f"{cut(label, frames)},split[{label}1][{label}2];\n"
        f"[{label}1]drawbox=color=black:t=fill[{label}3];\n"
        f"[{label}2]{extra}scale=w='max(2,trunc(iw*({across})/2)*2)'"
        f":h='max(2,trunc(ih*({down})/2)*2)':eval=frame[{label}4];\n"
        f"[{label}3][{label}4]overlay=x='(W-w)/2':y='(H-h)/2':eval=frame,{FINISH}"
    )


def _flip(label, direction, frames, rate, size) -> str:
    """A tela vira como uma carta e mostra o outro clipe no verso."""
    turn = f"(PI*({eased(f'{frame_number(rate)}/{frames}')}))"
    return _on_black(label, frames, f"abs(cos({turn}))", f"1-0.12*sin({turn})")


def _tv_off(label, direction, frames, rate, size) -> str:
    """A imagem encolhe até virar uma linha e um ponto, como uma TV antiga desligando; o outro
    clipe liga ao contrário."""
    now = f"({frame_number(rate)}/{frames})"
    away = f"(2*min({now},1-{now}))"  # 0 nas pontas, 1 no meio
    glow = levels(frames, lambda force: f"lutyuv=y='min(235,val+{110 * force:.0f})'", peak=3)
    down = f"max(0.008,1-pow({away}/0.72,2))*lte({away},0.72)+0.008*gt({away},0.72)"
    across = f"1-pow(max(0,({away}-0.72)/0.28),0.7)"
    return _on_black(label, frames, across, down, glow)


def _split(label, direction, frames, rate, size) -> str:
    """O clipe que sai se parte ao meio e as metades se afastam."""
    half = size[0] // 4 * 2
    moved = f"pow({frame_number(rate)}/{frames},2)"
    return (
        f"[{label}a]split[{label}1][{label}2];\n"
        f"[{label}1]crop=w={half}:h=ih:x=0:y=0[{label}3];\n"
        f"[{label}2]crop=w={size[0] - half}:h=ih:x={half}:y=0[{label}4];\n"
        f"[{label}b][{label}3]overlay=x='-w*{moved}':eval=frame[{label}5];\n"
        f"[{label}5][{label}4]overlay=x='{half}+w*{moved}':eval=frame,{FINISH}"
    )


def _film_burn(label, direction, frames, rate, size) -> str:
    """Manchas de luz quente crescem até queimar a imagem; o outro clipe aparece por trás."""
    width, height = size
    now = f"({frame_number(rate, 'T')}/{frames})"
    noise = (
        f"(0.5+0.25*sin(5*X/W+2.2*sin(4*Y/H+3*{now})+1)"
        f"+0.25*sin(6*Y/H+2*sin(5*X/W-4*{now})+4*{now}))"
    )
    heat = f"clip(1.5*pow(sin(PI*{now}),1.3)-{noise},0,1)"
    mix = max(1, round(frames * 0.3))
    start = (frames - mix) // 2
    return (
        f"color=c=black:s=96x96:r={rate}:d={clock(frames + 2, rate)},format=rgba,"
        f"geq=r='255':g='255*clip(0.22+0.75*{heat},0,1)':b='255*clip(1.5*{heat}-0.75,0,1)'"
        f":a='255*{heat}',scale={width}:{height}:flags=bicubic[{label}l];\n"
        f"[{label}a][{label}b]xfade=transition=fade:duration={clock(mix, rate)}:"
        f"offset={clock(start, rate)},format=yuv420p[{label}w];\n"
        f"[{label}w][{label}l]overlay,{FINISH}"
    )


MOVES = {
    "punch": _punch,
    "shake": _shake,
    "flip": _flip,
    "tv_off": _tv_off,
    "split": _split,
    "film_burn": _film_burn,
}
