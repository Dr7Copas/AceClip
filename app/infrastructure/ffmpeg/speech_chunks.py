"""Corta o áudio em trechos de até 28 s nos pontos mais baixos e monta o grafo do Whisper.

Medido na Etapa 4.7: o filtro ``whisper`` transcreve em janelas fixas (``queue``, 3 s por
padrão), que cortam palavras e frases no meio. Com janelas de 30 s, um trecho que começa em
silêncio e termina em fala perde a fala. Aqui cada trecho começa logo antes do som, termina
no ponto mais baixo e é completado com silêncio até 30 s: com ``queue=30`` o Whisper recebe
exatamente um trecho por vez, e os tempos voltam para a gravação pela posição do trecho.
"""

import itertools
from dataclasses import dataclass

LEVEL_STEP = 0.1  # segundos por medida de nível (1600 amostras a 16 kHz)
WINDOW = 30  # segundos que o Whisper analisa de uma vez
SAMPLE_RATE = 16000
LEVEL_KEY = "lavfi.astats.Overall.RMS_level"


@dataclass(frozen=True, slots=True)
class ChunkParams:
    max_seconds: float = 28.0
    min_seconds: float = 12.0  # não corta antes disso (evita trechos curtos sem contexto)
    silent_db: float = -45.0  # abaixo disso o trecho inteiro é tratado como silêncio
    lead_in: float = 0.3  # segundos mantidos antes do primeiro som


@dataclass(frozen=True, slots=True)
class Chunk:
    start: float
    end: float

    @property
    def length(self) -> float:
        return self.end - self.start


def level_filter(destination: str) -> str:
    """Filtro que grava o nível (dB RMS) de cada 0,1 s do áudio já misturado em mono."""
    return (
        f"aresample={SAMPLE_RATE},aformat=channel_layouts=mono,"
        f"asetnsamples=n={int(SAMPLE_RATE * LEVEL_STEP)}:p=0,"
        "astats=metadata=1:reset=1:measure_overall=RMS_level:measure_perchannel=none,"
        f"ametadata=print:key={LEVEL_KEY}:file={destination}"
    )


def parse_levels(text: str) -> list[float]:
    levels = []
    for line in text.splitlines():
        key, _, value = line.partition("=")
        if key == LEVEL_KEY:
            try:
                number = float(value)
            except ValueError:
                number = -120.0
            levels.append(number if number == number and number > -120 else -120.0)
    return levels


def plan_chunks(
    levels: list[float], duration: float, params: ChunkParams | None = None
) -> list[Chunk]:
    """Trechos com som, em ordem, cada um com no máximo ``max_seconds``."""
    params = params or ChunkParams()
    if duration <= 0:
        return []
    cuts = [0.0]
    while duration - cuts[-1] > params.max_seconds:
        first = _index(cuts[-1] + params.min_seconds)
        last = max(first + 1, _index(cuts[-1] + params.max_seconds))
        window = levels[first:last]
        if not window:  # níveis acabaram antes da duração (medida incompleta): corte fixo
            cuts.append(cuts[-1] + params.max_seconds)
            continue
        lowest = min(range(len(window)), key=window.__getitem__)
        cuts.append(round((first + lowest + 0.5) * LEVEL_STEP, 3))
    cuts.append(duration)
    chunks = []
    for start, end in itertools.pairwise(cuts):
        piece = levels[_index(start) : max(_index(start) + 1, _index(end))]
        loud = [i for i, level in enumerate(piece) if level > params.silent_db]
        if piece and not loud:
            continue
        begin = (_index(start) + loud[0]) * LEVEL_STEP - params.lead_in if loud else start
        chunks.append(Chunk(round(max(start, begin), 3), round(end, 3)))
    return [c for c in chunks if c.length > 0.05]


def whisper_graph(inputs: str, chunks: list[Chunk], offset: float, whisper: str) -> str:
    """Grafo: separa os ``chunks`` (tempos da gravação; a entrada começa em ``offset``),
    completa cada um até 30 s e passa tudo, em sequência, ao filtro ``whisper``."""
    points: list[float] = []
    outputs: list[int] = []  # saída do asegment que corresponde a cada trecho
    for chunk in chunks:
        start, end = chunk.start - offset, chunk.end - offset
        if start > 1e-3 and (not points or start - points[-1] > 1e-3):
            points.append(start)
        outputs.append(len(points))
        points.append(end)
    points.pop()  # o fim do último trecho é o fim da entrada (-t)
    count = len(points) + 1
    labels = "".join(f"[g{i}]" for i in range(count))
    stamps = "|".join(f"{p:.3f}" for p in points)
    split = f"asegment=timestamps={stamps}{labels}" if points else "anull[g0]"
    parts = [
        f"{inputs}aresample={SAMPLE_RATE},aformat=sample_fmts=flt:channel_layouts=mono,{split}"
    ]
    for index in range(count):
        if index in outputs:
            parts.append(
                f"[g{index}]asetpts=PTS-STARTPTS,apad=whole_len={WINDOW * SAMPLE_RATE}[c{index}]"
            )
        else:
            parts.append(f"[g{index}]anullsink")
    joined = "".join(f"[c{index}]" for index in outputs)
    parts.append(
        f"{joined}concat=n={len(outputs)}:v=0:a=1,"
        f"asetnsamples=n={int(SAMPLE_RATE * LEVEL_STEP)}:p=0,{whisper}"
    )
    return ";".join(parts)


def to_source_time(
    seconds: float, chunks: list[Chunk], tolerance: float = 0.2
) -> tuple[int, float] | None:
    """Tempo na sequência de janelas de 30 s → (trecho, tempo na gravação).

    ``None`` quando cai no silêncio de enchimento (texto inventado pelo modelo)."""
    index = int(seconds // WINDOW)
    if not 0 <= index < len(chunks):
        return None
    inside = seconds - index * WINDOW
    if inside > chunks[index].length + tolerance:
        return None
    return index, chunks[index].start + min(inside, chunks[index].length)


def _index(seconds: float) -> int:
    return max(0, round(seconds / LEVEL_STEP))
