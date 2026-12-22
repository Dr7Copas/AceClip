"""Exportação em MP4: H.264 pelo processador (``libx264``) ou pela placa NVIDIA, e AAC.

Cada trecho vira uma entrada com busca precisa; o grafo de filtros vai num arquivo (requer
FFmpeg 7 ou mais novo). Vídeo e áudio são feitos em partes com poucas entradas cada
(``render_parts``) e juntados no fim. A saída é escrita num temporário na pasta de destino e
só substitui o arquivo final se tudo der certo.

Placa de vídeo (``use_gpu``, lido a cada exportação): antes, uma codificação de verdade na
resolução do vídeo prova que ela funciona (a NVENC recusa quadros pequenos, então um teste
de tamanho fixo mentiria). Todas as partes usam o mesmo codificador, porque são juntadas
por cópia; se uma parte falhar pela placa, o vídeo inteiro é refeito pelo processador.
"""

import contextlib
import logging
import os
import shutil
import tempfile
import uuid
from collections.abc import Callable
from pathlib import Path

from app.domain.errors import DomainValidationError
from app.domain.export.plan import (
    RenderError,
    RenderPlan,
)
from app.domain.timeline.cube import check_cube
from app.infrastructure.ffmpeg.captions_ass import FONT_FILE, ass_document
from app.infrastructure.ffmpeg.effect_graph import lut_name
from app.infrastructure.ffmpeg.encoders import NVENC, PROCESSOR, VideoEncoder
from app.infrastructure.ffmpeg.overlay_graph import loop_files
from app.infrastructure.ffmpeg.photos import MatrixReader
from app.infrastructure.ffmpeg.preview_render import plan_key, render_preview
from app.infrastructure.ffmpeg.process import (
    CancelCheck,
    CommandError,
    CommandRunner,
    run_command,
    run_streaming,
)
from app.infrastructure.ffmpeg.render_graph import (
    AUDIO_BITRATE,
    AUDIO_RATE,
    CAPTIONS_FILE,
    FONTS_FOLDER,
    LIMIT,
    _seconds,
    _tempo,
    build_args,
    build_audio_window,
    build_graph,
    needs_limiter,
)
from app.infrastructure.ffmpeg.render_parts import (
    MAX_PART_INPUTS,
    VideoStepError,
    audio_windows,
    concat_list,
    part_plan,
    run_step,
    split_video,
)
from app.infrastructure.filesystem.leftovers import RenderJournal

STILL_TIMEOUT_SECONDS = 30.0
MAX_CACHED_STILLS = 100
MAX_COMMAND_CHARS = 30_000
NO_CAPTIONS = "Este FFmpeg não grava legendas (falta o filtro ass, do libass)."
NO_FONT = "A fonte das legendas não foi encontrada na instalação do AceClip."

_logger = logging.getLogger(__name__)


_FILE_NAMES = {".ttf": "A fonte", ".otf": "A fonte", ".cube": "A tabela de cores"}


def check_user_files(plan: RenderPlan) -> None:
    """Imagens e fontes do usuário precisam existir: recusa antes de começar, sem trocar
    por outra em silêncio."""
    for path in plan.user_files():
        if not path.is_file():
            what = _FILE_NAMES.get(path.suffix.lower(), "A imagem")
            raise RenderError(f"{what} {path.name} não foi encontrada ({path.parent}).")


class FFmpegRenderer:
    def __init__(
        self,
        ffmpeg: Path,
        runner: CommandRunner = run_command,
        streamer: Callable = run_streaming,
        *,
        fonts: Path | None = None,
        captions_supported: bool = True,
        max_inputs: int = MAX_PART_INPUTS,
        journal: RenderJournal | None = None,
        use_gpu: Callable[[], bool] = lambda: False,
    ) -> None:
        self._ffmpeg = ffmpeg
        self._runner = runner
        self._matrices = MatrixReader(ffmpeg, runner)
        self._streamer = streamer
        self._checked = False
        self._fonts = fonts
        self._captions_supported = captions_supported
        self._max_inputs = max_inputs
        self._journal = journal
        self._use_gpu = use_gpu
        self._card_works: dict[tuple[int, int], bool] = {}  # por resolução, nesta sessão

    def _caption_font(self) -> Path:
        """A fonte das legendas; recusa antes de começar se não der para gravá-las."""
        if not self._captions_supported:
            raise RenderError(NO_CAPTIONS)
        font = None if self._fonts is None else self._fonts / FONT_FILE
        if font is None or not font.is_file():
            raise RenderError(NO_FONT)
        return font

    def _captions(self, plan: RenderPlan, work: Path) -> str:
        """Escreve o ASS e as fontes (a do AceClip e as do usuário) na pasta de trabalho;
        devolve o texto (para o cache)."""
        font = self._caption_font()
        document = ass_document(plan)
        (work / CAPTIONS_FILE).write_text(document, encoding="utf-8")
        (work / FONTS_FOLDER).mkdir(exist_ok=True)
        shutil.copyfile(font, work / FONTS_FOLDER / FONT_FILE)
        fonts = [cue.overlay.font_path for cue in plan.text_overlays]
        if plan.captions:
            fonts.append(plan.caption_style.font_path)
        for number, path in enumerate(dict.fromkeys(p for p in fonts if p is not None)):
            # o libass procura pela família lida de dentro do arquivo, não pelo nome dele
            shutil.copyfile(path, work / FONTS_FOLDER / f"usuario{number}{path.suffix.lower()}")
        return document

    def _work_files(self, plan: RenderPlan, work: Path) -> None:
        """O que o grafo lê pelo nome, na pasta em que o FFmpeg roda."""
        if plan.burns_text:
            self._captions(plan, work)
        for name, text in loop_files(plan).items():
            (work / name).write_text(text, encoding="utf-8", newline="\n")
        for path in plan.luts:
            target = work / lut_name(path)
            if target.is_file():
                continue  # outra parte já pôs
            try:
                check_cube(path.read_text(encoding="utf-8", errors="replace"))
            except DomainValidationError as error:
                raise RenderError(f"{path.name}: {error}") from error
            shutil.copyfile(path, target)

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

    def encoder_for(self, plan: RenderPlan, check_cancelled: CancelCheck | None = None):
        """A placa se o usuário quer e ela codifica de verdade nesta resolução; senão, o
        processador."""
        if not self._use_gpu():
            return PROCESSOR
        size = (plan.width, plan.height)
        if size not in self._card_works:
            works = self._card_test(size, check_cancelled)
            if works is None:  # não rodou (tempo, processo): tentar de novo na próxima
                return PROCESSOR
            self._card_works[size] = works
        return NVENC if self._card_works[size] else PROCESSOR

    def _card_test(self, size: tuple[int, int], check_cancelled: CancelCheck | None) -> bool | None:
        args = [
            str(self._ffmpeg), "-v", "error", "-nostdin",
            "-f", "lavfi", "-i", f"color=s={size[0]}x{size[1]}:d=0.2:r=30",
            "-c:v", NVENC.codec, *NVENC.options, "-pix_fmt", "yuv420p", "-f", "null", "-",
        ]  # fmt: skip
        try:
            result = self._runner(args, 30.0, check_cancelled)
        except CommandError as error:
            _logger.warning("Teste da placa de vídeo não rodou: %s", error)
            return None
        if result.returncode != 0:
            _logger.info("Placa de vídeo não codifica %dx%d: %s", *size, result.stderr.strip())
            return False
        return True

    def render_still(
        self, plan: RenderPlan, folder: Path, check_cancelled: CancelCheck | None = None
    ) -> Path:
        """Um quadro, pelo mesmo grafo da exportação (o que se vê é o que sai)."""
        return self._picture(
            plan,
            f"select=eq(n\\,{plan.still_index}),"
            "scale=w=960:h=540:force_original_aspect_ratio=decrease",
            folder,
            check_cancelled,
        )

    def render_strip(
        self,
        plan: RenderPlan,
        pictures: int,
        folder: Path,
        check_cancelled: CancelCheck | None = None,
    ) -> Path:
        last = plan.total_frames - 1
        wanted = [round(i * last / max(1, pictures - 1)) for i in range(pictures)]
        if len(set(wanted)) != pictures:
            raise RenderError("Trecho curto demais para a amostra.")
        chosen = "+".join(f"eq(n\\,{n})" for n in wanted)
        return self._picture(plan, f"select={chosen},tile={pictures}x1", folder, check_cancelled)

    def _picture(
        self, plan: RenderPlan, finish: str, folder: Path, check_cancelled: CancelCheck | None
    ) -> Path:
        check_user_files(plan)
        inputs, filters, _ = build_graph(plan, self._matrices.of(plan))
        filters += f";\n[video]{finish}[still]"
        key = plan_key(plan, inputs, filters)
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
                self._work_files(plan, Path(work))
                args = [str(self._ffmpeg), "-v", "error", "-nostdin", "-y"]
                for one in inputs:
                    args += one
                args += [
                    "-/filter_complex", str(graph), "-map", "[still]",
                    "-frames:v", "1", "-f", "image2", "-update", "1", str(temporary),
                ]  # fmt: skip
                result = self._runner(args, STILL_TIMEOUT_SECONDS, check_cancelled, cwd=Path(work))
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

    def render_preview(
        self, plan: RenderPlan, folder: Path, check_cancelled: CancelCheck | None = None
    ) -> Path:
        check_user_files(plan)
        return render_preview(
            self._ffmpeg, self._runner, self._work_files, plan, folder, check_cancelled,
            matrix=self._matrices.of(plan),
        )  # fmt: skip

    def render(
        self,
        plan: RenderPlan,
        output: Path,
        on_progress: Callable[[int], None],
        check_cancelled: CancelCheck,
    ) -> str:
        """Devolve como o vídeo foi codificado (para a mensagem ao usuário)."""
        self.check_encoder(check_cancelled)  # o processador sempre: é o plano B da placa
        check_user_files(plan)
        if plan.burns_text:
            self._caption_font()  # antes de gastar tempo com as partes
        encoder = self.encoder_for(plan, check_cancelled)
        note = encoder.label
        temporary = output.with_name(f".{output.stem}.{uuid.uuid4().hex}.tmp.mp4")
        # Partes ao lado do destino: o espaço (~1,4× o vídeo) sai do disco escolhido pelo
        # usuário, não do disco do sistema.
        with tempfile.TemporaryDirectory(dir=output.parent, prefix=".aceclip-render-") as folder:
            # anotado: se o app for fechado à força, a próxima abertura apaga as sobras
            token = self._journal.begin([Path(folder), temporary]) if self._journal else None
            work = Path(folder)
            try:
                try:
                    self._render_parts(plan, work, temporary, on_progress, check_cancelled, encoder)
                except VideoStepError as error:
                    if encoder is PROCESSOR:
                        raise
                    _logger.warning("A placa falhou (%s); refazendo pelo processador", error)
                    _empty(work)
                    temporary.unlink(missing_ok=True)
                    note = "pelo processador (a placa de vídeo falhou)"
                    self._render_parts(
                        plan, work, temporary, on_progress, check_cancelled, PROCESSOR
                    )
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
                if token is not None:
                    self._journal.end(token)
        _logger.info("Exportado para %s (%d quadros, %s)", output, plan.total_frames, note)
        return note

    def _render_parts(
        self,
        plan: RenderPlan,
        work: Path,
        temporary: Path,
        on_progress: Callable[[int], None],
        check_cancelled: CancelCheck,
        encoder: VideoEncoder = PROCESSOR,
    ) -> None:
        videos: list[str] = []
        audios: list[str] = []
        done, total = 0, plan.total_frames

        def parts_share(frames: int) -> int:
            """As partes ficam com 95% da barra; a junção (cópia + AAC) com o resto."""
            return frames * 95 // 100

        parts = split_video(plan, self._max_inputs, MAX_COMMAND_CHARS - 6_000)
        matrix = self._matrices.of(plan)  # a do projeto todo: as partes são só juntadas
        for number, (origin, segments) in enumerate(parts):
            part = part_plan(plan, origin, segments)
            self._work_files(part, work)
            inputs, filters, _ = build_graph(part, matrix)
            graph = work / f"video{number:04d}.txt"
            graph.write_text(filters, encoding="utf-8")
            name = f"video{number:04d}.mp4"
            args = build_args(self._ffmpeg, part, inputs, graph, False, work / name, encoder)
            _check_length(args)

            def on_line(line: str, base: int = done, frames: int = part.total_frames) -> None:
                key, _, value = line.partition("=")
                if key == "frame" and value.strip().isdigit():
                    on_progress(min(parts_share(base + min(int(value), frames)), total))

            run_step(self._streamer, args, on_line, check_cancelled, work, "vídeo")
            videos.append(name)
            done += part.total_frames
            if plan.audio:
                end = origin + part.total_frames
                for start, stop in audio_windows(plan, origin, end, self._max_inputs):
                    audios.append(self._audio_window(plan, start, stop, work, check_cancelled))
        (work / "videos.txt").write_text(concat_list(videos), encoding="utf-8")
        args = [str(self._ffmpeg), *_QUIET, "-f", "concat", "-safe", "0", "-i", "videos.txt"]
        if audios:
            (work / "audios.txt").write_text(concat_list(audios), encoding="utf-8")
            args += ["-f", "concat", "-safe", "0", "-i", "audios.txt", "-map", "0:v", "-map", "1:a"]
            if needs_limiter(plan):
                # level=false: não mudar o volume geral; latency=true: não atrasar o som.
                args += ["-af", f"alimiter=limit={LIMIT}:level=false:latency=true"]
            args += ["-c:a", "aac", "-b:a", AUDIO_BITRATE, "-ar", str(AUDIO_RATE)]
        else:
            args += ["-map", "0:v"]
        # sem +faststart: a reescrita final não emite progresso e, em arquivos grandes,
        # pareceria um processo travado.
        args += ["-c:v", "copy", "-f", "mp4", str(temporary)]

        def on_join(line: str) -> None:
            key, _, value = line.partition("=")
            if key == "frame" and value.strip().isdigit():
                start = parts_share(total)
                on_progress(min(total, start + (total - start) * int(value) // max(1, total)))

        run_step(self._streamer, args, on_join, check_cancelled, work, "juntar")

    def _audio_window(
        self, plan: RenderPlan, start: int, end: int, work: Path, check_cancelled: CancelCheck
    ) -> str:
        """Áudio dos quadros [start, end) em WAV float; devolve o nome do arquivo."""
        inputs, filters = build_audio_window(plan, start, end)
        name = f"audio{start:09d}.wav"
        graph = work / f"audio{start:09d}.txt"
        graph.write_text(filters, encoding="utf-8")
        args = [str(self._ffmpeg), *_QUIET]
        for one in inputs:
            args += one
        args += [
            "-/filter_complex", str(graph), "-map", "[audio]",
            "-c:a", "pcm_f32le", "-f", "wav", str(work / name),
        ]  # fmt: skip
        _check_length(args)
        run_step(self._streamer, args, lambda line: None, check_cancelled, work, "áudio")
        return name


# -progress mantém linhas chegando (sem elas, um passo longo pareceria travado)
_QUIET = ("-v", "error", "-nostdin", "-nostats", "-progress", "pipe:1", "-y")


def _check_length(args: list[str]) -> None:
    if sum(len(arg) + 3 for arg in args) > MAX_COMMAND_CHARS:
        raise RenderError(
            "Os caminhos dos arquivos de mídia são longos demais para exportar; "
            "mova as mídias para uma pasta com caminho mais curto."
        )


def _empty(folder: Path) -> None:
    """Esvazia a pasta de trabalho (partes da tentativa pela placa)."""
    for path in folder.iterdir():
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()


def _prune(folder: Path) -> None:
    """Guarda só os quadros mais recentes."""
    stills = sorted(folder.glob("*.png"), key=lambda path: path.stat().st_mtime, reverse=True)
    for old in stills[MAX_CACHED_STILLS:]:
        with contextlib.suppress(OSError):
            old.unlink()


__all__ = ["FFmpegRenderer", "_seconds", "_tempo", "build_args", "build_graph"]
