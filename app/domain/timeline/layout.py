"""Enquadramento de uma gravação deitada numa tela em pé: "Cheia" (um recorte cobre a tela) ou
"Empilhado" (dois recortes, um em cima do outro: a webcam e o jogo).

Um recorte é medido em décimos de milésimo da imagem, então vale para qualquer resolução. Ele
tem a proporção do lugar onde vai aparecer: nada é esticado. Só "Cheia" pode mostrar mais do que
cabe (até a imagem inteira); o que sobra da tela recebe o fundo borrado. "Cheia" é guardada no
zoom e no foco do clipe, como sempre foi; "Empilhado", em ``Clip.stack``.
"""

from dataclasses import dataclass, replace
from math import ceil, floor

from app.domain.errors import DomainValidationError
from app.domain.timeline.adjustments import CENTER_FOCUS, FIT_ZOOM, ZOOM_RANGE, cover_zoom

SCALE = 10_000  # a largura (ou a altura) inteira da imagem
MIN_SIDE = 400  # 4%: menor que isso é só borrão
SPLIT_RANGE = (150, 850)  # milésimos da altura da tela que ficam para a parte de cima
DEFAULT_SPLIT = 320
SNAP = 250  # 2,5%: perto de cobrir a tela, o recorte cobre (em vez de sobrar um fio)

Size = tuple[int, int]


@dataclass(frozen=True)
class Crop:
    """Um retângulo dentro da imagem."""

    x: int
    y: int
    width: int
    height: int

    def __post_init__(self) -> None:
        values = (self.x, self.y, self.width, self.height)
        if any(isinstance(v, bool) or not isinstance(v, int) for v in values):
            raise DomainValidationError("O recorte precisa de números inteiros")
        if (
            min(self.x, self.y) < 0
            or min(self.width, self.height) < MIN_SIDE
            or self.x + self.width > SCALE
            or self.y + self.height > SCALE
        ):
            raise DomainValidationError("O recorte sai da imagem ou é pequeno demais")

    @property
    def center(self) -> tuple[float, float]:
        return self.x + self.width / 2, self.y + self.height / 2


@dataclass(frozen=True)
class Stack:
    top: Crop
    bottom: Crop
    split: int = DEFAULT_SPLIT

    def __post_init__(self) -> None:
        if not isinstance(self.top, Crop) or not isinstance(self.bottom, Crop):
            raise DomainValidationError("Empilhado precisa de dois recortes")
        low, high = SPLIT_RANGE
        if isinstance(self.split, bool) or not isinstance(self.split, int):
            raise DomainValidationError("A divisão precisa ser um número inteiro")
        if not low <= self.split <= high:
            raise DomainValidationError(f"A divisão vai de {low} a {high}")

    def heights(self, canvas_height: int) -> tuple[int, int]:
        """Altura de cada parte, em pontos da tela (pares, como o vídeo exige)."""
        return split_heights(self.split, canvas_height)


@dataclass(frozen=True)
class Layout:
    """O que a tela de enquadramento escolhe para um clipe."""

    stack: Stack | None = None
    zoom: int = FIT_ZOOM.base
    focus_x: int = CENTER_FOCUS.base
    focus_y: int = CENTER_FOCUS.base
    blur_background: bool = False  # a própria imagem borrada no lugar das bordas pretas


def split_heights(split: int, canvas_height: int) -> tuple[int, int]:
    top = round(canvas_height * split / 2000) * 2
    return top, canvas_height - top


# --- geometria dos recortes ---
def shape_for(region: Size, source: Size) -> float:
    """Largura ÷ altura de um recorte, nas unidades de ``Crop``, para preencher ``region``."""
    return (region[0] / region[1]) * (source[1] / source[0])


def placed(center: tuple[float, float], width: float, shape: float, smallest: float = 0) -> Crop:
    """Recorte com essa proporção, o mais perto possível do pedido, dentro da imagem."""
    lowest = max(smallest, MIN_SIDE, MIN_SIDE * shape)
    highest = min(SCALE, SCALE * shape)
    width = min(max(width, lowest), highest)
    w, h = _side(width), _side(width / shape)
    x = min(max(round(center[0] - w / 2), 0), SCALE - w)
    y = min(max(round(center[1] - h / 2), 0), SCALE - h)
    return Crop(x, y, w, h)


def moved(crop: Crop, dx: float, dy: float) -> Crop:
    return replace(
        crop,
        x=min(max(round(crop.x + dx), 0), SCALE - crop.width),
        y=min(max(round(crop.y + dy), 0), SCALE - crop.height),
    )


def resized(
    crop: Crop,
    corner: tuple[int, int],
    point: tuple[float, float],
    shape: float,
    smallest: float = 0,
) -> Crop:
    """Puxa um canto (−1 ou 1 em cada eixo) até ``point``; o canto oposto não sai do lugar."""
    right, down = corner[0] > 0, corner[1] > 0
    anchor_x = crop.x if right else crop.x + crop.width
    anchor_y = crop.y if down else crop.y + crop.height
    across = max(0.0, (point[0] - anchor_x) * corner[0])
    along = max(0.0, (point[1] - anchor_y) * corner[1])
    room_x = SCALE - anchor_x if right else anchor_x
    room_y = SCALE - anchor_y if down else anchor_y
    lowest = max(smallest, MIN_SIDE, MIN_SIDE * shape)
    width = min(max(across, along * shape, lowest), room_x, room_y * shape)
    if width < lowest:  # encostado na borda, não cabe nem o menor
        return crop
    w, h = min(_side(width), room_x), min(_side(width / shape), room_y)
    return Crop(anchor_x if right else anchor_x - w, anchor_y if down else anchor_y - h, w, h)


def reshaped(crop: Crop, shape: float, keep_height: bool = False) -> Crop:
    """O mesmo lugar com outra proporção (a divisão da tela mudou)."""
    return placed(crop.center, crop.height * shape if keep_height else crop.width, shape)


def _side(value: float) -> int:
    return min(SCALE, max(MIN_SIDE, round(value)))


# --- Cheia: recorte ↔ zoom e foco ---
def smallest_full(source: Size, canvas: Size) -> float:
    """Largura do menor recorte que o zoom máximo permite."""
    return _shown(source, canvas, ZOOM_RANGE[1])[0]


def full_crop(layout: Layout, source: Size, canvas: Size) -> Crop:
    """O que aparece com esse zoom e foco (o que passa da imagem é desconsiderado)."""
    width, height = _shown(source, canvas, layout.zoom)
    x, y = layout.focus_x * SCALE / 1000, layout.focus_y * SCALE / 1000
    return _around((x, y), _side(width), _side(height))


def leaves_bars(crop: Crop, source: Size, canvas: Size) -> bool:
    """O recorte mostra mais do que cabe: sobra tela em cima e embaixo (ou dos lados)."""
    return _reach(crop, shape_for(canvas, source)) > _covering(source, canvas) + SNAP / 2


def resized_full(
    crop: Crop, corner: tuple[int, int], point: tuple[float, float], source: Size, canvas: Size
) -> Crop:
    """Puxa um canto em "Cheia". Até a imagem acabar num dos lados, mantém a proporção da tela;
    daí em diante continua só no outro, até a imagem inteira."""
    shape = shape_for(canvas, source)
    right, down = corner[0] > 0, corner[1] > 0
    anchor_x = crop.x if right else crop.x + crop.width
    anchor_y = crop.y if down else crop.y + crop.height
    room_x = SCALE - anchor_x if right else anchor_x
    room_y = SCALE - anchor_y if down else anchor_y
    across = min(max(0.0, (point[0] - anchor_x) * corner[0]), room_x)
    along = min(max(0.0, (point[1] - anchor_y) * corner[1]), room_y)
    smallest, cover = smallest_full(source, canvas), _covering(source, canvas)
    # o lado que ainda cresce depois de cobrir para na borda; no outro, o canto oposto cede
    room = room_x if shape <= 1 else room_y * shape
    width = min(max(across, along * shape, smallest), room)
    if width < smallest:
        return crop
    if cover < width < cover + SNAP:
        width = cover
    w, h = _side(width), _side(width / shape)
    return _around((anchor_x + corner[0] * w / 2, anchor_y + corner[1] * h / 2), w, h)


def _around(center: tuple[float, float], width: int, height: int) -> Crop:
    x = min(max(round(center[0] - width / 2), 0), SCALE - width)
    y = min(max(round(center[1] - height / 2), 0), SCALE - height)
    return Crop(x, y, width, height)


def _covering(source: Size, canvas: Size) -> float:
    """Largura do maior recorte que ainda cobre a tela."""
    return min(SCALE, SCALE * shape_for(canvas, source))


def _reach(crop: Crop, shape: float) -> float:
    """Largura da tela em unidades da imagem (passa de ``SCALE`` quando sobra dos lados)."""
    return max(crop.width, crop.height * shape)


def full_layout(crop: Crop, source: Size, canvas: Size, blur: bool = True) -> Layout:
    """Zoom e foco que mostram o recorte, sem deixar borda preta por arredondamento.

    ``blur``: fundo borrado quando o recorte não cobre a tela."""
    bars = leaves_bars(crop, source, canvas)
    fit_width = _shown(source, canvas, 100)[0]
    zoom = round(100 * fit_width / _reach(crop, shape_for(canvas, source)))
    lowest = FIT_ZOOM.base if bars else cover_zoom(*source, *canvas)
    zoom = min(max(zoom, lowest), ZOOM_RANGE[1])
    shown = _shown(source, canvas, zoom)
    focus = []
    for center, side in zip(crop.center, shown, strict=True):
        half = side / 2 * 1000 / SCALE
        low, high = ceil(half - 1e-6), floor(1000 - half + 1e-6)
        wanted = round(center * 1000 / SCALE)
        focus.append(min(max(wanted, low), high) if low <= high else CENTER_FOCUS.base)
    return Layout(None, zoom, *focus, blur_background=bars and blur)


def centered_full(source: Size, canvas: Size) -> Layout:
    return Layout(None, cover_zoom(*source, *canvas))


def _shown(source: Size, canvas: Size, zoom: int) -> tuple[float, float]:
    """Parte da imagem que a tela mostra com esse zoom, nas unidades de ``Crop`` (pode passar
    de ``SCALE``: sobra borda)."""
    scale = min(canvas[0] / source[0], canvas[1] / source[1]) * zoom / 100
    return SCALE * canvas[0] / scale / source[0], SCALE * canvas[1] / scale / source[1]


# --- Empilhado ---
def stack_shapes(split: int, source: Size, canvas: Size) -> tuple[float, float]:
    top, bottom = split_heights(split, canvas[1])
    return shape_for((canvas[0], top), source), shape_for((canvas[0], bottom), source)


def first_stack(source: Size, canvas: Size, center: tuple[float, float]) -> Stack:
    """Ponto de partida: a webcam no canto de cima à esquerda e o jogo, na altura toda, em
    volta de ``center``. O usuário ajusta."""
    top, bottom = stack_shapes(DEFAULT_SPLIT, source, canvas)
    return Stack(placed((0, 0), SCALE * 0.28, top), placed(center, SCALE, bottom))


def with_split(stack: Stack, split: int, source: Size, canvas: Size) -> Stack:
    """Outra divisão: a webcam mantém a largura e o jogo, a altura."""
    split = min(max(split, SPLIT_RANGE[0]), SPLIT_RANGE[1])
    top, bottom = stack_shapes(split, source, canvas)
    return Stack(reshaped(stack.top, top), reshaped(stack.bottom, bottom, True), split)
