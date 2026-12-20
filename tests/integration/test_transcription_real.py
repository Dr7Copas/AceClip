"""Whisper real (FFmpeg + modelo instalado) com fala sintética do Windows.

Pulado sem FFmpeg, sem o modelo (que não vai para o Git) ou sem a voz pt-BR do Windows.
"""

import os
import subprocess
from fractions import Fraction

import pytest

from app.core.bootstrap import model_manager
from app.domain.highlights import normalize_text, score_speech
from app.domain.models import WHISPER_TURBO
from app.infrastructure.ffmpeg import (
    FFmpegNotFoundError,
    FFmpegTranscriber,
    FFprobeMediaProber,
    find_ffmpeg,
)
from app.infrastructure.filesystem import paths_under

pytestmark = pytest.mark.integration

FALA = "Boa! Nossa, que jogada! Eu não acredito que deu certo."


@pytest.fixture(scope="module")
def binaries():
    try:
        return find_ffmpeg().binaries
    except FFmpegNotFoundError as error:
        pytest.skip(f"FFmpeg indisponível: {error}")


def speech(folder, text):
    if os.name != "nt":
        pytest.skip("voz sintética do Windows indisponível")
    wav = folder / "fala.wav"
    script = (
        "Add-Type -AssemblyName System.Speech;"
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
        "$v = $s.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -eq 'pt-BR' };"
        "if (-not $v) { exit 3 };"
        "$s.SelectVoice($v[0].VoiceInfo.Name); $s.SetOutputToWaveFile($env:ACECLIP_WAV);"
        "$s.Speak($env:ACECLIP_FALA); $s.Dispose()"
    )
    env = {**os.environ, "ACECLIP_WAV": str(wav), "ACECLIP_FALA": text}
    result = subprocess.run(["powershell", "-NoProfile", "-Command", script], env=env,
                            capture_output=True, timeout=60)  # fmt: skip
    if result.returncode != 0 or not wav.exists():
        pytest.skip("voz pt-BR do Windows indisponível")
    return wav


def test_real_whisper_transcribes_and_finds_the_reaction(binaries, tmp_path):
    model = model_manager(os.environ, paths_under(tmp_path / "home")).path(WHISPER_TURBO)
    if model is None:
        pytest.skip("modelo do Whisper não instalado")
    # pasta com acento, espaço, vírgula e apóstrofo (o whisper.cpp não abre caminhos com acento)
    folder = tmp_path / "pasta com espaço, ç e 'aspas'"
    folder.mkdir()
    linked = folder / "modelo's.bin"
    try:
        os.link(model, linked)  # sem copiar 574 MB
    except OSError:
        pytest.skip("não foi possível criar o link para o modelo")
    wav = speech(tmp_path, FALA)
    media = tmp_path / "jogo.m4a"
    subprocess.run([str(binaries.ffmpeg), "-v", "error", "-y", "-f", "lavfi", "-i",
                    "anullsrc=r=48000:cl=stereo:d=5", "-i", str(wav), "-filter_complex",
                    "[0][1]concat=n=2:v=0:a=1", "-c:a", "aac", str(media)],
                   check=True, capture_output=True, timeout=60)  # fmt: skip
    source = FFprobeMediaProber(binaries.ffprobe).probe(media)

    transcript = FFmpegTranscriber(binaries.ffmpeg, linked, tmp_path / "cache").transcribe(source)

    text = normalize_text(" ".join(s.text for s in transcript.segments))
    assert "nossa" in text and "acredito" in text
    # a fala começa aos 5 s; o Whisper adianta os tempos em até ~2 s (medido)
    assert transcript.segments[0].start >= 2.5
    (best, *_rest) = score_speech(transcript, float(source.info.duration))
    assert best.peak >= Fraction(5, 2) and "nossa" in normalize_text(best.reasons[0])
