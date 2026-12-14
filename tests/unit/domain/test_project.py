import uuid
from datetime import UTC, datetime, timedelta, timezone

import pytest

from app.domain.errors import DomainValidationError
from app.domain.project import (
    DEFAULT_PROJECT_NAME,
    MAX_NAME_LENGTH,
    AceClipProject,
    FrameRate,
    Resolution,
)

T0 = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
PROJECT_ID = "6f1c2b7e-3d7a-4c39-9b1e-2a8d5f0c4e11"


class FakeClock:
    def __init__(self, start=T0):
        self.now = start

    def __call__(self):
        return self.now

    def advance(self, **delta):
        self.now += timedelta(**delta)


def _project(**overrides):
    values = {
        "project_id": PROJECT_ID,
        "name": "Meu projeto",
        "created_at": T0,
        "modified_at": T0,
    }
    values.update(overrides)
    return AceClipProject(**values)


def test_create_uses_defaults_clock_and_new_uuid():
    project = AceClipProject.create(clock=FakeClock())

    assert project.name == DEFAULT_PROJECT_NAME
    assert project.frame_rate == FrameRate.FPS_30
    assert project.resolution == Resolution.FULL_HD
    assert project.created_at == project.modified_at == T0
    assert uuid.UUID(project.project_id).version == 4


def test_each_project_gets_a_different_id():
    assert AceClipProject.create().project_id != AceClipProject.create().project_id


def test_create_with_custom_settings():
    project = AceClipProject.create(
        "Shorts", FrameRate.FPS_60, Resolution.VERTICAL_FULL_HD, clock=FakeClock()
    )
    assert (project.name, project.frame_rate, project.resolution) == (
        "Shorts",
        FrameRate.FPS_60,
        Resolution.VERTICAL_FULL_HD,
    )


def test_project_id_is_normalized():
    project = _project(project_id="{" + PROJECT_ID.upper() + "}")
    assert project.project_id == PROJECT_ID


@pytest.mark.parametrize("bad_id", ["", "test", "123", None])
def test_invalid_project_id(bad_id):
    with pytest.raises(DomainValidationError):
        _project(project_id=bad_id)


def test_name_is_trimmed_and_nfc_normalized():
    decomposed = "Edição  "  # "Edição" com acentos combinantes
    assert _project(name=decomposed).name == "Edição"


@pytest.mark.parametrize(
    "bad_name", ["", "   ", "a" * (MAX_NAME_LENGTH + 1), "linha\nquebrada", 42]
)
def test_invalid_names(bad_name):
    with pytest.raises(DomainValidationError):
        _project(name=bad_name)


def test_name_at_max_length_is_accepted():
    assert len(_project(name="a" * MAX_NAME_LENGTH).name) == MAX_NAME_LENGTH


def test_naive_datetimes_are_rejected():
    with pytest.raises(DomainValidationError, match="fuso"):
        _project(created_at=datetime(2026, 1, 1), modified_at=datetime(2026, 1, 1))


def test_other_timezones_are_accepted():
    brasilia = timezone(timedelta(hours=-3))
    project = _project(created_at=T0.astimezone(brasilia), modified_at=T0)
    assert project.created_at == T0


def test_modified_before_created_is_rejected():
    with pytest.raises(DomainValidationError):
        _project(modified_at=T0 - timedelta(seconds=1))


@pytest.mark.parametrize(("field", "value"), [("frame_rate", 30.0), ("resolution", (1920, 1080))])
def test_wrong_value_object_types(field, value):
    with pytest.raises(DomainValidationError):
        _project(**{field: value})


def test_rename_updates_modified_at():
    clock = FakeClock()
    project = _project()
    clock.advance(minutes=5)

    project.rename("  Novo nome ", clock=clock)

    assert project.name == "Novo nome"
    assert project.modified_at == T0 + timedelta(minutes=5)
    assert project.created_at == T0


def test_invalid_rename_keeps_previous_state():
    project = _project()
    with pytest.raises(DomainValidationError):
        project.rename("   ", clock=FakeClock(T0 + timedelta(hours=1)))
    assert project.name == "Meu projeto"
    assert project.modified_at == T0


@pytest.mark.parametrize("offset", [timedelta(0), timedelta(hours=-1)])
def test_change_is_visible_even_if_clock_repeats_or_goes_back(offset):
    project = _project()

    project.rename("Outro", clock=FakeClock(T0 + offset))

    assert project.modified_at > T0


def test_change_settings_updates_modified_at():
    clock = FakeClock()
    project = _project()
    clock.advance(seconds=1)
    project.change_frame_rate(FrameRate.NTSC_59_94, clock=clock)
    clock.advance(seconds=1)
    project.change_resolution(Resolution.UHD_4K, clock=clock)

    assert project.frame_rate == FrameRate.NTSC_59_94
    assert project.resolution == Resolution.UHD_4K
    assert project.modified_at == T0 + timedelta(seconds=2)


def test_change_settings_reject_wrong_types():
    project = _project()
    with pytest.raises(DomainValidationError):
        project.change_frame_rate(60)
    with pytest.raises(DomainValidationError):
        project.change_resolution("4k")


def test_clock_going_backwards_never_moves_modified_at_back():
    project = _project(modified_at=T0 + timedelta(hours=1))
    project.rename("Outro", clock=FakeClock(T0))
    assert project.modified_at == T0 + timedelta(hours=1, microseconds=1)  # nunca volta


def test_naive_clock_is_rejected():
    with pytest.raises(DomainValidationError):
        _project().rename("Outro", clock=lambda: datetime(2027, 1, 1))


def test_entity_equality_is_by_id():
    first = _project(name="A")
    second = _project(name="B")
    assert first == second
    assert hash(first) == hash(second)
    assert first != AceClipProject.create()


def test_failed_change_leaves_project_untouched():
    project = _project()
    with pytest.raises(DomainValidationError):
        project.rename("Outro", clock=lambda: datetime(2027, 1, 1))
    assert project.name == "Meu projeto"
    assert project.modified_at == T0
