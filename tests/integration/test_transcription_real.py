"""Whisper real (FFmpeg + modelo instalado) com fala sintética do Windows.

Pulado sem FFmpeg, sem o modelo (que não vai para o Git) ou sem a voz pt-BR do Windows.
"""

import itertools
import os
import re
import subprocess
from fractions import Fraction

import pytest

from app.core.bootstrap import library_folder, model_manager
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


FRASES = "Agora vamos atravessar a ponte e procurar a chave do portão antes que a noite chegue."


def test_speech_after_long_silence_and_across_cuts_keeps_words_and_times(binaries, tmp_path):
    """Duas falas: uma aos 5 s e outra aos 50 s, depois de 25 s de silêncio (antes da 4.7 a
    janela fixa de 30 s perdia a segunda). Mais de 28 s no total: há corte entre elas, e o
    grupo de 1 trecho por chamada exercita o -ss de cada grupo."""
    model = model_manager(os.environ, paths_under(tmp_path / "home")).path(WHISPER_TURBO)
    if model is None:
        pytest.skip("modelo do Whisper não instalado")
    wav = speech(tmp_path, FRASES)
    media = tmp_path / "duas falas.m4a"
    subprocess.run([str(binaries.ffmpeg), "-v", "error", "-y", "-i", str(wav), "-filter_complex",
                    "[0]aresample=48000,asplit[a][b];[a]adelay=5000:all=1[x];"
                    "[b]adelay=50000:all=1[y];[x][y]amix=inputs=2:normalize=0,apad=whole_dur=70",
                    "-c:a", "aac", str(media)],
                   check=True, capture_output=True, timeout=60)  # fmt: skip
    onsets = sound_onsets(binaries, wav)
    source = FFprobeMediaProber(binaries.ffprobe).probe(media)

    transcriber = FFmpegTranscriber(binaries.ffmpeg, model, tmp_path / "cache", group_chunks=1)
    transcript = transcriber.transcribe(source)

    words = [w for s in transcript.segments for w in s.words]
    for offset in (5.0, 50.0):
        copy = [w for w in words if offset - 1 <= w.start < offset + 20]
        text = normalize_text(" ".join(w.text for w in copy))
        assert "ponte" in text and "chave" in text and "noite" in text, (offset, text)
        first = copy[0]  # "Agora": começa no primeiro som da fala
        assert abs(first.start - (offset + onsets[0])) < 0.6, (offset, first)
        assert all(a.start <= b.start for a, b in itertools.pairwise(copy))
    assert not any(25 < w.start < 49 for w in words)  # nada inventado no silêncio


MUSIC = "handpress/lobby_music.ogg"


def test_speech_after_background_sound_is_not_early_in_the_captions(binaries, tmp_path):
    """12 s de música antes da fala: sem o acerto, a primeira palavra sai no começo."""
    model = model_manager(os.environ, paths_under(tmp_path / "home")).path(WHISPER_TURBO)
    if model is None:
        pytest.skip("modelo do Whisper não instalado")
    wav = speech(tmp_path, FRASES)
    media = tmp_path / "som antes.m4a"
    subprocess.run([str(binaries.ffmpeg), "-v", "error", "-y", "-i", str(wav),
                    "-stream_loop", "-1", "-i", str(library_folder() / "sounds" / MUSIC),
                    "-filter_complex",
                    "[1]aformat=sample_rates=48000:channel_layouts=mono,volume=0.5,atrim=0:20[n];"
                    "[0]aresample=48000,adelay=12000:all=1[v];"
                    "[n][v]amix=inputs=2:normalize=0:duration=longest",
                    "-c:a", "aac", str(media)],
                   check=True, capture_output=True, timeout=60)  # fmt: skip
    source = FFprobeMediaProber(binaries.ffprobe).probe(media)
    transcriber = FFmpegTranscriber(binaries.ffmpeg, model, tmp_path / "cache")
    before = transcriber.transcribe(source)
    after = transcriber.align(source, before, [(0.0, 60.0)])
    old, new = ([w for s in t.segments for w in s.words] for t in (before, after))
    truth = 12 + sound_onsets(binaries, wav)[0]
    assert before.doubtful and truth - old[0].start > 3  # o defeito existe neste som
    assert abs(new[0].start - truth) < 0.6
    assert [w.text for w in new] == [w.text for w in old]


def sound_onsets(binaries, wav):
    result = subprocess.run([str(binaries.ffmpeg), "-hide_banner", "-nostats", "-i", str(wav),
                             "-af", "silencedetect=n=-40dB:d=0.25", "-f", "null", "-"],
                            capture_output=True, text=True, timeout=60)  # fmt: skip
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", result.stderr)]
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", result.stderr)]
    first = 0.0 if not starts or starts[0] > 0.05 else ends[0]
    return [first, *ends]


HISTORIA = (
    "O cavaleiro chegou ao castelo antes do amanhecer. "
    "Ele procurou a espada perto da fonte antiga. "
    "Depois atravessou a floresta escura com o lobo cinzento. "
    "No caminho encontrou um mercador vendendo maçãs vermelhas. "
    "O dragão dormia na montanha coberta de neve. "
    "A princesa estudava mapas na biblioteca da torre. "
    "Um ferreiro consertava armaduras na vila do rio. "
    "Quando a lua apareceu, todos voltaram para a taverna."
)
CHAVES = ["cavaleiro", "espada", "floresta", "mercador", "dragao", "princesa", "ferreiro",
          "taverna"]  # fmt: skip


def test_cut_inside_long_speech_keeps_every_word_once_and_in_order(binaries, tmp_path):
    """Fala contínua de mais de 28 s: o corte cai no meio da conversa (no ponto mais baixo)."""
    model = model_manager(os.environ, paths_under(tmp_path / "home")).path(WHISPER_TURBO)
    if model is None:
        pytest.skip("modelo do Whisper não instalado")
    wav = speech(tmp_path, HISTORIA)
    source = FFprobeMediaProber(binaries.ffprobe).probe(wav)
    assert float(source.info.duration) > 30  # precisa de pelo menos um corte

    transcript = FFmpegTranscriber(binaries.ffmpeg, model, tmp_path / "cache").transcribe(source)

    words = [normalize_text(w.text) for s in transcript.segments for w in s.words]
    positions = [[i for i, w in enumerate(words) if key in w] for key in CHAVES]
    assert all(len(found) == 1 for found in positions), list(zip(CHAVES, positions, strict=True))
    assert [found[0] for found in positions] == sorted(found[0] for found in positions)
    starts = [w.start for s in transcript.segments for w in s.words]
    assert starts == sorted(starts)
