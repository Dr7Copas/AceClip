"""Imagens (Etapa 6.6) e vídeos (9.13) por cima: uma entrada para cada, na ordem da lista,
colocados só nos quadros [início, fim) (por número de quadro, sem contas em segundos). Os
textos por cima vão no ASS, com as legendas.

Vídeo que se repete: uma lista ``concat`` com o arquivo várias vezes e a duração exata de cada
volta. Assim cada parte da exportação e cada pedaço do preview entram no ponto certo da volta;
``-stream_loop`` se atrasa quando o som é mais comprido que a imagem."""

import hashlib
from collections.abc import Callable
from fractions import Fraction
from math import ceil

from app.domain.export.plan import OverlayCue, RenderPlan
from app.domain.overlays import Overlay, OverlayBlend, OverlayKind
from app.infrastructure.ffmpeg.graph_time import seconds_text
from app.infrastructure.ffmpeg.transition_graph import FROM_RGB, TO_RGB

MARGIN_RATIO = Fraction(4, 100)  # do lado menor da tela
_EXTRA = Fraction(1)  # segundos lidos além do trecho; os filtros cortam no quadro exato
# os decodificadores comuns de VP8 e VP9 ignoram a transparência
_NUDGE = 1000  # microssegundos
_ALPHA_DECODERS = {"vp8": "libvpx", "vp9": "libvpx-vp9"}
_RGB_CODECS = frozenset({"apng", "gif", "png", "qtrle", "rawvideo", "webp"})


def picture_input(cue: OverlayCue, plan: RenderPlan) -> list[str]:
    """``plan`` é o da parte: os quadros da sobreposição já contam do começo dele."""
    rate = plan.frame_rate.as_fraction()
    if cue.overlay.kind is OverlayKind.VIDEO:
        return _video_input(cue, rate)
    seconds = seconds_text(plan.total_frames / rate + _EXTRA)
    # pattern_type none: um "%" no nome do arquivo não vira sequência de imagens
    return [
        "-protocol_whitelist", "file", "-f", "image2", "-pattern_type", "none",
        "-loop", "1", "-framerate", f"{rate.numerator}/{rate.denominator}",
        "-t", seconds, "-i", str(cue.overlay.image),
    ]  # fmt: skip


def loop_files(plan: RenderPlan) -> dict[str, str]:
    """Listas de repetição que o grafo lê na pasta de trabalho: nome e conteúdo."""
    rate = plan.frame_rate.as_fraction()
    return dict(
        _loop_list(cue, rate)
        for cue in plan.picture_overlays
        if cue.overlay.kind is OverlayKind.VIDEO and cue.overlay.loop
    )


def _video_input(cue: OverlayCue, rate: Fraction) -> list[str]:
    assert cue.media is not None
    decoder = _ALPHA_DECODERS.get(cue.media.info.video.codec_name)
    args = ["-protocol_whitelist", "file"]
    if decoder:
        args += ["-c:v", decoder]
    start = cue.overlay.source_in + (cue.skipped - _lead(cue, rate)) / rate
    path = str(cue.media.path)
    if cue.overlay.loop:
        start %= _period(cue, rate)
        path = _loop_list(cue, rate)[0]
        # seek_timestamp: sem ele, a folga do começo do som AAC (21 ms) atrasaria a imagem
        args += ["-f", "concat", "-safe", "0", "-seek_timestamp", "1"]
    return [*args, "-ss", seconds_text(start), "-t", seconds_text(_length(cue, rate)), "-i", path]


def _lead(cue: OverlayCue, rate: Fraction) -> int:
    """Quadros lidos antes do ponto certo, e descartados depois: se ele cair onde só sobrou som
    no arquivo, existe um último quadro para segurar."""
    return min(cue.skipped, round(rate))


def _length(cue: OverlayCue, rate: Fraction) -> Fraction:
    return (cue.end - cue.start + _lead(cue, rate)) / rate + _EXTRA


def _period(cue: OverlayCue, rate: Fraction) -> Fraction:
    """Uma volta, em quadros inteiros do projeto (o último quadro cobre a sobra): todas as
    voltas são iguais, e as partes concordam sobre o quadro. A folga evita um quadro repetido
    quando o arquivo só arredonda a duração para cima."""
    frames = max(1, ceil(cue.media.info.duration * rate - Fraction(1, 4)))
    return Fraction(round(frames / rate * 1_000_000), 1_000_000)  # como vai escrita na lista


def _loop_list(cue: OverlayCue, rate: Fraction) -> tuple[str, str]:
    period = _period(cue, rate)
    # a primeira volta pode começar no meio, em qualquer ponto
    turns = ceil(_length(cue, rate) / period) + 2
    path = cue.media.path.as_posix().replace("'", r"'\''")
    text = "ffconcat version 1.0\n" + f"file '{path}'\nduration {seconds_text(period)}\n" * turns
    return f"volta_{hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]}.ffconcat", text


def overlay_size(plan: RenderPlan, overlay: Overlay) -> int:
    """Altura da imagem (ou da letra) em pixels."""
    return max(2, round(min(plan.width, plan.height) * overlay.size / 100))


def margin(plan: RenderPlan) -> int:
    return round(min(plan.width, plan.height) * MARGIN_RATIO)


def overlay_chains(
    plan: RenderPlan, source: str, add_picture: Callable[[OverlayCue], int], last: str
) -> tuple[list[str], str]:
    """Cadeias que põem as imagens e os vídeos sobre ``source``; a última sai em ``last``."""
    chains: list[str] = []
    current = source
    cues = plan.picture_overlays
    if any(cue.overlay.kind is OverlayKind.VIDEO for cue in cues):
        # depois de um corte, o ``concat`` arredonda os tempos para um pouco antes do quadro, e
        # o vídeo de cima mostraria o anterior: aqui os tempos voltam a ser quadros exatos
        rate = plan.frame_rate
        chains.append(f"{current}settb={rate.denominator}/{rate.numerator},setpts=N[exato]")
        current = "[exato]"
    for number, cue in enumerate(cues):
        out = last if number == len(cues) - 1 else f"[o{number}]"
        index = add_picture(cue)
        if cue.overlay.kind is OverlayKind.VIDEO:
            chains += _video_chains(plan, cue, index, number, current, out)
        else:
            image = f"[{index}:v]format=rgba,scale=-1:{overlay_size(plan, cue.overlay)}"
            if cue.overlay.opacity < 100:
                image += f",colorchannelmixer=aa={cue.overlay.opacity / 100:.2f}"
            chains.append(f"{image}[i{number}]")
            x, y = _place(plan, cue.overlay, "W", "H", "w", "h")
            chains.append(f"{current}[i{number}]overlay=x={x}:y={y}:{_enable(cue)}{out}")
        current = out
    return chains, current


def _video_chains(
    plan: RenderPlan, cue: OverlayCue, index: int, number: int, source: str, out: str
) -> list[str]:
    overlay, video = cue.overlay, cue.media.info.video
    size = f"{plan.width}:{plan.height}"
    # cores: os números do arquivo valem como estão, como nos clipes; só um arquivo RGB
    # precisa ser convertido, para a mesma matriz do resto
    is_rgb = video.codec_name in _RGB_CODECS
    screen = overlay.blend is OverlayBlend.SCREEN
    if screen:
        matrix = "" if is_rgb else ":in_color_matrix=bt709"
        matrix += ":out_range=pc"
    else:
        matrix = (":out_color_matrix=bt709" if is_rgb else "") + ":out_range=tv"
    if overlay.fill:
        fit = (
            f"scale={size}:force_original_aspect_ratio=increase:force_divisible_by=2{matrix},"
            f"crop={size}"
        )
    else:
        fit = f"scale=-2:{round(overlay_size(plan, overlay) / 2) * 2}{matrix}"
    rate = plan.frame_rate
    lead = _lead(cue, rate.as_fraction())
    hold = (
        f"tpad=stop={lead}:stop_mode=clone,trim=start_frame={lead},setpts=PTS-STARTPTS,"
        if lead
        else ""
    )
    chain = (
        # o milésimo a mais tira do empate os quadros que caem no meio de dois do projeto (60 em
        # 30 por segundo): sem ele, cada parte poderia arredondar para um lado
        f"[{index}:{video.index}]settb=AVTB,setpts=PTS+{_NUDGE},"
        f"fps={rate.numerator}/{rate.denominator}:start_time=0,"
        f"{hold}setpts=PTS+{cue.start},{fit},setsar=1,"
    )
    x, y = ("0", "0") if overlay.fill else _place(plan, overlay, "W", "H", "w", "h")
    level = f"{overlay.opacity / 100:.2f}"
    if not screen:
        chain += "format=yuva420p"
        if overlay.opacity < 100:
            chain += f",colorchannelmixer=aa={level}"
        return [
            f"{chain}[i{number}]",
            f"{source}[i{number}]overlay=x={x}:y={y}:{_enable(cue)}{out}",
        ]
    # Somar a luz: o vídeo vai sobre preto do tamanho da tela (a transparência também vira
    # preto) e a conta é feita em RGB, só nos quadros dele; os outros saem intactos.
    x, y = ("0", "0") if overlay.fill else _place(plan, overlay, "ow", "oh", "iw", "ih")
    return [
        f"{chain}format=gbrap,premultiply=inplace=1,format=gbrp,"
        f"crop='min(iw,{plan.width})':'min(ih,{plan.height})',"
        f"pad={size}:{x}:{y}:black[i{number}]",
        f"{source}split[s{number}a][s{number}b]",
        f"[s{number}b]{TO_RGB}[s{number}c]",
        f"[s{number}c][i{number}]blend=all_mode=screen:all_opacity={level}:{_enable(cue)},"
        f"{FROM_RGB}[s{number}d]",
        f"[s{number}a][s{number}d]overlay={_enable(cue)}{out}",
    ]


def _place(
    plan: RenderPlan, overlay: Overlay, wide: str, tall: str, width: str, height: str
) -> tuple[str, str]:
    m = margin(plan)
    x = (str(m), f"({wide}-{width})/2", f"{wide}-{width}-{m}")[overlay.position.column]
    y = (str(m), f"({tall}-{height})/2", f"{tall}-{height}-{m}")[overlay.position.row]
    return x, y


def _enable(cue: OverlayCue) -> str:
    return f"enable=between(n\\,{cue.start}\\,{cue.end - 1})"
