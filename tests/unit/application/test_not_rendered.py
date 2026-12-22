"""A exportação recusa, com o nome, o que o formato v10 guarda e ela ainda não faz."""

from dataclasses import replace

import pytest
from tests.unit.domain.test_timeline import media

from app.application.commands.timeline import AddMediaToTimeline, execute
from app.application.use_cases import build_render_plan
from app.domain.export.plan import RenderError
from app.domain.project import AceClipProject


def project(still=False):
    source = media(20)
    if still:
        info = replace(source.info, video=replace(source.info.video, still=True))
        source = replace(source, info=info)
    result = AceClipProject.create("P")
    result.add_media(source)
    execute(result, AddMediaToTimeline(source.media_id))
    return result


def test_photos_are_refused_until_they_can_be_exported():
    with pytest.raises(RenderError, match="fotos na timeline"):
        build_render_plan(project(still=True))
