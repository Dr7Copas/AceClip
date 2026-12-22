"""Legendas no plano de exportação e no quadro exato do preview."""

from fractions import Fraction
from pathlib import Path

from app.application.commands.timeline import AddMediaToTimeline, SplitClip, execute
from app.application.use_cases import build_render_plan, build_still_plan
from app.domain.captions import Caption, CaptionWord, new_caption_id
from app.domain.export.plan import CaptionCue, CueWord, VideoSegment
from app.domain.media import (
    AudioStreamInfo,
    MediaFingerprint,
    MediaInfo,
    MediaSource,
    VideoStreamInfo,
    new_media_id,
)
from app.domain.project import AceClipProject, FrameRate


def media(video=True):
    return MediaSource(
        new_media_id(),
        Path(r"C:\m\a.mp4"),
        MediaFingerprint(1, 1),
        MediaInfo(
            Fraction(20),
            VideoStreamInfo(0, "h264", 1920, 1080) if video else None,
            (AudioStreamInfo(1, "aac", 48000, 2),),
        ),
    )


def project_with_caption(video=True):
    source = media(video)
    project = AceClipProject.create("P", frame_rate=FrameRate.FPS_30)
    project.add_media(source)
    execute(project, AddMediaToTimeline(source.media_id, start=30, source_in=Fraction(2)))
    words = (CaptionWord(3000, 3500, "Boa"), CaptionWord(3500, 4000, "demais"))
    project.replace_captions(
        {source.media_id},
        (Caption(new_caption_id(), source.media_id, 3000, 4000, "Boa demais", words),),
    )
    return project


def test_export_plan_carries_captions_in_timeline_frames():
    plan = build_render_plan(project_with_caption())
    assert plan.captions == (
        CaptionCue(60, 90, "Boa demais", (CueWord(60, 75, "Boa"), CueWord(75, 90, "demais"))),
    )


def test_paused_frame_with_a_caption_needs_the_exact_image():
    project = project_with_caption()
    still = build_still_plan(project, 80)
    assert still.total_frames == 1
    words = (CueWord(0, 0, "Boa"), CueWord(0, 1, "demais"))
    whole = (CueWord(-20, -5, "Boa"), CueWord(-5, 10, "demais"))
    full = CaptionCue(-20, 10, "Boa demais", whole)  # a animação conta do início inteiro
    assert still.captions == (CaptionCue(0, 1, "Boa demais", words, full),)
    assert build_still_plan(project, 100) is None  # sem legenda, o player basta


def test_caption_of_an_audio_only_recording_shows_over_black():
    project = project_with_caption(video=False)
    still = build_still_plan(project, 70)
    assert still.video == (VideoSegment(1),) and still.captions[0].text == "Boa demais"


def test_cue_shifted_outside_the_plan_disappears():
    cue = CaptionCue(10, 20, "x", (CueWord(10, 15, "x"),))
    assert cue.shifted(20, 5) is None
    full = CaptionCue(-2, 8, "x", (CueWord(-2, 3, "x"),))
    assert cue.shifted(12, 5) == CaptionCue(0, 5, "x", (CueWord(0, 3, "x"),), full)
    twice = cue.shifted(11, 6).shifted(1, 5)  # duas vezes dá o mesmo
    assert twice == cue.shifted(12, 5)
    assert cue.shifted(5, 30).full is None  # inteira: nada a guardar


def test_splitting_the_clip_keeps_the_caption_moving_from_its_real_start():
    project = project_with_caption()
    clip = next(iter(project.timeline.clips()))
    execute(project, SplitClip(clip.clip_id, 70))
    first, second = build_render_plan(project).captions
    assert (first.start, first.end, second.start, second.end) == (60, 70, 70, 90)
    assert (first.full.start, first.full.end) == (second.full.start, second.full.end) == (60, 90)
    assert [w.text for w in second.full.words] == ["Boa", "demais"]
