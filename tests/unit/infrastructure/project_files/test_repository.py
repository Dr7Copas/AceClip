import json
import os
from dataclasses import replace

import pytest

from app.domain.media import (
    MediaFingerprint,
    MediaInfo,
    MediaSource,
    VideoStreamInfo,
    new_media_id,
)
from app.domain.project import AceClipProject
from app.domain.timeline import ClipEffect, EffectKind, Timeline, TransitionKind
from app.infrastructure.project_files import (
    MAX_PROJECT_FILE_BYTES,
    JsonProjectRepository,
    ProjectFormatError,
    ProjectNotFoundError,
    ProjectReadError,
    ProjectStorageError,
    ProjectWriteError,
    encode_project,
)


@pytest.fixture
def repo():
    return JsonProjectRepository()


def test_save_and_load_round_trip(repo, tmp_path, reference_project):
    path = tmp_path / "meu.aceclip"
    repo.save(reference_project, path)
    loaded = repo.load(path)

    assert loaded == reference_project
    assert (loaded.name, loaded.frame_rate, loaded.resolution, loaded.modified_at) == (
        reference_project.name,
        reference_project.frame_rate,
        reference_project.resolution,
        reference_project.modified_at,
    )


def test_saved_document_matches_reference_format(
    reference_v12_project, reference_v12_path, project_dir
):
    """Protege o formato v12: mudar a saída exige nova versão e migração, depois que um
    instalador sair com ele.

    Usa uma pasta de projeto fixa para o caminho relativo não depender da máquina.
    """
    data = encode_project(reference_v12_project, project_dir)
    assert data == reference_v12_path.read_bytes().replace(b"\r\n", b"\n")


def test_reference_v10_loads_with_every_new_field(repo, reference_v10_project, reference_v10_path):
    loaded = repo.open(reference_v10_path).project
    assert loaded.state() == reference_v10_project.state()


def test_reference_v11_loads_with_the_stacked_clip(repo, reference_v11_project, reference_v11_path):
    loaded = repo.open(reference_v11_path).project
    assert loaded.state() == reference_v11_project.state()
    assert next(iter(loaded.timeline.clips())).stack.split == 296


def test_reference_v12_loads_with_the_blurred_background(
    repo, reference_v12_project, reference_v12_path
):
    loaded = repo.load(reference_v12_path)
    assert loaded.state() == reference_v12_project.state()
    assert [c.blur_background for c in loaded.timeline.clips()].count(True) == 1


def test_color_table_is_found_when_the_project_folder_moves(repo, tmp_path, reference_v10_project):
    old = tmp_path / "antes"
    (old / "cores").mkdir(parents=True)
    table = old / "cores" / "filme.cube"
    table.write_text("LUT_3D_SIZE 2", encoding="utf-8")
    video, *others = reference_v10_project.timeline.tracks
    first, *rest = video.clips
    first = replace(first, effects=(ClipEffect(EffectKind.LUT, file=table),))
    timeline = Timeline((replace(video, clips=(first, *rest)), *others))
    repo.save(replace(reference_v10_project, timeline=timeline), old / "p.aceclip")
    old.rename(tmp_path / "depois")
    loaded = repo.load(tmp_path / "depois" / "p.aceclip")
    (effect,) = loaded.timeline.tracks[0].clips[0].effects
    assert effect.file == tmp_path / "depois" / "cores" / "filme.cube"


def test_reference_v9_keeps_the_style_and_the_overlays(
    repo, tmp_path, reference_v9_project, reference_v9_path
):
    loaded = repo.load(reference_v9_path)
    expected = (reference_v9_project.caption_style, reference_v9_project.overlays)
    assert (loaded.caption_style, loaded.overlays) == expected
    repo.save(loaded, tmp_path / "p.aceclip")
    again = repo.load(tmp_path / "p.aceclip")
    assert (again.caption_style, again.overlays) == expected


def test_reference_v7_keeps_the_new_transition_kind(repo, tmp_path, reference_v7_path):
    loaded = repo.load(reference_v7_path)
    first = loaded.timeline.tracks[0].clips[0]
    assert first.transition_out.kind is TransitionKind.FLASH
    repo.save(loaded, tmp_path / "p.aceclip")
    assert repo.load(tmp_path / "p.aceclip").timeline == loaded.timeline


def test_beat_corrections_of_an_old_project_open_and_survive_saving(
    repo, tmp_path, reference_v6_project, reference_v6_path
):
    loaded = repo.load(reference_v6_path)
    assert_same_project(loaded, reference_v6_project)
    assert len(loaded.beat_corrections) == 2
    assert loaded.beat_corrections == reference_v6_project.beat_corrections

    repo.save(loaded, tmp_path / "p.aceclip")

    again = repo.load(tmp_path / "p.aceclip")
    assert again.beat_corrections == reference_v6_project.beat_corrections


def test_reference_v5_loads_with_captions(repo, reference_v5_project, reference_v5_path):
    assert repo.load(reference_v5_path).captions == reference_v5_project.captions


def test_reference_v4_loads_without_captions(repo, reference_v4_project, reference_v4_path):
    loaded = repo.load(reference_v4_path)
    assert_same_project(loaded, reference_v4_project)
    assert loaded.captions == ()


def test_reference_v3_loads_with_neutral_framing(repo, reference_v3_project, reference_v3_path):
    assert_same_project(repo.load(reference_v3_path), reference_v3_project)


def test_reference_v2_loads_exactly(repo, reference_media_project, reference_v2_path):
    loaded = repo.load(reference_v2_path)
    assert_same_project(loaded, reference_media_project)


def test_media_and_timeline_round_trip(repo, tmp_path, reference_media_project):
    path = tmp_path / "Área" / "meu.aceclip"
    path.parent.mkdir()

    repo.save(reference_media_project, path)

    assert_same_project(repo.load(path), reference_media_project)


def test_moved_project_folder_finds_media_by_relative_path(repo, tmp_path):
    old, new = tmp_path / "antigo", tmp_path / "novo"
    (old / "midia").mkdir(parents=True)
    media_file = old / "midia" / "a.mp4"
    media_file.write_bytes(b"12345")
    project = AceClipProject.create("P")
    project.add_media(
        MediaSource(
            new_media_id(),
            media_file,
            MediaFingerprint(5, 1),
            MediaInfo(1, VideoStreamInfo(0, "h264", 320, 240)),
        )
    )
    repo.save(project, old / "p.aceclip")

    old.rename(new)

    assert repo.load(new / "p.aceclip").media[0].path == new / "midia" / "a.mp4"
    (new / "midia" / "a.mp4").write_bytes(b"outro tamanho")
    assert repo.load(new / "p.aceclip").media[0].path == old / "midia" / "a.mp4"


def test_offline_media_still_opens(repo, tmp_path, reference_media_project):
    path = tmp_path / "p.aceclip"
    repo.save(reference_media_project, path)

    loaded = repo.load(path)  # nenhuma das mídias existe neste computador

    assert not loaded.media[0].path.exists()
    assert loaded.timeline == reference_media_project.timeline


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: d["media"][0]["duration"].update(denominator=0), "denominator"),
        (
            lambda d: d["markers"].append(
                {"marker_id": "x", "frame": 0, "label": "", "color": "#000000"}
            ),
            "UUID",
        ),
        (lambda d: d["timeline"]["tracks"][0]["clips"][0].pop("speed"), "obrigatório"),
        (lambda d: d["media"][0]["duration"].update(numerator=1.5), "inteiro"),
        (lambda d: d["timeline"]["tracks"][1]["clips"][1].update(duration=99999), "passa do fim"),
        (lambda d: d["timeline"]["tracks"][0]["clips"][0].update(media_id="x"), "UUID"),
        (lambda d: d["media"].pop(0), "não está no projeto"),
        (lambda d: d["timeline"]["tracks"][0].update(kind="texto"), "tracks"),
        (lambda d: d["media"][0].update(extra=1), "desconhecido"),
    ],
)
def test_corrupt_media_or_timeline_is_a_format_error(
    repo, tmp_path, reference_media_project, change, message
):
    path = tmp_path / "p.aceclip"
    repo.save(reference_media_project, path)
    document = json.loads(path.read_text(encoding="utf-8"))
    change(document)
    path.write_text(json.dumps(document), encoding="utf-8")

    with pytest.raises(ProjectFormatError, match=message):
        repo.load(path)


def test_v1_reference_loads_with_empty_media(repo, reference_project, reference_v1_path):
    opened = repo.open(reference_v1_path)

    assert (opened.source_version, opened.migrated) == (1, True)
    assert_same_project(opened.project, reference_project)


def assert_same_project(loaded, expected):
    fields = ("project_id", "name", "created_at", "modified_at", "frame_rate", "resolution")
    assert loaded.markers == expected.markers
    assert [getattr(loaded, f) for f in fields] == [getattr(expected, f) for f in fields]
    assert loaded.timeline == expected.timeline
    assert [(m.media_id, m.path, m.fingerprint, m.info) for m in loaded.media] == [
        (m.media_id, m.path, m.fingerprint, m.info) for m in expected.media
    ]


def test_file_is_utf8_without_bom_and_readable(repo, tmp_path, reference_project):
    path = tmp_path / "p.aceclip"
    repo.save(reference_project, path)
    raw = path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    assert "Edição — Highlights".encode() in raw  # sem escapes ç
    assert raw.endswith(b"\n")


def test_overwrite_replaces_content_and_leaves_no_temp(repo, tmp_path, reference_project):
    path = tmp_path / "p.aceclip"
    repo.save(reference_project, path)
    reference_project.rename("Segunda versão")
    repo.save(reference_project, path)

    assert repo.load(path).name == "Segunda versão"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["p.aceclip"]


def test_failed_save_keeps_previous_file(repo, tmp_path, reference_project, monkeypatch):
    path = tmp_path / "p.aceclip"
    repo.save(reference_project, path)
    original = path.read_bytes()
    reference_project.rename("Não deve ser gravado")

    def broken_replace(_src, _dst):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "replace", broken_replace)
    with pytest.raises(ProjectWriteError, match="No space left"):
        repo.save(reference_project, path)

    assert path.read_bytes() == original
    assert sorted(p.name for p in tmp_path.iterdir()) == ["p.aceclip"]


def test_save_into_missing_folder_fails(repo, tmp_path, reference_project):
    with pytest.raises(ProjectWriteError, match="pasta não existe"):
        repo.save(reference_project, tmp_path / "nao_existe" / "p.aceclip")


def test_save_over_directory_fails(repo, tmp_path, reference_project):
    (tmp_path / "p.aceclip").mkdir()
    with pytest.raises(ProjectWriteError, match="pasta com esse nome"):
        repo.save(reference_project, tmp_path / "p.aceclip")


@pytest.mark.parametrize("name", ["p.json", "p", "p.aceclip.bak"])
def test_wrong_extension_is_rejected(repo, tmp_path, reference_project, name):
    with pytest.raises(ProjectStorageError, match=r".aceclip"):
        repo.save(reference_project, tmp_path / name)
    with pytest.raises(ProjectStorageError, match=r".aceclip"):
        repo.load(tmp_path / name)


def test_extension_is_case_insensitive(repo, tmp_path, reference_project):
    path = tmp_path / "P.ACECLIP"
    repo.save(reference_project, path)
    assert repo.load(path) == reference_project


def test_load_missing_file(repo, tmp_path):
    with pytest.raises(ProjectNotFoundError):
        repo.load(tmp_path / "x.aceclip")


def test_load_directory_is_not_found(repo, tmp_path):
    (tmp_path / "x.aceclip").mkdir()
    with pytest.raises(ProjectNotFoundError):
        repo.load(tmp_path / "x.aceclip")


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b'{"format_name": "AceClip",', "corrompido"),
        (b"", "corrompido"),
        (b"\xff\xfe\x00", "UTF-8"),
        (b"[1, 2]", "objeto JSON"),
    ],
)
def test_load_broken_files(repo, tmp_path, content, message):
    path = tmp_path / "x.aceclip"
    path.write_bytes(content)
    with pytest.raises(ProjectFormatError, match=message):
        repo.load(path)


def test_load_accepts_bom(repo, tmp_path, valid_document):
    path = tmp_path / "bom.aceclip"
    path.write_bytes(b"\xef\xbb\xbf" + json.dumps(valid_document).encode())
    assert repo.load(path).name == "Projeto"


def test_load_rejects_huge_file(repo, tmp_path):
    path = tmp_path / "grande.aceclip"
    with path.open("wb") as handle:
        handle.truncate(MAX_PROJECT_FILE_BYTES + 1)
    with pytest.raises(ProjectReadError, match="grande demais"):
        repo.load(path)


def test_errors_carry_the_path(repo, tmp_path):
    path = tmp_path / "x.aceclip"
    path.write_text("{}", encoding="utf-8")
    with pytest.raises(ProjectFormatError) as error:
        repo.load(path)
    assert error.value.path == path


def test_reference_v9_loads_with_the_same_content(repo, reference_v9_project, reference_v9_path):
    assert repo.load(reference_v9_path).state() == reference_v9_project.state()
