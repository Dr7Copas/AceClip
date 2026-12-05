from app.domain.project.project import AceClipProject


def test_project_defaults():
    project = AceClipProject(project_id="test")
    assert project.format_name == "AceClip"
    assert project.format_version == 1
    assert (project.width, project.height) == (1920, 1080)
