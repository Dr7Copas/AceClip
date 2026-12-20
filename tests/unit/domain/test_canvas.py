"""Trocar o formato da tela: "Preencher a tela" nos clipes sem enquadramento próprio."""

from dataclasses import replace
from fractions import Fraction
from pathlib import Path

from app.domain.media import (
    AudioStreamInfo,
    MediaFingerprint,
    MediaInfo,
    MediaSource,
    VideoStreamInfo,
    new_media_id,
)
from app.domain.timeline import (
    AnimatedValue,
    Clip,
    Keyframe,
    Timeline,
    Track,
    TrackKind,
    fill_canvas,
    new_id,
)

WIDE, TALL = (1920, 1080), (1080, 1920)


def source(width=1920, height=1080, rotation=0):
    return MediaSource(
        new_media_id(),
        Path(r"C:\m\a.mp4"),
        MediaFingerprint(1, 1),
        MediaInfo(
            Fraction(60),
            VideoStreamInfo(0, "h264", width, height, rotation=rotation),
            (AudioStreamInfo(1, "aac", 48000, 2),),
        ),
    )


def timeline(*clips, locked=False):
    video = Track(new_id(), TrackKind.VIDEO, tuple(clips), locked=locked)
    return Timeline((video,))


def clip(media, start=0, **values):
    return Clip(new_id(), media.media_id, TrackKind.VIDEO, 0, start, 30, Fraction(0), **values)


def zooms(result):
    return [c.zoom for c in result.tracks[0].clips]


def test_neutral_clips_cover_the_new_canvas_and_keep_the_focus():
    media = source()
    original = timeline(clip(media, focus_x=AnimatedValue(250)))
    result = fill_canvas(original, {media.media_id: media}, WIDE, TALL)
    (filled,) = result.tracks[0].clips
    assert filled.zoom == AnimatedValue(317) and filled.focus_x == AnimatedValue(250)


def test_hand_picked_or_animated_zoom_is_left_alone():
    media = source()
    animated = AnimatedValue(100, (Keyframe(Fraction(0), 100), Keyframe(Fraction(1), 200)))
    original = timeline(clip(media, zoom=AnimatedValue(150)), clip(media, start=30, zoom=animated))
    result = fill_canvas(original, {media.media_id: media}, WIDE, TALL)
    assert zooms(result) == [AnimatedValue(150), animated]


def test_going_back_to_wide_undoes_the_cover_zoom():
    media = source()
    vertical = timeline(clip(media, zoom=AnimatedValue(317)))
    result = fill_canvas(vertical, {media.media_id: media}, TALL, WIDE)
    assert zooms(result) == [AnimatedValue(100)]


def test_rotated_phone_video_already_fits_a_vertical_canvas():
    media = source(rotation=90)  # gravado 1920x1080, exibido em pé
    result = fill_canvas(timeline(clip(media)), {media.media_id: media}, WIDE, TALL)
    assert zooms(result) == [AnimatedValue(100)]


def test_locked_tracks_and_audio_do_not_change():
    media = source()
    locked = timeline(clip(media), locked=True)
    assert fill_canvas(locked, {media.media_id: media}, WIDE, TALL) == locked
    audio = Track(new_id(), TrackKind.AUDIO, (replace(clip(media), kind=TrackKind.AUDIO,
                                                     stream_index=1),))  # fmt: skip
    only_audio = Timeline((audio,))
    assert fill_canvas(only_audio, {media.media_id: media}, WIDE, TALL) == only_audio
