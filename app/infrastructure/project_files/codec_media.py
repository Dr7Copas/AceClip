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
    ClipEffect,
    Crop,
    Direction,
    EffectKind,
    Interpolation,
    Keyframe,
    SpeedPoint,
    Stack,
    Timeline,
    Track,
    TrackKind,
    Transition,
    TransitionKind,
)
from app.infrastructure.project_files.file_refs import file_ref, relative_path, resolve_file
from app.infrastructure.project_files.schema_v2 import FractionV2
from app.infrastructure.project_files.schema_v3 import AnimatedValueV3
from app.infrastructure.project_files.schema_v10 import MediaV10, TransitionV10
from app.infrastructure.project_files.schema_v11 import CropV11, StackV11
from app.infrastructure.project_files.schema_v12 import TimelineV12


def media_to_document(source: MediaSource, base_dir: Path | None) -> dict[str, Any]:
    info = source.info
    video = info.video
    return {
        "media_id": source.media_id,
        "path": str(source.path),
        "relative_path": relative_path(source.path, base_dir),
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
            "still": video.still,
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


def document_to_media(document: MediaV10, base_dir: Path | None) -> MediaSource:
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
            video.still,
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


def timeline_to_document(timeline: Timeline, base_dir: Path | None) -> dict[str, Any]:
    return {
        "tracks": [
            {
                "track_id": track.track_id,
                "kind": track.kind.value,
                "muted": track.muted,
                "hidden": track.hidden,
                "locked": track.locked,
                "clips": [_clip_to_document(clip, base_dir) for clip in track.clips],
            }
            for track in timeline.tracks
        ]
    }


def _clip_to_document(clip: Clip, base_dir: Path | None) -> dict[str, Any]:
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
        "effects": [
            {
                "kind": effect.kind.value,
                "amount": _animated_to_document(effect.amount),
                "speed": effect.speed,
                "file": file_ref(effect.file, base_dir),
            }
            for effect in clip.effects
        ],
        "speed_ramp": [
            {"time": _fraction(point.time), "percent": point.percent} for point in clip.ramp
        ],
        "stack": _stack_to_document(clip.stack),
        "blur_background": clip.blur_background,
    }


def _stack_to_document(stack: Stack | None) -> dict[str, Any] | None:
    if stack is None:
        return None

    def crop(value: Crop) -> dict[str, int]:
        return {"x": value.x, "y": value.y, "width": value.width, "height": value.height}

    return {"top": crop(stack.top), "bottom": crop(stack.bottom), "split": stack.split}


def _to_stack(value: StackV11 | None) -> Stack | None:
    def crop(part: CropV11) -> Crop:
        return Crop(part.x, part.y, part.width, part.height)

    return None if value is None else Stack(crop(value.top), crop(value.bottom), value.split)


def _animated_to_document(value: AnimatedValue) -> dict[str, Any]:
    return {
        "base": value.base,
        "keyframes": [
            {"time": _fraction(k.time), "value": k.value, "interpolation": k.interpolation.value}
            for k in value.keyframes
        ],
    }


def document_to_timeline(document: TimelineV12, base_dir: Path | None) -> Timeline:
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
                ramp=tuple(SpeedPoint(_to_fraction(p.time), p.percent) for p in c.speed_ramp),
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
                effects=tuple(
                    ClipEffect(
                        EffectKind(e.kind),
                        _to_animated(e.amount),
                        e.speed,
                        resolve_file(e.file, base_dir),
                    )
                    for e in c.effects
                ),
                stack=_to_stack(c.stack),
                blur_background=c.blur_background,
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


def _to_transition(value: TransitionV10 | None) -> Transition | None:
    if value is None:
        return None
    return Transition(TransitionKind(value.kind), value.duration, Direction(value.direction))


def _fraction(value: Fraction) -> dict[str, int]:
    return {"numerator": value.numerator, "denominator": value.denominator}


def _to_fraction(value: FractionV2) -> Fraction:
    return Fraction(value.numerator, value.denominator)


def _resolve_path(document: MediaV10, base_dir: Path | None) -> Path:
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
