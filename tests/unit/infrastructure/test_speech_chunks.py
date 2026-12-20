"""Cortes do áudio para o Whisper e volta dos tempos para a gravação."""

import itertools
import re

import pytest

from app.infrastructure.ffmpeg.speech_chunks import (
    Chunk,
    ChunkParams,
    parse_levels,
    plan_chunks,
    to_source_time,
    whisper_graph,
)


def levels(seconds, quiet=(), dip=()):
    out = []
    for i in range(round(seconds * 10)):
        t = i / 10
        if any(a <= t < b for a, b in quiet):
            out.append(-80.0)
        elif any(abs(t - d) < 0.05 for d in dip):
            out.append(-35.0)  # pausa entre palavras, com o jogo ao fundo
        else:
            out.append(-20.0)
    return out


def test_cuts_at_the_quietest_point_and_never_past_28_seconds():
    chunks = plan_chunks(levels(70, dip=[17.0, 40.0]), 70.0)
    assert [c.end for c in chunks[:2]] == [pytest.approx(17.05), pytest.approx(40.05)]
    assert all(c.length <= 28.0 + 1e-9 for c in chunks)
    assert chunks[-1].end == 70.0
    assert all(a.end == b.start for a, b in itertools.pairwise(chunks))


def test_silent_pieces_are_skipped_and_sound_starts_with_a_short_lead_in():
    chunks = plan_chunks(levels(80, quiet=[(0, 5), (25, 60)]), 80.0)
    assert chunks[0].start == pytest.approx(4.7)
    assert all(not (30 < c.start < 59) for c in chunks)  # silêncio longo: nada transcrito
    assert any(c.start == pytest.approx(59.7) for c in chunks)  # som volta aos 60 s
    assert plan_chunks([-90.0] * 300, 30.0) == []
    assert plan_chunks([], 0.0) == []


def test_missing_levels_fall_back_to_fixed_cuts():
    chunks = plan_chunks([], 60.0, ChunkParams())
    assert [c.end for c in chunks] == [28.0, 56.0, 60.0]


def test_level_lines_are_read_tolerating_silence_values():
    text = (
        "frame:0\nlavfi.astats.Overall.RMS_level=-23.5\nframe:1\n"
        "lavfi.astats.Overall.RMS_level=-inf\nlavfi.astats.Overall.RMS_level=nan\n"
    )
    assert parse_levels(text) == [-23.5, -120.0, -120.0]


def test_graph_splits_pads_and_joins_only_the_chunks():
    chunks = [Chunk(10.0, 20.0), Chunk(20.0, 30.0), Chunk(45.0, 50.0)]
    graph = whisper_graph("[0:1]", chunks, 10.0, "whisper=x")
    assert graph.startswith("[0:1]aresample=16000,aformat=sample_fmts=flt:channel_layouts=mono,")
    assert "asegment=timestamps=10.000|20.000|35.000[g0][g1][g2][g3]" in graph
    assert graph.count("apad=whole_len=480000") == 3 and "[g2]anullsink" in graph
    assert graph.endswith("[c0][c1][c3]concat=n=3:v=0:a=1,asetnsamples=n=1600:p=0,whisper=x")
    single = whisper_graph("[0:1]", [Chunk(5.0, 9.0)], 5.0, "whisper=x")
    assert "anull[g0]" in single and not re.search("asegment", single)


def test_times_come_back_from_the_padded_windows():
    chunks = [Chunk(10.0, 20.0), Chunk(45.0, 50.0)]
    assert to_source_time(3.0, chunks) == (0, 13.0)
    assert to_source_time(31.0, chunks) == (1, 46.0)
    assert to_source_time(35.1, chunks) == (1, 50.0)  # dentro da tolerância: fim do trecho
    assert to_source_time(36.0, chunks) is None  # enchimento
    assert to_source_time(61.0, chunks) is None
