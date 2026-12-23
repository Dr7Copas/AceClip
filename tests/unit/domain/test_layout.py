"""Recortes da tela de enquadramento: proporção, limites e a ida e volta com zoom e foco."""

import pytest

from app.domain.errors import DomainValidationError
from app.domain.timeline.layout import (
    SCALE,
    Crop,
    Layout,
    Stack,
    centered_full,
    first_stack,
    full_crop,
    full_layout,
    moved,
    placed,
    resized,
    shape_for,
    smallest_full,
    stack_shapes,
    with_split,
)

SOURCE, CANVAS = (1920, 1080), (1080, 1920)


def ratio(crop, source=SOURCE):
    return (crop.width * source[0]) / (crop.height * source[1])


@pytest.mark.parametrize(
    "values", [(-1, 0, 500, 500), (0, 0, 399, 500), (9600, 0, 500, 500), (0, 0, 500, 10_001)]
)
def test_a_crop_never_leaves_the_picture(values):
    with pytest.raises(DomainValidationError):
        Crop(*values)


def test_full_covers_the_canvas_and_comes_back_the_same():
    layout = centered_full(SOURCE, CANVAS)
    crop = full_crop(layout, SOURCE, CANVAS)
    assert crop.height >= SCALE - 40 and abs(ratio(crop) - 9 / 16) < 0.002
    for source in (SOURCE, (1280, 720), (2560, 1440), (1080, 1920), (1440, 1080)):
        start = full_crop(centered_full(source, CANVAS), source, CANVAS)
        for x in (0, 1234, SCALE):
            wanted = moved(start, x - start.x, 0)
            again = full_crop(full_layout(wanted, source, CANVAS), source, CANVAS)
            assert abs(again.x - wanted.x) <= 30 and abs(again.width - wanted.width) <= 40


@pytest.mark.parametrize("source", [SOURCE, (1280, 720), (1920, 1200), (1440, 1080)])
@pytest.mark.parametrize("x", [0, 777, SCALE])
def test_full_never_shows_a_black_edge(source, x):
    crop = moved(full_crop(centered_full(source, CANVAS), source, CANVAS), x - SCALE, 0)
    layout = full_layout(crop, source, CANVAS)
    scale = min(CANVAS[0] / source[0], CANVAS[1] / source[1]) * layout.zoom / 100
    for side, canvas, focus in zip(source, CANVAS, (layout.focus_x, layout.focus_y), strict=True):
        half = canvas / 2 / scale
        assert focus / 1000 * side - half > -1 and focus / 1000 * side + half < side + 1


def test_moving_stops_at_the_edges():
    crop = Crop(1000, 1000, 2000, 2000)
    assert moved(crop, -5000, 99_999) == Crop(0, 8000, 2000, 2000)


@pytest.mark.parametrize("corner", [(-1, -1), (1, -1), (-1, 1), (1, 1)])
def test_pulling_a_corner_keeps_the_shape_and_the_opposite_corner(corner):
    shape = shape_for((1080, 614), SOURCE)
    crop = placed((5000, 5000), 3000, shape)
    point = (5000 + corner[0] * 2500, 5000 + corner[1] * 2500)
    bigger = resized(crop, corner, point, shape)
    assert bigger.width > crop.width and abs(ratio(bigger) - 1080 / 614) < 0.01
    fixed_x = (crop.x, crop.x + crop.width)[corner[0] < 0]
    fixed_y = (crop.y, crop.y + crop.height)[corner[1] < 0]
    assert fixed_x == (bigger.x, bigger.x + bigger.width)[corner[0] < 0]
    assert fixed_y == (bigger.y, bigger.y + bigger.height)[corner[1] < 0]
    far = resized(crop, corner, (corner[0] * 99_999, corner[1] * 99_999), shape)
    assert abs(ratio(far) - 1080 / 614) < 0.01  # parou na borda, sem deformar
    tiny = resized(crop, corner, (fixed_x, fixed_y), shape)
    assert tiny.width < crop.width and min(tiny.width, tiny.height) >= 400


def test_full_stops_at_the_maximum_zoom():
    shape = shape_for(CANVAS, SOURCE)
    crop = full_crop(centered_full(SOURCE, CANVAS), SOURCE, CANVAS)
    least = resized(crop, (1, 1), (crop.x, crop.y), shape, smallest_full(SOURCE, CANVAS))
    assert full_layout(least, SOURCE, CANVAS).zoom == 400


def test_stack_parts_have_the_shape_of_their_place():
    stack = first_stack(SOURCE, CANVAS, (5000, 5000))
    for split in (150, 320, 500, 850):
        stack = with_split(stack, split, SOURCE, CANVAS)
        top, bottom = stack.heights(1920)
        assert top + bottom == 1920 and top % 2 == bottom % 2 == 0
        assert abs(ratio(stack.top) - 1080 / top) < 0.02 * 1080 / top
        assert abs(ratio(stack.bottom) - 1080 / bottom) < 0.02 * 1080 / bottom
    assert with_split(stack, 5, SOURCE, CANVAS).split == 150


def test_the_game_keeps_the_whole_height_when_the_split_moves():
    stack = first_stack(SOURCE, CANVAS, (5000, 5000))
    assert with_split(stack, 400, SOURCE, CANVAS).bottom.height == SCALE
    assert stack_shapes(320, SOURCE, CANVAS)[0] > stack_shapes(500, SOURCE, CANVAS)[0]


@pytest.mark.parametrize("split", [149, 851, 300.0, True])
def test_split_has_limits(split):
    crop = Crop(0, 0, 1000, 1000)
    with pytest.raises(DomainValidationError):
        Stack(crop, crop, split)


def test_a_clip_that_shows_everything_gets_a_crop_inside_the_picture():
    crop = full_crop(Layout(), SOURCE, CANVAS)  # zoom 100%, com bordas
    assert crop.height == SCALE and abs(ratio(crop) - 9 / 16) < 0.002
