"""Amostra de transição: sai dos dois clipes do corte, sem precisar de sobra do arquivo."""

from tests.unit.domain.test_timeline import media

from app.application.commands.timeline import AddMediaToTimeline, SplitClip, execute
from app.application.use_cases.transition_samples import sample_plan
from app.domain.project import AceClipProject, Resolution
from app.domain.timeline import Direction, TrackKind, TransitionKind


def project(resolution=Resolution.FULL_HD, *cuts):
    source = media(10)
    result = AceClipProject.create("P", resolution=resolution)
    result.add_media(source)
    execute(result, AddMediaToTimeline(source.media_id))
    for frame in cuts:
        clip = next(c for c in result.timeline.clips() if c.start < frame < c.end)
        execute(result, SplitClip(clip.clip_id, frame))
    return result


def sample(target, clip):
    return sample_plan(target, clip.clip_id, TransitionKind.WHIP, Direction.UP)


def test_uses_the_end_of_one_clip_and_the_start_of_the_next():
    target = project(Resolution.VERTICAL_FULL_HD, 100)
    sound = next(t for t in target.timeline.tracks if t.kind is TrackKind.AUDIO).clips[0]
    plan = sample(target, sound)  # o áudio vale para o vídeo vinculado
    (window,) = plan.video
    assert (plan.width, plan.height, plan.total_frames) == (180, 320, 18)
    assert (window.kind, window.direction) == ("whip", "up")
    assert (window.left.offset, window.right.offset) == (82, 0) and plan.audio == ()


def test_a_short_clip_has_a_sample_and_the_last_one_has_none():
    target = project(Resolution.FULL_HD, 100, 103)
    video = next(t for t in target.timeline.tracks if t.kind is TrackKind.VIDEO).clips
    assert sample(target, video[1]).video[0].left.offset == 0
    assert sample(target, video[2]) is None
