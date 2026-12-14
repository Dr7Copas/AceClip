"""Conversão de mídia e timeline entre o domínio e o documento v2."""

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
from app.domain.timeline import Clip, Timeline, Track, TrackKind
from app.infrastructure.project_files.schema_v2 import FractionV2, MediaV2, TimelineV2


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
                "clips": [
                    {
                        "clip_id": clip.clip_id,
                        "media_id": clip.media_id,
                        "stream_index": clip.stream_index,
                        "start": clip.start,
                        "duration": clip.duration,
                        "source_in": _fraction(clip.source_in),
                        "link_id": clip.link_id,
                    }
                    for clip in track.clips
                ],
            }
            for track in timeline.tracks
        ]
    }


def document_to_timeline(document: TimelineV2) -> Timeline:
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
            )
            for c in track.clips
        )
        tracks.append(Track(track.track_id, kind, clips))
    return Timeline(tuple(tracks))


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
