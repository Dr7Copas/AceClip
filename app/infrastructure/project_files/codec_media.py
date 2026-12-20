"""Conversão de mídia e timeline entre o domínio e o documento (versão atual)."""

import os
from fractions import Fraction
from pathlib import Path
from typing import Any

from app.domain.frame_rate import FrameRate
from app.domain.media import (
    AudioStreamInfo,
    MediaFingerprint,
    MediaInfo,
    MediaSource,
    VideoStreamInfo,
)
from app.domain.timeline import (
    AnimatedValue,
    Clip,
    Direction,
    Interpolation,
    Keyframe,
    Timeline,
    Track,
    TrackKind,
    Transition,
    TransitionKind,
)
from app.infrastructure.project_files.schema_v2 import FractionV2, MediaV2
from app.infrastructure.project_files.schema_v3 import AnimatedValueV3, TransitionV3
from app.infrastructure.project_files.schema_v4 import TimelineV4


def media_to_document(source: MediaSource, base_dir: Path | None) -> dict[str, Any]:
    info = source.info
    video = info.video
    return {
        "media_id": source.media_id,
        "path": str(source.path),
        "relative_path": _relative_path(source.path, base_dir),
        "size_bytes": source.fingerprint.size_bytes,
        "modified_ns": source.fingerprint.modified_ns,
        "duration": _fraction(info.duration),
        "video": None
        if video is None
        else {
            "index": video.index,
            "codec_name": video.codec_name,
            "width": video.width,
            "height": video.height,
            "frame_rate": None
            if video.frame_rate is None
            else {
                "numerator": video.frame_rate.numerator,
                "denominator": video.frame_rate.denominator,
            },
            "variable_frame_rate": video.variable_frame_rate,
            "rotation": video.rotation,
        },
        "audio": [
            {
                "index": stream.index,
                "codec_name": stream.codec_name,
                "sample_rate": stream.sample_rate,
                "channels": stream.channels,
                "title": stream.title,
            }
            for stream in info.audio
        ],
    }


def document_to_media(document: MediaV2, base_dir: Path | None) -> MediaSource:
    video = document.video
    info = MediaInfo(
        _to_fraction(document.duration),
        None
        if video is None
        else VideoStreamInfo(
            video.index,
            video.codec_name,
            video.width,
            video.height,
            None
            if video.frame_rate is None
            else FrameRate(video.frame_rate.numerator, video.frame_rate.denominator),
            video.variable_frame_rate,
            video.rotation,
        ),
        tuple(
            AudioStreamInfo(a.index, a.codec_name, a.sample_rate, a.channels, a.title)
            for a in document.audio
        ),
    )
    return MediaSource(
        document.media_id,
        _resolve_path(document, base_dir),
        MediaFingerprint(document.size_bytes, document.modified_ns),
        info,
    )


def timeline_to_document(timeline: Timeline) -> dict[str, Any]:
    return {
        "tracks": [
            {
                "track_id": track.track_id,
                "kind": track.kind.value,
                "muted": track.muted,
                "hidden": track.hidden,
                "locked": track.locked,
                "clips": [_clip_to_document(clip) for clip in track.clips],
            }
            for track in timeline.tracks
        ]
    }


def _clip_to_document(clip: Clip) -> dict[str, Any]:
    transition = clip.transition_out
    return {
        "clip_id": clip.clip_id,
        "media_id": clip.media_id,
        "stream_index": clip.stream_index,
        "start": clip.start,
        "duration": clip.duration,
        "source_in": _fraction(clip.source_in),
        "link_id": clip.link_id,
        "speed": _fraction(clip.speed),
        "volume": _animated_to_document(clip.volume),
        "brightness": _animated_to_document(clip.brightness),
        "contrast": _animated_to_document(clip.contrast),
        "saturation": _animated_to_document(clip.saturation),
        "zoom": _animated_to_document(clip.zoom),
        "focus_x": _animated_to_document(clip.focus_x),
        "focus_y": _animated_to_document(clip.focus_y),
        "fade_in": clip.fade_in,
        "fade_out": clip.fade_out,
        "transition_out": None
        if transition is None
        else {
            "kind": transition.kind.value,
            "duration": transition.duration,
            "direction": transition.direction.value,
        },
    }


def _animated_to_document(value: AnimatedValue) -> dict[str, Any]:
    return {
        "base": value.base,
        "keyframes": [
            {"time": _fraction(k.time), "value": k.value, "interpolation": k.interpolation.value}
            for k in value.keyframes
        ],
    }


def document_to_timeline(document: TimelineV4) -> Timeline:
    tracks = []
    for track in document.tracks:
        kind = TrackKind(track.kind)
        clips = tuple(
            Clip(
                c.clip_id,
                c.media_id,
                kind,
                c.stream_index,
                c.start,
                c.duration,
                _to_fraction(c.source_in),
                c.link_id,
                speed=_to_fraction(c.speed),
                volume=_to_animated(c.volume),
                brightness=_to_animated(c.brightness),
                contrast=_to_animated(c.contrast),
                saturation=_to_animated(c.saturation),
                zoom=_to_animated(c.zoom),
                focus_x=_to_animated(c.focus_x),
                focus_y=_to_animated(c.focus_y),
                fade_in=c.fade_in,
                fade_out=c.fade_out,
                transition_out=_to_transition(c.transition_out),
            )
            for c in track.clips
        )
        tracks.append(Track(track.track_id, kind, clips, track.muted, track.hidden, track.locked))
    return Timeline(tuple(tracks))


def _to_animated(value: AnimatedValueV3) -> AnimatedValue:
    return AnimatedValue(
        value.base,
        tuple(
            Keyframe(_to_fraction(k.time), k.value, Interpolation(k.interpolation))
            for k in value.keyframes
        ),
    )


def _to_transition(value: TransitionV3 | None) -> Transition | None:
    if value is None:
        return None
    return Transition(TransitionKind(value.kind), value.duration, Direction(value.direction))


def _fraction(value: Fraction) -> dict[str, int]:
    return {"numerator": value.numerator, "denominator": value.denominator}


def _to_fraction(value: FractionV2) -> Fraction:
    return Fraction(value.numerator, value.denominator)


def _relative_path(path: Path, base_dir: Path | None) -> str | None:
    if base_dir is None:
        return None
    try:
        return Path(os.path.relpath(path, base_dir)).as_posix()
    except ValueError:  # outra unidade de disco
        return None


def _resolve_path(document: MediaV2, base_dir: Path | None) -> Path:
    """O caminho gravado; se o arquivo sumiu (pasta movida), tenta o relativo ao projeto,
    aceito só se o tamanho bater."""
    absolute = Path(document.path)
    if base_dir is None or document.relative_path is None or os.path.isfile(absolute):
        return absolute
    candidate = Path(os.path.normpath(base_dir / document.relative_path))
    try:
        if candidate.is_file() and candidate.stat().st_size == document.size_bytes:
            return candidate
    except OSError:
        pass
    return absolute
