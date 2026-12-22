"""Conferência das tabelas de cores ``.cube``."""

import pytest

from app.application.use_cases.luts import check_lut_file
from app.domain.errors import DomainValidationError
from app.domain.timeline.cube import check_cube


def rows(size):
    steps = [i / (size - 1) for i in range(size)]
    return "".join(f"{r:.4f} {g:.4f} {b:.4f}\n" for b in steps for g in steps for r in steps)


def test_a_complete_table_is_accepted():
    text = '\ufeff# comentário\nTITLE "Pôr do sol"\nLUT_3D_SIZE 3\nDOMAIN_MIN 0 0 0\n\n' + rows(3)
    assert check_cube(text) == 3


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "não é uma tabela"),
        ("LUT_1D_SIZE 4\n0 0 0\n", "1D"),
        ("LUT_3D_SIZE 1\n", "tamanho inválido"),
        ("LUT_3D_SIZE 999999\n", "tamanho inválido"),
        ("LUT_3D_SIZE 3\n" + rows(2), "incompleta: 8 de 27"),
        ("LUT_3D_SIZE 2\n0 0\n", "linha 2"),
        ("LUT_3D_SIZE 2\n0 0 nan\n", "linha 2"),
        ("LUT_3D_SIZE 2\nfile=C:/x.cube\n", "linha 2"),
    ],
)
def test_what_is_wrong_is_said(text, message):
    with pytest.raises(DomainValidationError, match=message):
        check_cube(text)


def test_the_file_name_is_in_the_message(tmp_path):
    bad = tmp_path / "ruim.cube"
    bad.write_bytes(b"\x00\xff\x10")
    for path in (bad, tmp_path / "sumiu.cube", tmp_path / "foto.png"):
        with pytest.raises(DomainValidationError, match=path.name):
            check_lut_file(path)
