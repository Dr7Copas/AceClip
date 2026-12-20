"""Exportação em MP4 (H.264 pelo processador, ``libx264`` + AAC).

Cada trecho vira uma entrada com busca precisa; o grafo de filtros vai num arquivo (evita o
limite de linha de comando do Windows; requer FFmpeg 7 ou mais novo). A saída é escrita num
temporário na pasta de destino e só substitui o arquivo final se tudo der certo.
"""

import contextlib
import hashlib
import logging
import os
import shutil
import tempfile
import uuid
from collections.abc import Callable
from fractions import Fraction
from itertools import pairwise
from pathlib import Path

from app.domain.export.plan import (
    AudioPiece,
    RenderError,
    RenderPlan,
    TransitionSegment,
    VideoSegment,
)
from app.domain.timeline.adjustments import AnimatedValue, Interpolation
from app.infrastructure.ffmpeg.captions_ass import FONT_FILE, ass_document
from app.infrastructure.ffmpeg.process import (
    CancelCheck,
    CommandError,
    CommandRunner,
    run_command,
    run_streaming,
)

AUDIO_RATE = 48_000
STILL_TIMEOUT_SECONDS = 30.0
MAX_CACHED_STILLS = 100
LIMIT = 0.97  # pico máximo da mistura (limitador), quando ela pode passar do original
VIDEO_CRF = 20
VIDEO_PRESET = "medium"
AUDIO_BITRATE = "192k"
MAX_COMMAND_CHARS = 30_000
_SEEK_MARGIN = Fraction(1)  # lê um pouco além do trecho; os filtros cortam no quadro exato
# Nomes relativos à pasta de trabalho (o FFmpeg roda nela): um caminho do Windows, com
# "C:", precisaria de escapes frágeis dentro do grafo.
CAPTIONS_FILE = "legendas.ass"
FONTS_FOLDER = "fontes"
NO_CAPTIONS = "Este FFmpeg não grava legendas (falta o filtro ass, do libass)."
NO_FONT = "A fonte das legendas não foi encontrada na instalação do AceClip."

_logger = logging.getLogger(__name__)


class FFmpegRenderer:
    def __init__(
        self,
        ffmpeg: Path,
        runner: CommandRunner = run_command,
        streamer: Callable = run_streaming,
        *,
        fonts: Path | None = None,
        captions_supported: bool = True,
    ) -> None:
        self._ffmpeg = ffmpeg
        self._runner = runner
        self._streamer = streamer
        self._checked = False
        self._fonts = fonts
        self._captions_supported = captions_supported

    def _captions(self, plan: RenderPlan, work: Path) -> str:
        """Escreve o ASS e a fonte na pasta de trabalho; devolve o texto (para o cache)."""
        if not self._captions_supported:
            raise RenderError(NO_CAPTIONS)
        font = None if self._fonts is None else self._fonts / FONT_FILE
        if font is None or not font.is_file():
            raise RenderError(NO_FONT)
        document = ass_document(plan)
        (work / CAPTIONS_FILE).write_text(document, encoding="utf-8")
        (work / FONTS_FOLDER).mkdir(exist_ok=True)
        shutil.copyfile(font, work / FONTS_FOLDER / FONT_FILE)
        return document

    def check_encoder(self, check_cancelled: CancelCheck | None = None) -> None:
        """Codifica de verdade uma fração de segundo, como a exportação faz (grafo lido de
        arquivo, ``libx264`` e ``aac``): estar na lista de codecs não prova que funciona."""
        if self._checked:
            return
        with tempfile.TemporaryDirectory(prefix="aceclip-check-") as folder:
            graph = Path(folder) / "filtros.txt"
            graph.write_text(
                "color=s=64x64:d=0.2,eq=saturation=0.5[v];anullsrc=r=48000:d=0.2[a]",
                encoding="utf-8",
            )
            self._test_encode(graph, check_cancelled)
        self._checked = True

    def _test_encode(self, graph: Path, check_cancelled: CancelCheck | None) -> None:
        args = [
            str(self._ffmpeg), "-v", "error", "-nostdin",
            "-/filter_complex", str(graph), "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
            "-f", "null", "-",
        ]  # fmt: skip
        try:
            result = self._runner(args, 30.0, check_cancelled)
        except CommandError as error:
            raise RenderError(f"Não foi possível testar o codificador: {error}") from error
        if result.returncode != 0:
            _logger.error("Teste de exportação falhou: %s", result.stderr.strip())
            raise RenderError(
                "Este FFmpeg não serve para exportar: é preciso a versão 7 ou mais nova, "
                "com H.264 pelo processador (libx264) e AAC."
            )

    def render_still(
        self, plan: RenderPlan, folder: Path, check_cancelled: CancelCheck | None = None
    ) -> Path:
        """Um quadro, pelo mesmo grafo da exportação (o que se vê é o que sai)."""
        inputs, filters, _ = build_graph(plan)
        filters += (
            f";\n[video]select=eq(n\\,{plan.still_index}),"
            "scale=w=960:h=540:force_original_aspect_ratio=decrease[still]"
        )
        try:
            # Estado atual dos arquivos (não o da importação): regravado gera outra imagem.
            stats = [s.path.stat() for s in plan.media_sources()]
        except OSError as error:
            raise RenderError("Arquivo de mídia inacessível.") from error
        # o grafo só cita o arquivo de legendas: o conteúdo entra na chave
        captions = ass_document(plan) if plan.captions else ""
        identity = (inputs, filters, [(st.st_size, st.st_mtime_ns) for st in stats], captions)
        key = hashlib.sha256(repr(identity).encode("utf-8")).hexdigest()[:32]
        target = folder / f"{key}.png"
        if target.is_file():
            return target
        temporary = folder / f".{key}.{uuid.uuid4().hex}.tmp.png"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            _prune(folder)
            with tempfile.TemporaryDirectory(prefix="aceclip-still-") as work:
                graph = Path(work) / "filtros.txt"
                graph.write_text(filters, encoding="utf-8")
                extra = {}
                if plan.captions:
                    self._captions(plan, Path(work))
                    extra["cwd"] = Path(work)
                args = [str(self._ffmpeg), "-v", "error", "-nostdin", "-y"]
                for one in inputs:
                    args += one
                args += [
                    "-/filter_complex", str(graph), "-map", "[still]",
                    "-frames:v", "1", "-f", "image2", "-update", "1", str(temporary),
                ]  # fmt: skip
                result = self._runner(args, STILL_TIMEOUT_SECONDS, check_cancelled, **extra)
            if result.returncode != 0 or not temporary.is_file():
                _logger.warning("Quadro do preview falhou: %s", result.stderr.strip()[-400:])
                raise RenderError("Não foi possível gerar o quadro do preview.")
            os.replace(temporary, target)
        except (CommandError, OSError) as error:
            raise RenderError(str(error)) from error
        finally:
            with contextlib.suppress(OSError):
                temporary.unlink(missing_ok=True)
        return target

    def render(
        self,
        plan: RenderPlan,
        output: Path,
        on_progress: Callable[[int], None],
        check_cancelled: CancelCheck,
    ) -> None:
        self.check_encoder(check_cancelled)
        temporary = output.with_name(f".{output.stem}.{uuid.uuid4().hex}.tmp.mp4")
        with tempfile.TemporaryDirectory(prefix="aceclip-render-") as folder:
            graph = Path(folder) / "filtros.txt"
            inputs, filters, has_audio = build_graph(plan)
            graph.write_text(filters, encoding="utf-8")
            extra = {}
            if plan.captions:
                self._captions(plan, Path(folder))
                extra["cwd"] = Path(folder)
            args = build_args(self._ffmpeg, plan, inputs, graph, has_audio, temporary)
            if sum(len(arg) + 3 for arg in args) > MAX_COMMAND_CHARS:
                raise RenderError(
                    "A timeline tem clipes demais para esta versão da exportação; "
                    "exporte em partes."
                )

            def on_line(line: str) -> None:
                key, _, value = line.partition("=")
                if key == "frame" and value.strip().isdigit():
                    on_progress(min(int(value), plan.total_frames))

            try:
                result = self._streamer(args, on_line, check_cancelled, **extra)
                if result.returncode != 0:
                    _logger.error("Exportação falhou: %s", result.stderr[-4000:])
                    detail = result.stderr.strip().splitlines()[-1:] or ["sem detalhes"]
                    raise RenderError(f"O FFmpeg falhou ao exportar: {detail[0]}")
                os.replace(temporary, output)
            except CommandError as error:
                raise RenderError(str(error)) from error
            except OSError as error:
                raise RenderError(
                    f"Não foi possível gravar o arquivo: {error.strerror or error}"
                ) from error
            finally:
                with contextlib.suppress(OSError):
                    temporary.unlink(missing_ok=True)
        _logger.info("Exportado para %s (%d quadros)", output, plan.total_frames)


def _prune(folder: Path) -> None:
    """Guarda só os quadros mais recentes."""
    stills = sorted(folder.glob("*.png"), key=lambda path: path.stat().st_mtime, reverse=True)
    for old in stills[MAX_CACHED_STILLS:]:
        with contextlib.suppress(OSError):
            old.unlink()


def build_graph(plan: RenderPlan) -> tuple[list[list[str]], str, bool]:
    """Devolve (argumentos de cada entrada, texto do grafo, se há áudio)."""
    inputs: list[list[str]] = []
    chains: list[str] = []
    rate = f"{plan.frame_rate.numerator}/{plan.frame_rate.denominator}"

    def add_input(piece_path: Path, start: Fraction, duration: Fraction) -> int:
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
                chains.append(_video_chain(plan, piece, rate, add_input) + f"[{label}{side}]")
            seconds = _seconds(segment.frames / plan.frame_rate.as_fraction())
            chains.append(
                f"[{label}a][{label}b]xfade=transition={_xfade_name(segment)}:"
                f"duration={seconds}:offset=0,trim=end_frame={segment.frames},"
                f"setpts=PTS-STARTPTS[{label}]"
            )
        else:
            chains.append(_video_chain(plan, segment, rate, add_input) + f"[{label}]")
        video_labels.append(f"[{label}]")
    joined = "[base]" if plan.captions else "[video]"
    chains.append(f"{''.join(video_labels)}concat=n={len(video_labels)}:v=1:a=0{joined}")
    if plan.captions:
        chains.append(f"[base]ass=filename={CAPTIONS_FILE}:fontsdir={FONTS_FOLDER}[video]")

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
        if len(audio_labels) > 1 or any(
            piece.volume > 100 or any(k.value > 100 for k in piece.volume_keys)
            for piece in plan.audio
        ):
            # level=false: não mudar o volume geral; latency=true: não atrasar o som.
            mix += f"alimiter=limit={LIMIT}:level=false:latency=true,"
        chains.append(f"{''.join(audio_labels)}{mix}apad,atrim=end_sample={total}[audio]")
    return inputs, ";\n".join(chains), bool(audio_labels)


def _video_chain(plan: RenderPlan, segment: VideoSegment, rate: str, add_input: Callable) -> str:
    finish = f"setsar=1,format=yuv420p,trim=end_frame={segment.frames},setpts=PTS-STARTPTS"
    if segment.media is None:
        seconds = _seconds(segment.frames / plan.frame_rate.as_fraction() + _SEEK_MARGIN)
        return f"color=c=black:s={plan.width}x{plan.height}:r={rate}:d={seconds},{finish}"
    duration = segment.frames / plan.frame_rate.as_fraction() * segment.speed
    index = add_input(segment.media.path, segment.source_start, duration)
    stream = segment.media.info.video.index
    if segment.framed:
        return _framed_chain(plan, segment, rate, index, stream, finish)
    return (
        f"[{index}:{stream}]"
        # fps converte taxa variável; tpad repete o último quadro se o vídeo acabar antes.
        # velocidade antes do fps: os tempos encolhem/esticam e o fps repõe os quadros.
        f"setpts=(PTS-STARTPTS){_slower(segment.speed)},fps={rate},"
        f"tpad=stop={segment.frames}:stop_mode=clone,"
        f"scale={plan.width}:{plan.height}:force_original_aspect_ratio=decrease:"
        "force_divisible_by=2:out_range=tv,"
        # cor antes das bordas (as barras pretas continuam pretas) e antes do fade (que
        # precisa chegar ao preto de verdade).
        f"{_color(segment)}"
        f"pad={plan.width}:{plan.height}:(ow-iw)/2:(oh-ih)/2,"
        f"{_video_fades(plan, segment)}{finish}"
    )


def _framed_chain(
    plan: RenderPlan, segment: VideoSegment, rate: str, index: int, stream: int, finish: str
) -> str:
    """Zoom e posição: a imagem é escalada (encaixe × zoom) e sobreposta numa tela preta,
    com o ponto de foco no centro. Cor antes da escala (as bordas continuam pretas; o ``eq``
    não precisa lidar com tamanho variável); fade depois (a tela inteira vai ao preto)."""
    source = _source_time(segment.source_start, segment.speed)
    zoom, focus_x, focus_y = (
        _expression(AnimatedValue(base, keys), source)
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
    return (
        f"[{index}:{stream}]"
        f"setpts=(PTS-STARTPTS){_slower(segment.speed)},fps={rate},"
        f"tpad=stop={segment.frames}:stop_mode=clone,"
        f"{_color(segment)}"
        f"scale=w='{width}':h='{height}'{each_frame}:out_range=tv,setsar=1[fg{index}];\n"
        f"color=c=black:s={plan.width}x{plan.height}:r={rate}:d={seconds}[bg{index}];\n"
        f"[bg{index}][fg{index}]overlay="
        f"x='({plan.width}-w*({focus_x})/500)/2':y='({plan.height}-h*({focus_y})/500)/2'"
        f"{each_frame},"
        f"{_video_fades(plan, segment)}{finish}"
    )


def _color(segment: VideoSegment) -> str:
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
    source = _source_time(segment.source_start, segment.speed)
    brightness, contrast, saturation = (_expression(v, source) for v in values)
    animated = any(v.keyframes for v in values)
    return (
        "eq=" + ("eval=frame:" if animated else "") + f"brightness='({brightness})/300'"
        f":contrast='1+({contrast})/200'"
        f":saturation='1+({saturation})/100',"
    )


def _source_time(start: Fraction, speed: Fraction) -> str:
    return f"({_seconds(start)}+t*{float(speed):.6f})"


def _expression(value: AnimatedValue, time: str) -> str:
    """Expressão do FFmpeg com a mesma regra de ``AnimatedValue.value_at``."""
    keys = value.keyframes
    if not keys:
        return str(value.base)
    expression = str(keys[-1].value)
    for left, right in reversed(list(pairwise(keys))):
        if left.interpolation is Interpolation.HOLD:
            piece = str(left.value)
        else:
            start, length = _seconds(left.time), _seconds(right.time - left.time)
            change = right.value - left.value
            piece = f"({left.value}+({change})*({time}-{start})/{length})"
        expression = f"if(lt({time},{_seconds(right.time)}),{piece},{expression})"
    return f"if(lt({time},{_seconds(keys[0].time)}),{keys[0].value},{expression})"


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


def _xfade_name(segment: TransitionSegment) -> str:
    # nomes conferidos: "wipeleft" move para a esquerda (o novo entra pela direita)
    return "fade" if segment.kind == "fade" else f"{segment.kind}{segment.direction}"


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


def _audio_chain(piece: AudioPiece, add_input: Callable) -> str:
    source_length = piece.duration * piece.speed
    index = add_input(piece.media.path, piece.source_start, source_length)
    delay = _samples(piece.timeline_start)
    effects = ""
    if piece.volume_keys:
        level = _expression(
            AnimatedValue(piece.volume, piece.volume_keys),
            _source_time(piece.source_start, piece.speed),
        )
        effects += f"volume=volume='({level})/100':eval=frame,"
    elif piece.volume != 100:
        effects += f"volume={piece.volume / 100:.2f},"
    if piece.fade_in:
        effects += f"afade=t=in:st=0:d={_seconds(piece.fade_in)},"
    if piece.fade_out:
        start = piece.duration - piece.fade_out
        effects += f"afade=t=out:st={_seconds(start)}:d={_seconds(piece.fade_out)},"
    return (
        f"[{index}:{piece.stream_index}]"
        f"aresample={AUDIO_RATE},aformat=sample_fmts=fltp:channel_layouts=stereo,"
        f"atrim=end_sample={_samples(source_length)},asetpts=PTS-STARTPTS,"
        # atempo não entrega a contagem exata: completar e cortar no tamanho da timeline.
        f"{_tempo(piece.speed)}"
        f"{f'apad,atrim=end_sample={_samples(piece.duration)},' if piece.speed != 1 else ''}"
        f"{effects}adelay=delays={delay}S:all=1"
    )


def build_args(
    ffmpeg: Path,
    plan: RenderPlan,
    inputs: list[list[str]],
    graph: Path,
    has_audio: bool,
    output: Path,
) -> list[str]:
    args = [str(ffmpeg), "-v", "error", "-nostdin", "-nostats", "-progress", "pipe:1", "-y"]
    for one in inputs:
        args += one
    args += ["-/filter_complex", str(graph), "-map", "[video]"]
    if has_audio:
        args += ["-map", "[audio]", "-c:a", "aac", "-b:a", AUDIO_BITRATE, "-ar", str(AUDIO_RATE)]
    rate = f"{plan.frame_rate.numerator}/{plan.frame_rate.denominator}"
    args += [
        "-c:v", "libx264", "-preset", VIDEO_PRESET, "-crf", str(VIDEO_CRF),
        "-pix_fmt", "yuv420p", "-r", rate,
        # grava no H.264 que a faixa é limitada (verificado: sem isso o arquivo não informa)
        "-bsf:v", "h264_metadata=video_full_range_flag=0",
        "-frames:v", str(plan.total_frames),
        # sem +faststart: a reescrita final não emite progresso e, em arquivos grandes,
        # pareceria um processo travado.
        "-f", "mp4", str(output),
    ]  # fmt: skip
    return args


def _seconds(value: Fraction) -> str:
    """Microssegundos truncados: arredondar para cima faria o FFmpeg pular o quadro pedido."""
    micros = value.numerator * 1_000_000 // value.denominator
    return f"{micros // 1_000_000}.{micros % 1_000_000:06d}"


def _samples(seconds: Fraction) -> int:
    return round(seconds * AUDIO_RATE)
