"""Velocidade variável: ida e volta exatas, cortes que não mexem na curva e as operações."""

from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import pytest

from app.domain.captions import Caption, captions_on_timeline
from app.domain.errors import DomainValidationError
from app.domain.frame_rate import FrameRate
from app.domain.media import AudioStreamInfo, MediaInfo, MediaSource, VideoStreamInfo
from app.domain.media.source import MediaFingerprint
from app.domain.timeline import (
    Clip,
    SpeedPoint,
    Timeline,
    TimelineError,
    Track,
    TrackKind,
    set_ramp,
    set_speed,
    split_clip,
    trim_end,
    trim_start,
)
from app.domain.timeline.speed import speed_map

RATE = FrameRate(30)
MEDIA = "aaaa0000-0000-4000-8000-000000000001"
LINK = "aaaa0000-0000-4000-8000-000000000002"
RAMP = (SpeedPoint(Fraction(2), 100), SpeedPoint(Fraction(4), 400), SpeedPoint(Fraction(6), 50))


def ident(number):
    return f"bbbb0000-0000-4000-8000-{number:012d}"


def media(seconds=20):
    info = MediaInfo(
        Fraction(seconds),
        VideoStreamInfo(0, "h264", 640, 360, FrameRate(30)),
        (AudioStreamInfo(1, "aac", 48000, 2),),
    )
    return {MEDIA: MediaSource(MEDIA, Path("C:/a.mp4"), MediaFingerprint(1, 1), info)}


def clip(number, kind, start, duration, **extra):
    stream = 0 if kind is TrackKind.VIDEO else 1
    return Clip(ident(number), MEDIA, kind, stream, start, duration, **extra)


def timeline(*later, **extra):
    video = clip(1, TrackKind.VIDEO, 0, 300, link_id=LINK, **extra)
    audio = clip(2, TrackKind.AUDIO, 0, 300, link_id=LINK, **extra)
    return Timeline((
        Track(ident(91), TrackKind.VIDEO, (video, *later)),
        Track(ident(92), TrackKind.AUDIO, (audio,)),
    ))  # fmt: skip


def shown(tl):
    """O instante do arquivo em cada quadro da trilha de vídeo."""
    return [c.source_at(f, RATE) for c in tl.tracks[0].clips for f in range(c.start, c.end)]


def test_source_and_screen_are_exact_inverses():
    times = speed_map(RAMP)
    for n in range(0, 100):
        moment = Fraction(n * 7, 73)
        assert times.to_source(times.to_screen(moment)) == moment
    assert times.speed_at(Fraction(1)) == 1 and times.speed_at(Fraction(9)) == Fraction(1, 2)
    assert 3.9 < times.speed_at(Fraction(4)) <= 4


def test_the_curve_takes_the_right_time():
    """Tempo de tela = soma de ds/v(s), conferida com passos bem mais finos."""
    fine, n = 0.0, 20000
    for i in range(n):
        s = (i + 0.5) * 2 / n / 2
        fine += (2 / n) / (1 + 3 * s * s * (3 - 2 * s))
    measured = speed_map(RAMP).to_screen(Fraction(4)) - speed_map(RAMP).to_screen(Fraction(2))
    assert abs(float(measured) - fine) < 0.002


def test_cutting_many_times_keeps_every_frame_and_the_numbers_small():
    before = set_ramp(timeline(), ident(1), RAMP, media(), RATE).timeline
    after = before
    for frame in range(7, before.tracks[0].clips[-1].end - 5, 11):
        target = next(c for c in after.tracks[0].clips if c.start < frame < c.end)
        after = split_clip(after, target.clip_id, frame, RATE)
    assert len(after.tracks[0].clips) > 10
    assert shown(after) == shown(before)
    assert max(c.source_in.denominator for c in after.clips()) < 10**12


def test_setting_a_ramp_keeps_the_content_and_changes_the_length():
    result = set_ramp(timeline(), ident(1), RAMP, media(), RATE)
    video, audio = (track.clips[0] for track in result.timeline.tracks)
    assert (video.start, video.duration, video.ramp) == (audio.start, audio.duration, audio.ramp)
    assert abs(video.source_at(video.end, RATE) - 10) < Fraction(1, 15)
    assert result.missing == 0
    back = set_speed(result.timeline, ident(1), Fraction(1), media(), RATE)
    assert back.tracks[0].clips[0].ramp == () and abs(back.tracks[0].clips[0].duration - 300) <= 1


def test_slow_motion_stops_at_the_next_clip_or_pushes_it():
    slow = (SpeedPoint(Fraction(1), 100), SpeedPoint(Fraction(3), 25))
    following = clip(3, TrackKind.VIDEO, 300, 50)
    kept = set_ramp(timeline(following), ident(1), slow, media(), RATE)
    assert kept.timeline.tracks[0].clips[0].duration == 300 and kept.missing > 500
    pushed = set_ramp(timeline(following), ident(1), slow, media(), RATE, push=True)
    first, second = pushed.timeline.tracks[0].clips
    assert second.start == first.end == 300 + kept.missing and pushed.missing == 0
    fast = (SpeedPoint(Fraction(1), 100), SpeedPoint(Fraction(3), 400))
    first, second = set_ramp(
        timeline(following), ident(1), fast, media(), RATE, push=True
    ).timeline.tracks[0].clips  # fmt: skip
    assert second.start == first.end < 300


def test_trimming_follows_the_curve():
    ramped = set_ramp(timeline(), ident(1), RAMP, media(), RATE).timeline
    original = ramped.tracks[0].clips[0]
    cut = trim_start(ramped, ident(1), 90, RATE).tracks[0].clips[0]
    assert cut.source_in == original.source_at(90, RATE)
    again = trim_start(Timeline(tuple(
        replace(t, clips=(cut if t.kind is TrackKind.VIDEO else replace(
            cut, clip_id=ident(2), kind=t.kind, stream_index=1),)) for t in ramped.tracks
    )), ident(1), 0, RATE).tracks[0].clips[0]  # fmt: skip
    assert again.source_in == original.source_in
    longest = trim_end(ramped, ident(1), 10**6, media(), RATE).tracks[0].clips[0]
    assert longest.source_at(longest.end, RATE) <= 20 < longest.source_at(longest.end + 1, RATE)


def test_captions_follow_the_curve():
    ramped = set_ramp(timeline(), ident(1), RAMP, media(), RATE).timeline
    video = ramped.tracks[0].clips[0]
    line = Caption(ident(50), MEDIA, 3000, 5000, "oi")
    (placed,) = captions_on_timeline(ramped, [line], RATE)
    assert abs(placed.start - video.frame_at(Fraction(3), RATE)) <= Fraction(1, 2)
    assert abs(placed.end - video.frame_at(Fraction(5), RATE)) <= Fraction(1, 2)


def test_bad_ramps_are_refused():
    for points in (RAMP[:1], (RAMP[1], RAMP[0]), (RAMP[0], RAMP[0]), ("x", "y")):
        with pytest.raises(DomainValidationError):
            clip(1, TrackKind.VIDEO, 0, 10, ramp=points)
    with pytest.raises(DomainValidationError):
        SpeedPoint(Fraction(1), 401)
    with pytest.raises(TimelineError, match="não as duas"):
        clip(1, TrackKind.VIDEO, 0, 10, ramp=RAMP, speed=Fraction(2))
