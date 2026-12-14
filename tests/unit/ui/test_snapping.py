from app.domain.media import new_media_id
from app.domain.timeline import Clip, Timeline, Track, TrackKind, new_id
from app.ui.timeline.snapping import snap, snap_candidates, snap_move


def clip(start, duration=30, link=None, media=None, kind=TrackKind.VIDEO):
    return Clip(new_id(), media or new_media_id(), kind, 0, start, duration, 0, link)


def test_nearest_within_the_threshold():
    assert snap(98, {0, 100, 110}, 5) == 100
    assert snap(105, {100, 110}, 5) == 100  # empate: o menor
    assert snap(90, {100}, 5) is None
    assert snap(5, set(), 5) is None


def test_move_uses_the_closer_edge():
    candidates = {100, 200}
    assert snap_move(98, 30, candidates, 5) == (100, 100)  # pelo início
    assert snap_move(172, 30, candidates, 5) == (170, 200)  # pelo fim
    assert snap_move(71, 30, candidates, 5) == (70, 100)
    assert snap_move(50, 30, candidates, 5) == (50, None)


def test_snapping_by_the_end_never_goes_before_zero():
    assert snap_move(2, 30, {28}, 5) == (2, None)


def test_candidates_exclude_the_dragged_group():
    media, link = new_media_id(), new_id()
    video = clip(100, link=link, media=media)
    audio = clip(100, link=link, media=media, kind=TrackKind.AUDIO)
    other = clip(200)
    timeline = Timeline(
        (
            Track(new_id(), TrackKind.VIDEO, (video, other)),
            Track(new_id(), TrackKind.AUDIO, (audio,)),
        )
    )

    points = snap_candidates(timeline, {video.clip_id, audio.clip_id}, playhead=77)

    assert points == {0, 77, 200, 230}
