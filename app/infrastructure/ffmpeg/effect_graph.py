"""Desenho dos efeitos de um clipe (Etapa 9.13): pedaços de cadeia do FFmpeg que entram no
meio do vídeo de um trecho e terminam em vírgula.

Regras:
- a tabela de cores fica junto da cor, antes das bordas (as barras pretas continuam pretas);
  os outros valem na tela já enquadrada, na ordem da lista, antes do fade;
- força 0 é a imagem original, intacta (``enable``): um efeito num pedaço do clipe são
  keyframes de 0 em volta;
- o ritmo é contado no tempo do arquivo dividido pela velocidade: dividir o clipe, ou fazer o
  preview em pedaços, não faz o movimento pular;
- toda medida é uma fração da tela, e nada é sorteado a cada vez (o grão da VHS tem semente
  fixa, mas recomeça a cada parte);
- nada de expressão por pixel no tamanho da tela (custa mais de 10 vezes o resto)."""

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from app.domain.timeline.effects import ClipEffect, EffectKind
from app.infrastructure.ffmpeg.transition_graph import FROM_RGB, TO_RGB

_LEVELS = 12  # graus de desfoque quando a força muda
_SPLIT_LEVELS = 4  # graus de separação das cores no glitch
_BANDS = (0.10, 0.05, 0.16)  # altura das faixas do glitch
_OFF = 0.005  # menos que isso é zero (resto de arredondamento do tempo)
_READY = "format=yuv420p,setsar=1,"


@dataclass(frozen=True)
class EffectScene:
    """O que um efeito precisa saber do trecho em que está."""

    size: tuple[int, int]
    rate: Fraction
    seconds: str  # duração do trecho, com sobra
    label: str  # começo dos nomes, único no grafo
    phase_start: Fraction  # segundos na tela desde o começo do arquivo
    amount: Callable[[ClipEffect, str], str]  # força (0 a 100) no instante dado

    def phase(self, effect: ClipEffect, time: str) -> str:
        """Tempo do movimento, já com a velocidade do efeito."""
        return f"(({float(self.phase_start):.9f}+{time})*{effect.speed / 100:.2f})"

    def force(self, effect: ClipEffect, time: str = "t") -> str:
        """0 a 1."""
        return f"(({self.amount(effect, time)})/100)"


def lut_name(path: Path) -> str:
    """Nome na pasta de trabalho (o caminho do usuário precisaria de escapes frágeis)."""
    return f"lut_{hashlib.sha256(str(path).encode('utf-8')).hexdigest()[:16]}.cube"


def lut_chain(effects: tuple[ClipEffect, ...], scene: EffectScene) -> str:
    effect = next((e for e in effects if e.kind is EffectKind.LUT), None)
    if effect is None:
        return ""
    treated = f"{TO_RGB},lut3d=file={lut_name(effect.file)},{FROM_RGB}"
    return f"scale=out_range=tv,{_READY}{_mixed(effect, scene, f'{scene.label}t', treated)}"


def canvas_chain(effects: tuple[ClipEffect, ...], scene: EffectScene) -> str:
    chosen = [effect for effect in effects if effect.kind in _DRAW]
    if not chosen:
        return ""
    return _READY + "".join(
        _DRAW[effect.kind](effect, scene, f"{scene.label}{number}")
        for number, effect in enumerate(chosen)
    )


def _mixed(effect: ClipEffect, scene: EffectScene, name: str, treated: str) -> str:
    """O original e o tratado misturados pela força: uma máscara lisa, do tamanho da imagem."""
    if not effect.amount.animated and effect.amount.base == 100:
        return f"{treated},"
    force = scene.force(effect)
    return (
        f"split=3[{name}a][{name}b][{name}m];\n"
        f"[{name}b]{treated}[{name}c];\n"
        f"[{name}m]format=gray,eq=contrast=0:brightness='{force}-0.5':eval=frame[{name}g];\n"
        f"[{name}c][{name}g]alphamerge[{name}d];\n"
        f"[{name}a][{name}d]overlay=enable='gt({force},{_OFF})',{_READY}"
    )


def _shake(effect: ClipEffect, scene: EffectScene, name: str) -> str:
    """Câmera na mão: deslocamento e um giro pequeno, com o zoom que esconde as bordas."""
    width, height = scene.size
    time = f"((in-1)/{_number(scene.rate)})"  # ``perspective`` só tem o contador, a partir de 1
    phase = f"(2*PI*{scene.phase(effect, time)})"
    ratio = max(width, height) / min(width, height)
    reach, turn = 0.025, 0.010  # do lado menor; radianos
    shrink = 2 * reach + turn * ratio
    # ld(0) = força, ld(1) = tempo; ld(2..4) = deslocamentos e giro
    setup = (
        f"st(0,{scene.force(effect, time)});st(1,{phase});"
        f"st(2,ld(0)*{min(scene.size) * reach:.3f}"
        "*(0.6*sin(2.9*ld(1))+0.4*sin(5.3*ld(1)+1.3)));"
        f"st(3,ld(0)*{min(scene.size) * reach:.3f}"
        "*(0.6*sin(3.7*ld(1)+0.7)+0.4*sin(6.1*ld(1)+2.1)));"
        f"st(4,ld(0)*{turn}*sin(2.3*ld(1)+0.4));st(5,1-ld(0)*{shrink:.6f});"
    )
    corners = []
    for index, (x, y) in enumerate(((-1, -1), (1, -1), (-1, 1), (1, 1))):
        across, down = f"({x}*W/2*ld(5))", f"({y}*H/2*ld(5))"
        corners.append(f"x{index}='{setup}W/2+ld(2)+{across}*cos(ld(4))-{down}*sin(ld(4))'")
        corners.append(f"y{index}='{setup}H/2+ld(3)+{across}*sin(ld(4))+{down}*cos(ld(4))'")
    return (
        f"perspective={':'.join(corners)}:sense=source:eval=frame:"
        f"enable='gt({scene.force(effect)},{_OFF})',"
    )


def _glitch(effect: ClipEffect, scene: EffectScene, name: str) -> str:
    """Falha digital em rajadas: faixas deslocadas e cores separadas."""
    width, height = scene.size
    force = scene.force(effect)
    # passo do movimento; a folga evita que o arredondamento do tempo mude a troca
    step = f"floor({scene.phase(effect, 't')}*9+0.01)"

    def chance(seed: float) -> str:
        """0 a 1, sempre o mesmo para o mesmo passo."""
        return f"mod(abs(sin({step}*12.9898+{seed * 78.233:.3f})*43758.5453),1)"

    # rajadas: só parte de cada segundo, e nem todo passo dentro dela
    active = f"lt(mod({step},9),5)*lt({chance(1)},0.75)*gt({force},{_OFF})"
    parts = [f"{name}{index}" for index in range(len(_BANDS) + 1)]
    lines = [f"split={len(parts)}" + "".join(f"[{part}]" for part in parts)]
    below = parts[0]
    for index, band in enumerate(_BANDS):
        tall = max(2, round(height * band / 2) * 2)
        top = f"2*floor({chance(index + 2)}*{(height - tall) // 2})"
        move = f"2*round(({chance(index + 12)}-0.5)*{width * 0.2:.2f}*{force})"
        part = parts[index + 1]
        lines.append(f"[{part}]crop=w=iw:h={tall}:x=0:y='{top}'[{part}c]")
        lines.append(
            f"[{below}][{part}c]overlay=x='{move}':y='{top}':eval=frame:enable='{active}'[{part}o]"
        )
        below = f"{part}o"
    shifts = []
    level = f"ceil((0.35+0.65*{chance(30)})*{force}*{_SPLIT_LEVELS})"
    for number in range(1, _SPLIT_LEVELS + 1):
        pixels = max(1, round(width * 0.014 * number / _SPLIT_LEVELS))
        shifts.append(
            f"chromashift=cbh={pixels}:crh={-pixels}:enable='{active}*eq({level},{number})'"
        )
    return ";\n".join(lines) + f";\n[{below}]" + ",".join(shifts) + f",{_READY}"


def _vhs(effect: ClipEffect, scene: EffectScene, name: str) -> str:
    """Fita: cores lavadas e fora do lugar, imagem macia, linhas, grão e uma faixa de
    rastreio que desce pela tela."""
    width, height = scene.size
    line = max(1, round(height / 480))
    tall = max(2, round(height * 0.07 / 2) * 2)
    shift = max(1, round(width * 0.005))
    lines = f"{name}l"
    phase = scene.phase(effect, "t")
    top = f"2*floor((mod({phase}*0.16,1.3)-0.1)*{height / 2:.1f})"
    sway = f"2*round({width * 0.006:.2f}*(1+sin(2*PI*{phase}*3.1)))"
    inside = f"between({top},0,{height - tall})"
    treated = (
        "eq=saturation=0.72:contrast=0.94:brightness=0.02,"
        f"gblur=sigma={width * 0.0007:.3f}:sigmaV=0.01:planes=1,"
        f"gblur=sigma={width * 0.003:.3f}:sigmaV=0.01:planes=6,"
        f"chromashift=cbh={shift}:crh={-shift},"
        f"split[{name}x][{name}y];\n"
        f"[{name}y]crop=w=iw:h={tall}:x=0:y='max(0,min({height - tall},{top}))',"
        f"eq=brightness=0.07:contrast=1.1[{name}z];\n"
        f"[{name}x][{name}z]overlay=x='{sway}':y='{top}':eval=frame:enable='{inside}'[{name}w];\n"
        f"color=c=black:s=2x{height}:r={scene.rate},trim=end_frame=1,format=rgba,"
        f"geq=r=0:g=0:b=0:a='if(mod(floor(Y/{line}),2),58,0)',"
        f"scale={width}:{height}:flags=neighbor[{lines}];\n"
        f"[{name}w][{lines}]overlay,noise=c0s=16:c0f=t:c0_seed=7,format=yuv420p"
    )
    return _mixed(effect, scene, f"{name}m", treated)


def _blur(effect: ClipEffect, scene: EffectScene, name: str) -> str:
    strongest = min(scene.size) * 0.03
    if not effect.amount.animated:
        return f"gblur=sigma={strongest * effect.amount.base / 100:.3f},"
    level = f"ceil({scene.force(effect)}*{_LEVELS}-0.0001)"
    return "".join(
        f"gblur=sigma={strongest * number / _LEVELS:.3f}:enable='eq({level},{number})',"
        for number in range(1, _LEVELS + 1)
    )


def _vignette(effect: ClipEffect, scene: EffectScene, name: str) -> str:
    """Cantos escuros: uma máscara pequena, ampliada (o filtro pronto custa 6 vezes mais)."""
    width, height = scene.size
    tall = max(2, round(256 * height / width / 2) * 2)
    animated = effect.amount.animated
    force = scene.force(effect, "T") if animated else f"{effect.amount.base / 100}"
    length = f":d={scene.seconds}" if animated else ",trim=end_frame=1"
    away = "min(1,1.4142*hypot((X+0.5)/W-0.5,(Y+0.5)/H-0.5))"
    return (
        f"null[{name}a];\n"
        f"color=c=black:s=256x{tall}:r={scene.rate}{length},format=rgba,"
        f"geq=r=0:g=0:b=0:a='242*{force}*pow({away},2.2)',"
        f"scale={width}:{height}:flags=bicubic[{name}v];\n"
        f"[{name}a][{name}v]overlay=enable='gt({scene.force(effect)},{_OFF})',{_READY}"
    )


_DRAW = {
    EffectKind.SHAKE: _shake,
    EffectKind.GLITCH: _glitch,
    EffectKind.VHS: _vhs,
    EffectKind.BLUR: _blur,
    EffectKind.VIGNETTE: _vignette,
}


def _number(rate: Fraction) -> str:
    return f"({rate.numerator}/{rate.denominator})" if rate.denominator != 1 else str(rate)
