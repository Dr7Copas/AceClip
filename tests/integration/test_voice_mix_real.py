"""Música e voz medidas no arquivo exportado: quanto a música desce, quando, e o nível de cada
frase. A voz é um tom de 3 kHz e a música um de 200 Hz, para medir uma sem a outra."""

from array import array
from fractions import Fraction
from itertools import pairwise
from math import log10

import pytest
from tests.integration.test_render_real import binaries, export, make, project_with
from tests.integration.test_silence_cut_real import cut_silences, raw

from app.application.commands.timeline import AddAudioAtCursor, SetSpeed, execute
from app.application.use_cases.silence_cut import level_keys
from app.application.use_cases.voice_mix import (
    MixSettings,
    TrackRole,
    mix_tracks,
    plan_voice_mix,
)
from app.domain.project import FrameRate, Resolution
from app.domain.voice import DuckSettings
from app.infrastructure.ffmpeg import FFmpegWaveforms, FFprobeMediaProber

__all__ = ["binaries", "make"]  # fixtures reaproveitadas
pytestmark = pytest.mark.integration
PERIOD, SPEECH = 2.5, 1.0  # fala no primeiro segundo de cada 2,5 s
WINDOW = 0.02  # segundos por medida


def recording(make, seconds, loudness="1"):
    spoken = f"if(lt(mod(t,{PERIOD}),{SPEECH}),{loudness},0)"
    return make(
        "fala.mkv", "-f", "lavfi", "-i", f"color=c=gray:size=320x180:rate=30:d={seconds}",
        "-f", "lavfi", "-i",
        f"sine=frequency=3000:sample_rate=48000,volume='{spoken}':eval=frame",
        "-t", str(seconds), "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-c:a", "pcm_s16le",
    )  # fmt: skip


def build(binaries, make, seconds, loudness="1", music=False):
    source = recording(make, seconds, loudness)
    project = project_with(
        binaries, [(source, round(seconds * 30))], rate=FrameRate.FPS_30,
        resolution=Resolution.HD_720,
    )  # fmt: skip
    if music:
        song = make("musica.wav", "-f", "lavfi", "-i", "sine=frequency=200:sample_rate=48000",
                    "-t", str(seconds * 2))  # fmt: skip
        added = FFprobeMediaProber(binaries.ffprobe).probe(song)
        project.add_media(added)
        execute(project, AddAudioAtCursor(added.media_id, 0))
        execute(project, SetSpeed(project.timeline.tracks[-1].clips[0].clip_id, Fraction(3, 2)))
    return project


def mix(binaries, project, tmp_path, **choices):
    roles = {track.track_id: track.role for track in mix_tracks(project)}
    voices = {track_id for track_id, role in roles.items() if role is TrackRole.VOICE}
    waves = FFmpegWaveforms(binaries.ffmpeg, tmp_path / "cache")
    levels = {
        key: waves.peaks(project.media_by_id[key[0]], key[1])
        for key in level_keys(project.timeline, voices)
    }
    result = plan_voice_mix(project, levels, MixSettings(roles, **choices))
    project.set_timeline(result.timeline)
    return result


def loudness(binaries, path, filters):
    """Nível (dB) de cada ``WINDOW`` segundos do arquivo."""
    samples = array("h", raw(binaries, path, "-af", filters, "-ac", "1", "-ar", "8000",
                             "-f", "s16le"))  # fmt: skip
    size = round(8000 * WINDOW)
    result = []
    for start in range(0, len(samples) - size + 1, size):
        power = sum(v * v for v in samples[start : start + size]) / size
        result.append(10 * log10(max(power, 1) / 32768**2))
    return result


def music_level(binaries, path):
    return loudness(binaries, path, ",".join(["lowpass=f=400"] * 3))


def voice_level(binaries, path):
    return loudness(binaries, path, ",".join(["highpass=f=1500"] * 3))


def at(levels, second):
    return levels[round(second / WINDOW)]


def test_music_goes_down_for_every_phrase_and_comes_back(binaries, make, tmp_path):
    count = 40  # 160 keyframes: mais do que o FFmpeg aceitava em ``if`` encadeados
    project = build(binaries, make, count * PERIOD, music=True)
    duck = DuckSettings(amount_db=12, down_ms=300, up_ms=600, pause_ms=1000)
    result = mix(binaries, project, tmp_path, duck=duck)
    assert len(result.lowered) == count
    assert len(project.timeline.tracks[-1].clips[0].volume.keyframes) > 150

    levels = music_level(binaries, export(binaries, project, tmp_path / "saida.mp4"))
    full = at(levels, 2.0)  # 0,4 s depois de voltar, antes da próxima descida
    for number in range(count):
        start = number * PERIOD
        for inside in (0.05, 0.5, 0.95):  # já embaixo quando a fala começa
            assert at(levels, start + inside) - full == pytest.approx(-12, abs=0.7)
        assert at(levels, start + 1.85) == pytest.approx(full, abs=0.7)
    steps = [abs(b - a) for a, b in pairwise(levels[5:-4])]
    assert max(steps) < 3  # rampa, sem salto (12 dB em 0,3 s)


def test_silences_can_be_cut_after_lowering(binaries, make, tmp_path):
    project = build(binaries, make, 40 * PERIOD, music=True)
    mix(binaries, project, tmp_path, duck=DuckSettings())
    voice = next(t.name for t in mix_tracks(project) if t.role is TrackRole.VOICE)
    assert len(cut_silences(binaries, project, tmp_path, voice)) == 40
    output = export(binaries, project, tmp_path / "saida.mp4")
    # a música solta não é cortada junto: aqui só se confere que exporta e a voz fica inteira
    levels = voice_level(binaries, output)
    assert sum(level > -40 for level in levels) * WINDOW == pytest.approx(40 * SPEECH, abs=3)


def test_phrases_end_at_the_same_level_except_the_ones_out_of_reach(binaries, make, tmp_path):
    # -21, -27 e -45 dB no arquivo: a do meio pode dobrar, a mais baixa não chega
    number = f"mod(floor(t/{PERIOD}),3)"
    project = build(binaries, make, 9 * PERIOD, f"if(lt({number},1),1,if(lt({number},2),0.5,0.1))")
    before = voice_level(binaries, export(binaries, project, tmp_path / "antes.mp4"))
    result = mix(binaries, project, tmp_path, duck=None, level=True, threshold_db=-45)
    assert result.phrases == 9 and result.limited == 3
    after = voice_level(binaries, export(binaries, project, tmp_path / "depois.mp4"))

    def phrase(levels, index):
        return at(levels, index * PERIOD + 0.5)

    assert phrase(before, 0) - phrase(before, 1) == pytest.approx(6, abs=0.5)
    for index in range(0, 9, 3):
        assert phrase(after, index) == pytest.approx(phrase(after, index + 1), abs=1)
        gained = phrase(after, index + 2) - phrase(before, index + 2)
        assert gained == pytest.approx(6, abs=0.5)  # o máximo de 200%
    assert max(after) < -3  # nada estoura
