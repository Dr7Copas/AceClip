"""Escolha do codificador na exportação (Etapa 7.2), com um FFmpeg falso: a placa só com a
preferência ligada e um teste de verdade na resolução do vídeo; parte que falha pela placa
refaz o vídeo inteiro pelo processador; cancelar nunca vira plano B."""

from pathlib import Path

import pytest
from tests.unit.infrastructure.test_render import plan

from app.domain.export.plan import RenderError
from app.infrastructure.ffmpeg import CommandResult, FFmpegRenderer


class Fake:
    """Runner (testes curtos) e streamer (partes e junção) do FFmpeg."""

    def __init__(self, card_ok=True, fail_card_parts=False, fail_audio=False, cancel=False):
        self.card_ok, self.fail_card_parts = card_ok, fail_card_parts
        self.fail_audio, self.cancel = fail_audio, cancel
        self.tests, self.steps = [], []

    def runner(self, args, timeout, check_cancelled=None):
        self.tests.append(args)
        nvenc = "h264_nvenc" in args
        return CommandResult(0 if self.card_ok or not nvenc else 1, "", "")

    def streamer(self, args, on_line, check_cancelled=None, cwd=None):
        self.steps.append(args)
        if "h264_nvenc" in args and self.cancel:
            raise KeyboardInterrupt  # o cancelamento do app chega como exceção própria
        Path(args[-1]).write_bytes(b"video")  # partes, áudio e junção: caminhos absolutos
        if "h264_nvenc" in args and self.fail_card_parts:
            return CommandResult(1, "", "OpenEncodeSessionEx failed: out of memory")
        if "pcm_f32le" in args and self.fail_audio:
            return CommandResult(1, "", "áudio quebrado")
        return CommandResult(0, "", "")

    def codecs(self):
        return [a[a.index("-c:v") + 1] for a in self.steps if "-c:v" in a and "copy" not in a]


def renderer(fake, use_gpu=True):
    return FFmpegRenderer(
        Path("ffmpeg.exe"), runner=fake.runner, streamer=fake.streamer, use_gpu=lambda: use_gpu
    )


def card_tests(fake):
    return [a for a in fake.tests if "h264_nvenc" in a]


def test_card_off_uses_the_processor_without_testing_the_card(tmp_path):
    fake = Fake()
    note = renderer(fake, use_gpu=False).render(plan(), tmp_path / "o.mp4", print, lambda: None)
    assert note == "pelo processador" and set(fake.codecs()) == {"libx264"}
    assert card_tests(fake) == []


def test_card_on_is_tested_at_the_video_size_once_per_session(tmp_path):
    fake = Fake()
    engine = renderer(fake)
    for name in ("a.mp4", "b.mp4"):
        note = engine.render(plan(), tmp_path / name, lambda f: None, lambda: None)
        assert note == "pela placa de vídeo"
    assert set(fake.codecs()) == {"h264_nvenc"}
    (test,) = card_tests(fake)
    size = f"{plan().width}x{plan().height}"
    assert any(f"color=s={size}:" in arg for arg in test)
    assert "libx264" in fake.tests[0]  # o processador também é testado: é o plano B


def test_card_that_fails_its_test_falls_back_before_starting(tmp_path):
    fake = Fake(card_ok=False)
    note = renderer(fake).render(plan(), tmp_path / "o.mp4", lambda f: None, lambda: None)
    assert note == "pelo processador" and set(fake.codecs()) == {"libx264"}


def test_a_part_failing_on_the_card_redoes_everything_on_the_processor(tmp_path):
    fake = Fake(fail_card_parts=True)
    output = tmp_path / "o.mp4"
    note = renderer(fake).render(plan(), output, lambda f: None, lambda: None)
    assert note == "pelo processador (a placa de vídeo falhou)"
    assert fake.codecs()[0] == "h264_nvenc" and set(fake.codecs()[1:]) == {"libx264"}
    assert output.read_bytes() == b"video"
    assert [p.name for p in tmp_path.iterdir()] == ["o.mp4"]


def test_cancelling_on_the_card_never_falls_back(tmp_path):
    fake = Fake(cancel=True)
    with pytest.raises(KeyboardInterrupt):
        renderer(fake).render(plan(), tmp_path / "o.mp4", lambda f: None, lambda: None)
    assert set(fake.codecs()) == {"h264_nvenc"} and list(tmp_path.iterdir()) == []


def test_an_audio_failure_is_not_retried_on_the_processor(tmp_path):
    fake = Fake(fail_audio=True)
    with pytest.raises(RenderError, match="áudio"):
        renderer(fake).render(plan(), tmp_path / "o.mp4", lambda f: None, lambda: None)
    assert set(fake.codecs()) == {"h264_nvenc"}


def test_a_card_test_that_did_not_run_is_tried_again(tmp_path):
    from app.infrastructure.ffmpeg import CommandError

    fake, calls = Fake(), []

    def flaky(args, timeout, check_cancelled=None):
        if "h264_nvenc" in args:
            calls.append(args)
            if len(calls) == 1:
                raise CommandError("Tempo limite de 30s excedido")
        return CommandResult(0, "", "")

    engine = FFmpegRenderer(
        Path("ffmpeg.exe"), runner=flaky, streamer=fake.streamer, use_gpu=lambda: True
    )
    first = engine.render(plan(), tmp_path / "a.mp4", lambda f: None, lambda: None)
    second = engine.render(plan(), tmp_path / "b.mp4", lambda f: None, lambda: None)
    assert (first, second) == ("pelo processador", "pela placa de vídeo") and len(calls) == 2
