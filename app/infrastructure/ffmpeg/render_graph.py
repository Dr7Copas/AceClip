"""Grafo de filtros e argumentos do FFmpeg para um plano de exportação (sem rodar nada).

Cada trecho vira uma entrada com busca precisa; quem divide em partes e roda é
``render.py`` com ``render_parts.py``.
"""

from collections.abc import Callable
from fractions import Fraction
from itertools import pairwise
from pathlib import Path

from app.domain.export.plan import (
    AudioPiece,
    OverlayCue,
    RenderPlan,
    TransitionSegment,
    VideoSegment,
)
from app.domain.timeline.adjustments import AnimatedValue, Interpolation
from app.domain.timeline.effects import ClipEffect
from app.domain.timeline.speed import screen_between
from app.infrastructure.ffmpeg.backdrop_graph import blurred_chain
from app.infrastructure.ffmpeg.effect_graph import EffectScene, canvas_chain, lut_chain
from app.infrastructure.ffmpeg.encoders import PROCESSOR, VideoEncoder
from app.infrastructure.ffmpeg.graph_time import seconds_text as _seconds
from app.infrastructure.ffmpeg.overlay_graph import overlay_chains, picture_input
from app.infrastructure.ffmpeg.photos import (
    DEFAULT_MATRIX,
    has_photos,
    is_photo,
    photo_chain,
    photo_input,
)
from app.infrastructure.ffmpeg.ramp_graph import (
    LEAD_IN,
    SOURCE_TIME,
    audio_chain,
    picture_time,
    tempo_early,
    with_source_time,
)
from app.infrastructure.ffmpeg.render_parts import overlapping
from app.infrastructure.ffmpeg.stack_graph import stack_chain
from app.infrastructure.ffmpeg.transition_graph import transition_chain

AUDIO_RATE = 48_000
VOLUME_BLOCK = 240  # amostras
LIMIT = 0.97  # pico máximo da mistura (limitador), quando ela pode passar do original
AUDIO_BITRATE = "192k"
_SEEK_MARGIN = Fraction(1)  # lê um pouco além do trecho; os filtros cortam no quadro exato
# Nomes relativos à pasta de trabalho (o FFmpeg roda nela): um caminho do Windows, com
# "C:", precisaria de escapes frágeis dentro do grafo.
CAPTIONS_FILE = "legendas.ass"
FONTS_FOLDER = "fontes"


def build_graph(plan: RenderPlan, matrix: str | None = None) -> tuple[list[list[str]], str, bool]:
    """Devolve (argumentos de cada entrada, texto do grafo, se há áudio).

    ``matrix``: num projeto com fotos, a matriz de cor das fotos (``MatrixReader``),
    a mesma em todas as partes; sem fotos, ``None``."""
    if matrix is None and has_photos(plan):
        matrix = DEFAULT_MATRIX
    inputs: list[list[str]] = []
    chains: list[str] = []
    rate = f"{plan.frame_rate.numerator}/{plan.frame_rate.denominator}"

    def add_input(
        piece_path: Path, start: Fraction, duration: Fraction, photo: str | None = None
    ) -> int:
        if photo is not None:  # codec de uma foto: um quadro só, sem instante a buscar
            inputs.append(photo_input(piece_path, photo))
            return len(inputs) - 1
        seek, length = _seconds(start), _seconds(duration + _SEEK_MARGIN)
        inputs.append(
            ["-protocol_whitelist", "file", "-ss", seek, "-t", length, "-i", str(piece_path)]
        )
        return len(inputs) - 1

    video_labels = []
    for number, segment in enumerate(plan.video):
        label = f"v{number}"
        if isinstance(segment, TransitionSegment):
            for side, piece in (("a", segment.left), ("b", segment.right)):
                chains.append(
                    _video_chain(plan, piece, rate, add_input, matrix) + f"[{label}{side}]"
                )
            chains.append(
                transition_chain(
                    segment.kind,
                    segment.direction,
                    segment.frames,
                    plan.frame_rate.as_fraction(),
                    (plan.width, plan.height),
                    label,
                )
            )
        else:
            chains.append(_video_chain(plan, segment, rate, add_input, matrix) + f"[{label}]")
        video_labels.append(f"[{label}]")
    layered = plan.burns_text or plan.picture_overlays
    joined = "[base]" if layered else "[video]"
    chains.append(f"{''.join(video_labels)}concat=n={len(video_labels)}:v=1:a=0{joined}")
    if plan.picture_overlays:

        def add_picture(cue: OverlayCue) -> int:
            inputs.append(picture_input(cue, plan))
            return len(inputs) - 1

        images, joined = overlay_chains(
            plan, joined, add_picture, "[pics]" if plan.burns_text else "[video]"
        )
        chains += images
    if plan.burns_text:
        chains.append(f"{joined}ass=filename={CAPTIONS_FILE}:fontsdir={FONTS_FOLDER}[video]")

    audio_labels = []
    for number, piece in enumerate(plan.audio):
        label = f"a{number}"
        chains.append(_audio_chain(piece, add_input) + f"[{label}]")
        audio_labels.append(f"[{label}]")
    if audio_labels:
        total = _samples(plan.total_frames / plan.frame_rate.as_fraction())
        mix = (
            f"amix=inputs={len(audio_labels)}:normalize=0:dropout_transition=0,"
            if len(audio_labels) > 1
            else ""
        )
        if needs_limiter(plan):
            # level=false: não mudar o volume geral; latency=true: não atrasar o som.
            mix += f"alimiter=limit={LIMIT}:level=false:latency=true,"
        chains.append(f"{''.join(audio_labels)}{mix}apad,atrim=end_sample={total}[audio]")
    return inputs, ";\n".join(chains), bool(audio_labels)


def needs_limiter(plan: RenderPlan) -> bool:
    """A mistura pode passar do original: mais de um som ao mesmo tempo ou volume acima de
    100%."""
    return len(plan.audio) > 1 or any(
        piece.volume > 100 or any(k.value > 100 for k in piece.volume_keys) for piece in plan.audio
    )


def build_audio_window(plan: RenderPlan, start: int, end: int) -> tuple[list[list[str]], str]:
    """Mistura (sem limitador) do áudio nos quadros [start, end), no tempo da janela. As
    contas em amostras usam os instantes absolutos: janelas seguidas emendam exatas."""
    rate = plan.frame_rate.as_fraction()
    first, length = _samples(start / rate), _samples(end / rate) - _samples(start / rate)
    inputs: list[list[str]] = []

    def add_input(piece_path: Path, seek: Fraction, duration: Fraction) -> int:
        inputs.append(
            ["-protocol_whitelist", "file", "-ss", _seconds(seek),
             "-t", _seconds(duration + _SEEK_MARGIN), "-i", str(piece_path)]
        )  # fmt: skip
        return len(inputs) - 1

    pieces = overlapping(plan, start, end)
    if not pieces:
        return [], (
            f"anullsrc=r={AUDIO_RATE}:cl=stereo,aformat=sample_fmts=fltp,"
            f"atrim=end_sample={length}[audio]"
        )
    chains = [
        _audio_chain(piece, add_input, window_start=first) + f"[a{number}]"
        for number, piece in enumerate(pieces)
    ]
    labels = "".join(f"[a{number}]" for number in range(len(pieces)))
    mix = f"amix=inputs={len(pieces)}:normalize=0:dropout_transition=0," if len(pieces) > 1 else ""
    chains.append(f"{labels}{mix}apad,atrim=end_sample={length}[audio]")
    return inputs, ";\n".join(chains)


def _video_chain(
    plan: RenderPlan, segment: VideoSegment, rate: str, add_input: Callable, matrix: str | None
) -> str:
    finish = f"setsar=1,format=yuv420p,trim=end_frame={segment.frames},setpts=PTS-STARTPTS"
    if segment.media is None:
        seconds = _seconds(segment.frames / plan.frame_rate.as_fraction() + _SEEK_MARGIN)
        return f"color=c=black:s={plan.width}x{plan.height}:r={rate}:d={seconds},{finish}"
    duration = _source_end(plan, segment) - segment.source_start
    video = segment.media.info.video
    photo = video.codec_name if is_photo(segment) else None
    index = add_input(segment.media.path, segment.source_start, duration, photo)
    source = f"[{index}:{video.index}]"
    if photo is not None:
        source += photo_chain(plan, segment, matrix)
    else:
        # fps converte taxa variável; tpad repete o último quadro se o vídeo acabar antes.
        # velocidade antes do fps: os tempos encolhem/esticam e o fps repõe os quadros.
        source += (
            f"setpts={_screen_time(plan, segment)},fps={rate},"
            f"tpad=stop={segment.frames}:stop_mode=clone,"
        )
    scene = _scene(plan, segment, index)
    grade = f"{_color(plan, segment)}{lut_chain(segment.effects, scene)}"
    if segment.stack is not None:  # a tela montada segue como se fosse a imagem do arquivo
        size = (plan.width, plan.height)
        source += grade + stack_chain(segment.stack, size, f"s{index}x")
        grade = ""
    if segment.framed or segment.blur_background:
        return _framed_chain(plan, segment, rate, index, source, finish, scene, grade)
    return (
        f"{source}"
        f"scale={plan.width}:{plan.height}:force_original_aspect_ratio=decrease:"
        "force_divisible_by=2:out_range=tv,"
        # cor antes das bordas (as barras pretas continuam pretas) e antes do fade (que
        # precisa chegar ao preto de verdade).
        f"{grade}"
        f"pad={plan.width}:{plan.height}:(ow-iw)/2:(oh-ih)/2,"
        f"{canvas_chain(segment.effects, scene)}"
        f"{_video_fades(plan, segment)}{finish}"
    )


def _framed_chain(
    plan: RenderPlan,
    segment: VideoSegment,
    rate: str,
    index: int,
    source: str,
    finish: str,
    scene: EffectScene,
    grade: str,
) -> str:
    """Zoom e posição: a imagem é escalada (encaixe × zoom) e sobreposta numa tela preta ou
    nela mesma borrada, com o ponto de foco no centro. Cor antes da escala (as bordas
    continuam pretas; o ``eq`` não precisa lidar com tamanho variável); fade depois (a tela
    inteira vai ao preto)."""
    start, end = segment.source_start, _source_end(plan, segment)
    zoom, focus_x, focus_y = (
        _moving(AnimatedValue(base, keys), segment, start, end)
        for base, keys in (
            (segment.zoom, segment.zoom_keys),
            (segment.focus_x, segment.focus_x_keys),
            (segment.focus_y, segment.focus_y_keys),
        )
    )
    animated = bool(segment.zoom_keys or segment.focus_x_keys or segment.focus_y_keys)
    fit = f"min({plan.width}/iw,{plan.height}/ih)"
    # dimensões pares (yuv420p) e nunca zero
    width = f"max(2,trunc(iw*{fit}*({zoom})/200)*2)"
    height = f"max(2,trunc(ih*{fit}*({zoom})/200)*2)"
    seconds = _seconds(segment.frames / plan.frame_rate.as_fraction() + _SEEK_MARGIN)
    each_frame = ":eval=frame" if animated else ""
    if segment.blur_background:
        size = (plan.width, plan.height)
        source += f"{grade}split[sharp{index}][soft{index}];\n"
        source += f"[soft{index}]{blurred_chain(size, focus_x, focus_y)}[bg{index}];\n"
        source += f"[sharp{index}]"
        behind = ""
    else:
        source += grade
        behind = f"color=c=black:s={plan.width}x{plan.height}:r={rate}:d={seconds}[bg{index}];\n"
    return (
        f"{source}"
        f"scale=w='{width}':h='{height}'{each_frame}:out_range=tv,setsar=1[fg{index}];\n"
        f"{behind}"
        f"[bg{index}][fg{index}]overlay="
        f"x='({plan.width}-w*({focus_x})/500)/2':y='({plan.height}-h*({focus_y})/500)/2'"
        f"{each_frame},"
        f"{canvas_chain(segment.effects, scene)}"
        f"{_video_fades(plan, segment)}{finish}"
    )


def _scene(plan: RenderPlan, segment: VideoSegment, index: int) -> EffectScene:
    start, end = segment.source_start, _source_end(plan, segment)

    def amount(effect: ClipEffect, time: str) -> str:
        return _moving(effect.amount, segment, start, end, time)

    return EffectScene(
        (plan.width, plan.height),
        plan.frame_rate.as_fraction(),
        _seconds(segment.frames / plan.frame_rate.as_fraction() + _SEEK_MARGIN),
        f"e{index}x",
        screen_between(Fraction(0), start, segment.speed, segment.ramp),
        amount,
    )


def _source_end(plan: RenderPlan, segment: VideoSegment) -> Fraction:
    return segment.source_after(segment.frames / plan.frame_rate.as_fraction())


def _color(plan: RenderPlan, segment: VideoSegment) -> str:
    """-100..100 → ``eq``: brilho ±1/3, contraste 0,5–1,5, saturação 0 (cinza) a 2.

    Com keyframes, uma expressão por quadro no instante da origem (``t`` é o tempo da tela
    dentro do trecho)."""
    values = [
        AnimatedValue(segment.brightness, segment.brightness_keys),
        AnimatedValue(segment.contrast, segment.contrast_keys),
        AnimatedValue(segment.saturation, segment.saturation_keys),
    ]
    if not any(v.base or v.keyframes for v in values):
        return ""
    start, end = segment.source_start, _source_end(plan, segment)
    brightness, contrast, saturation = (_moving(v, segment, start, end) for v in values)
    animated = any(v.keyframes for v in values)
    return (
        "eq=" + ("eval=frame:" if animated else "") + f"brightness='({brightness})/300'"
        f":contrast='1+({contrast})/200'"
        f":saturation='1+({saturation})/100',"
    )


def _screen_time(plan: RenderPlan, segment: VideoSegment) -> str:
    if not segment.ramp:
        return f"(PTS-STARTPTS){_slower(segment.speed)}"
    start, end = segment.source_start, _source_end(plan, segment)
    return f"'({picture_time(segment.ramp, start, end)})/TB'"


def _moving(
    value: AnimatedValue,
    piece: VideoSegment | AudioPiece,
    start: Fraction,
    end: Fraction,
    now: str = "t",
) -> str:
    """Valor animável no instante de tela ``now`` do trecho [start, end] do arquivo."""
    value = value.within(start, end)
    if not piece.ramp or not value.keyframes:
        return _expression(value, _source_time(start, piece.speed, now))
    return with_source_time(_expression(value, SOURCE_TIME), piece.ramp, start, end, now)


def _source_time(start: Fraction, speed: Fraction, now: str = "t") -> str:
    return f"({_seconds(start)}+{now}*{float(speed):.6f})"


def _expression(value: AnimatedValue, time: str) -> str:
    """Expressão do FFmpeg com a mesma regra de ``AnimatedValue.value_at``."""
    keys = value.keyframes
    if not keys:
        return str(value.base)
    pieces = [str(keys[0].value)]  # um trecho antes de cada keyframe e um depois do último
    for left, right in pairwise(keys):
        if left.interpolation is Interpolation.HOLD or left.value == right.value:
            pieces.append(str(left.value))
        else:
            start, length = _seconds(left.time), _seconds(right.time - left.time)
            change = right.value - left.value
            pieces.append(f"({left.value}+({change})*({time}-{start})/{length})")
    pieces.append(str(keys[-1].value))

    # em árvore: o FFmpeg recusa expressões com cerca de 100 níveis
    def choose(low: int, high: int) -> str:
        if low == high:
            return pieces[low]
        middle = (low + high) // 2
        limit = _seconds(keys[middle].time)
        return f"if(lt({time},{limit}),{choose(low, middle)},{choose(middle + 1, high)})"

    return choose(0, len(pieces) - 1)


def _video_fades(plan: RenderPlan, segment: VideoSegment) -> str:
    """Fade do/para o preto medido no tempo do clipe inteiro, mesmo que o trecho comece no
    meio dele (ex.: parte coberta por uma trilha de cima)."""
    if not (segment.fade_in or segment.fade_out):
        return ""
    rate = plan.frame_rate.as_fraction()

    def seconds(frames: int) -> str:
        return _seconds(frames / rate)

    chain = [
        f"setpts=(N{segment.offset:+d})*{plan.frame_rate.denominator}/{plan.frame_rate.numerator}/TB"
    ]
    if segment.fade_in:
        chain.append(f"fade=t=in:st=0:d={seconds(segment.fade_in)}")
    if segment.fade_out:
        start = segment.clip_frames - segment.fade_out
        chain.append(f"fade=t=out:st={seconds(start)}:d={seconds(segment.fade_out)}")
    return ",".join(chain) + ","


def _slower(speed: Fraction) -> str:
    """Fator de tempo para ``setpts`` (2x de velocidade = metade do tempo)."""
    return "" if speed == 1 else f"*{speed.denominator}/{speed.numerator}"


def _tempo(speed: Fraction) -> str:
    """``atempo`` muda o ritmo sem mudar o tom; só aceita de 0,5 para cima, então
    velocidades menores são encadeadas."""
    if speed == 1:
        return ""
    steps = []
    while speed < Fraction(1, 2):
        steps.append(Fraction(1, 2))
        speed *= 2
    steps.append(speed)
    return "".join(f"atempo={float(step):.6f}," for step in steps)


def _on_time(speed: Fraction, lead_in: Fraction) -> str:
    """Tira a leitura antecipada e o adiantamento do ``atempo``."""
    skip = _samples(lead_in / speed - tempo_early(speed))
    if skip < 0:  # começo do arquivo: não há som antes para ler
        return f"adelay=delays={-skip}S:all=1,"
    return f"atrim=start_sample={skip},asetpts=PTS-STARTPTS,"


def _audio_chain(piece: AudioPiece, add_input: Callable, window_start: int = 0) -> str:
    """``window_start``: amostra (absoluta) em que começa a janela; um pedaço que começa
    antes dela é cortado no começo em vez de atrasado."""
    source_length = piece.source_length
    changed = piece.speed != 1 or bool(piece.ramp)
    lead_in = min(piece.source_start, LEAD_IN) if changed else Fraction(0)
    index = add_input(piece.media.path, piece.source_start - lead_in, source_length + lead_in)
    delay = _samples(piece.timeline_start) - window_start
    cut = ""
    if delay < 0:
        cut, delay = f"atrim=start_sample={-delay},asetpts=PTS-STARTPTS,", 0
    effects = ""
    if piece.volume_keys:
        volume = AnimatedValue(piece.volume, piece.volume_keys)
        end = piece.source_start + source_length
        level = _moving(volume, piece, piece.source_start, end)
        # o volume muda uma vez por bloco: blocos de 5 ms para a rampa não chiar
        effects += f"asetnsamples=n={VOLUME_BLOCK}:p=0,volume=volume='({level})/100':eval=frame,"
    elif piece.volume != 100:
        effects += f"volume={piece.volume / 100:.2f},"
    if piece.fade_in:
        effects += f"afade=t=in:st=0:d={_seconds(piece.fade_in)},"
    if piece.fade_out:
        start = piece.duration - piece.fade_out
        effects += f"afade=t=out:st={_seconds(start)}:d={_seconds(piece.fade_out)},"
    if piece.ramp:
        paced = audio_chain(
            piece.ramp,
            piece.source_start,
            piece.duration,
            AUDIO_RATE,
            f"r{index}",
            _tempo,
            lead_in,
        )
    else:
        paced = _tempo(piece.speed) + (_on_time(piece.speed, lead_in) if changed else "")
    exact = f"apad,atrim=end_sample={_samples(piece.duration)}," if changed else ""
    return (
        f"[{index}:{piece.stream_index}]"
        f"aresample={AUDIO_RATE},aformat=sample_fmts=fltp:channel_layouts=stereo,"
        f"atrim=end_sample={_samples(source_length + lead_in)},asetpts=PTS-STARTPTS,"
        # atempo não entrega a contagem exata: completar e cortar no tamanho da timeline.
        f"{paced}"
        f"{exact}"
        f"{effects}{cut}adelay=delays={delay}S:all=1"
    )


def build_args(
    ffmpeg: Path,
    plan: RenderPlan,
    inputs: list[list[str]],
    graph: Path,
    has_audio: bool,
    output: Path,
    encoder: VideoEncoder = PROCESSOR,
) -> list[str]:
    args = [str(ffmpeg), "-v", "error", "-nostdin", "-nostats", "-progress", "pipe:1", "-y"]
    for one in inputs:
        args += one
    args += ["-/filter_complex", str(graph), "-map", "[video]"]
    if has_audio:
        args += ["-map", "[audio]", "-c:a", "aac", "-b:a", AUDIO_BITRATE, "-ar", str(AUDIO_RATE)]
    rate = f"{plan.frame_rate.numerator}/{plan.frame_rate.denominator}"
    args += [
        "-c:v", encoder.codec, *encoder.options,
        "-pix_fmt", "yuv420p", "-r", rate,
        # grava no H.264 que a faixa é limitada (verificado: sem isso o arquivo não informa)
        "-bsf:v", "h264_metadata=video_full_range_flag=0",
        "-frames:v", str(plan.total_frames),
        # sem +faststart: a reescrita final não emite progresso e, em arquivos grandes,
        # pareceria um processo travado.
        "-f", "mp4", str(output),
    ]  # fmt: skip
    return args


def _samples(seconds: Fraction) -> int:
    return round(seconds * AUDIO_RATE)
