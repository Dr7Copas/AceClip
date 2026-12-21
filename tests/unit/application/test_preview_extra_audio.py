"""Áudio extra do preview (segundo player) e música no cursor numa trilha livre."""

import pytest
from tests.unit.application.test_preview import add, media, project

from app.application.commands.timeline import (
    AddAudioAtCursor,
    AddMediaToTimeline,
    MoveClip,
    SetTrackFlags,
    add_media_command,
    execute,
)
from app.application.use_cases import extra_audio_at, preview_at, preview_sources_at
from app.domain.timeline import TimelineError, TrackKind
from app.domain.timing import frames_to_seconds


def audio_tracks(target):
    return [t for t in target.timeline.tracks if t.kind is TrackKind.AUDIO]


def music_under(target, song, start=0):
    execute(target, AddAudioAtCursor(song.media_id, start))


def test_music_goes_under_the_video_on_a_new_track():
    video, song = media("jogo.mp4", duration=20), media("musica.mp3", video=False, duration=8)
    target = project(video, song)
    add(target, video)
    music_under(target, song, start=30)
    tracks = audio_tracks(target)
    assert len(tracks) == 2
    assert [c.media_id for c in tracks[1].clips] == [song.media_id]
    assert tracks[1].clips[0].start == 30


def test_music_reuses_a_free_track_and_avoids_busy_ones():
    video, song = media("jogo.mp4", audio=2, duration=20), media("m.mp3", video=False, duration=4)
    target = project(video, song)
    add(target, video)  # jogo e microfone ocupam duas trilhas
    music_under(target, song, start=0)
    assert len(audio_tracks(target)) == 3
    music_under(target, song, start=200)  # depois da primeira música: mesma trilha de música?
    third = audio_tracks(target)[2]
    assert len(audio_tracks(target)) == 3 and len(third.clips) == 2


def test_audio_at_cursor_refuses_video_files():
    video = media("jogo.mp4")
    target = project(video)
    with pytest.raises(TimelineError):
        execute(target, AddAudioAtCursor(video.media_id, 0))


def test_extra_audio_is_the_music_under_the_video():
    video, song = media("jogo.mp4", duration=20), media("musica.mp3", video=False, duration=8)
    target = project(video, song)
    add(target, video)
    music_under(target, song, start=30)
    assert extra_audio_at(target, 10) is None  # antes da música
    extra = extra_audio_at(target, 40)
    assert extra.media == song and not extra.has_picture and extra.audio_track == 0
    assert extra.seconds_at(40, target.frame_rate) == frames_to_seconds(10, target.frame_rate)
    assert preview_at(target, 40).media == video  # o vídeo continua com o som do jogo
    end = audio_tracks(target)[1].clips[0].end
    assert extra_audio_at(target, end) is None  # a música acabou


def test_muted_game_track_leaves_only_the_music():
    video, song = media("jogo.mp4", duration=20), media("musica.mp3", video=False, duration=8)
    target = project(video, song)
    add(target, video)
    music_under(target, song)
    game = audio_tracks(target)[0]
    execute(target, SetTrackFlags(game.track_id, muted=True))
    assert preview_at(target, 5).audio_track is None  # vídeo sem som
    assert extra_audio_at(target, 5).media == song


def test_audio_only_region_plays_the_second_track_as_extra():
    a, b = media("a.mp3", video=False), media("b.mp3", video=False)
    target = project(a, b)
    add(target, a)
    music_under(target, b)
    assert preview_at(target, 5).media == a
    assert extra_audio_at(target, 5).media == b


def test_with_game_mic_and_music_the_music_wins_the_extra_player():
    video = media("jogo.mp4", audio=2, duration=20)
    song = media("musica.mp3", video=False, duration=8)
    target = project(video, song)
    add(target, video)
    assert extra_audio_at(target, 5).media == video  # sem música: o microfone toca
    assert extra_audio_at(target, 5).audio_track == 1
    music_under(target, song)
    assert extra_audio_at(target, 5).media == song
    assert (
        preview_at(target, 5).audio_track == 0
    )  # jogo no player do vídeo; microfone só na exportação


def test_three_audio_files_pin_the_first_other_track():
    a, b, c = (media(n, video=False) for n in ("a.mp3", "b.mp3", "c.mp3"))
    target = project(a, b, c)
    add(target, a)
    music_under(target, b)
    music_under(target, c)
    assert extra_audio_at(target, 5).media == b


def test_two_players_keep_the_music_in_the_second_one_without_video():
    video, song = media("jogo.mp4", duration=5), media("musica.mp3", video=False, duration=20)
    target = project(video, song)
    add(target, video)
    music_under(target, song)
    end = target.timeline.tracks[0].clips[0].end
    main, extra = preview_sources_at(target, end + 10, two_players=True)
    assert main is None and extra.media == song
    main, extra = preview_sources_at(target, 5, two_players=True)
    assert main.media == video and extra.media == song
    main, extra = preview_sources_at(target, end + 10, two_players=False)
    assert main.media == song and extra is None  # um player só: como antes
    assert preview_sources_at(target, 10_000, two_players=True) == (None, None)


def test_music_never_lands_on_the_game_track_even_past_the_video():
    video, song = media("jogo.mp4", duration=5), media("musica.mp3", video=False, duration=4)
    target = project(video, song)
    add(target, video)
    end = target.timeline.tracks[0].clips[0].end
    music_under(target, song, start=end + 30)  # trilha do jogo está livre ali, mas é do jogo
    tracks = audio_tracks(target)
    assert len(tracks) == 2 and tracks[1].clips[0].media_id == song.media_id


def test_add_media_command_chooses_by_file_and_timeline():
    video, song = media("jogo.mp4"), media("musica.mp3", video=False)
    target = project(video, song)
    assert isinstance(add_media_command(target, song.media_id, 40), AddMediaToTimeline)
    add(target, video)
    assert add_media_command(target, song.media_id, 40) == AddAudioAtCursor(song.media_id, 40)
    assert isinstance(add_media_command(target, video.media_id, 40), AddMediaToTimeline)


def test_short_sound_effect_never_takes_the_music_out_of_the_preview():
    video, song = media("jogo.mp4", duration=20), media("musica.mp3", video=False, duration=40)
    whoosh = media("whoosh.wav", video=False, duration=1)
    target = project(video, song, whoosh)
    add(target, video)
    music_under(target, song, start=0)  # trilha 2: a 1 está com o som do jogo
    music_under(target, whoosh, start=700)  # depois do vídeo
    music_under(target, whoosh, start=300)  # com vídeo
    late = next(c for c in target.timeline.clips() if c.start == 700)
    execute(target, MoveClip(late.clip_id, 700, audio_tracks(target)[0].track_id))
    assert audio_tracks(target)[0].clips[-1].media_id == whoosh.media_id  # acima da música
    _, second = preview_sources_at(target, 710, two_players=True)
    assert second.media.media_id == song.media_id
    assert preview_at(target, 710).media.media_id == song.media_id
    assert extra_audio_at(target, 310).media.media_id == song.media_id
    assert extra_audio_at(target, 900) is None and preview_at(target, 900).media is song
