"""Sobras de execuções interrompidas: só o que a exportação anotou, com o nome exato, de um
processo que acabou; temporários do sistema e do cache só com mais de um dia."""

import os
import time

from app.infrastructure.filesystem.leftovers import RenderJournal, clean_leftovers, pid_alive

HEX = "0123456789abcdef0123456789abcdef"
DAY = 24 * 3600


def leftover_export(folder):
    work = folder / ".aceclip-render-abc123"
    work.mkdir()
    (work / "video0000.mp4").write_bytes(b"x" * 1000)
    temporary = folder / f".meu video.{HEX}.tmp.mp4"
    temporary.write_bytes(b"y" * 500)
    return work, temporary


def test_recorded_leftovers_of_a_finished_process_are_removed(tmp_path):
    videos = tmp_path / "Vídeos"
    videos.mkdir()
    work, temporary = leftover_export(videos)
    mine = videos / "meu video.mp4"
    mine.write_bytes(b"do usuario")
    stranger = videos / ".aceclip-render-outro"  # não anotada: não é tocada
    stranger.mkdir()
    journal = RenderJournal(tmp_path / "dados")
    journal.begin([work, temporary])
    report = clean_leftovers(
        journal, tmp_path / "temp", tmp_path / "cache", alive=lambda _p, _s: False
    )
    assert (report.removed, report.freed_bytes) == (2, 1500)
    assert not work.exists() and not temporary.exists()
    assert mine.read_bytes() == b"do usuario" and stranger.is_dir()
    assert journal.entries() == [] and not list((tmp_path / "dados").glob("*.json"))


def test_a_running_export_and_odd_names_are_kept(tmp_path):
    work, temporary = leftover_export(tmp_path)
    mine = tmp_path / "importante.mp4"
    mine.write_bytes(b"z")
    journal = RenderJournal(tmp_path / "dados")
    journal.begin([work, temporary])
    journal.begin([mine, tmp_path, tmp_path / "relativo"])  # nomes fora do padrão
    journal.replace([{**e, "pid": 999999} if e["paths"][0] == str(mine) else e
                     for e in journal.entries()])  # fmt: skip
    alive = lambda pid, _since: pid == os.getpid()  # noqa: E731 - a primeira ainda exporta
    report = clean_leftovers(journal, tmp_path / "temp", tmp_path / "cache", alive=alive)
    assert report.removed == 0 and work.is_dir() and temporary.is_file() and mine.is_file()
    assert len(journal.entries()) == 1  # a de quem ainda roda fica anotada


def test_export_records_and_clears_itself(tmp_path):
    journal = RenderJournal(tmp_path)
    token = journal.begin([tmp_path / ".aceclip-render-x"])
    assert journal.entries()[0]["pid"] == os.getpid()
    journal.end(token)
    assert journal.entries() == [] and not (tmp_path / "exportacoes_em_andamento.json").exists()


def test_old_temporaries_go_and_young_ones_stay(tmp_path):
    temp, cache = tmp_path / "temp", tmp_path / "cache"
    old_dir, young_dir, other = (
        temp / "aceclip-still-1",
        temp / "aceclip-render-2",
        temp / "outro-app",
    )
    for folder in (old_dir, young_dir, other):
        folder.mkdir(parents=True)
    stale = cache / "preview_frames" / f".chave.{HEX}.tmp.png"
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b"p")
    kept = cache / "preview_frames" / "chave.png"
    kept.write_bytes(b"q")
    now = time.time()
    for path in (old_dir, other, stale, kept):
        os.utime(path, (now - 2 * DAY, now - 2 * DAY))
    report = clean_leftovers(RenderJournal(tmp_path / "dados"), temp, cache, now=now)
    assert report.removed == 2 and not old_dir.exists() and not stale.exists()
    assert young_dir.is_dir() and other.is_dir() and kept.is_file()


def test_pid_alive_and_a_reused_number():
    assert pid_alive(os.getpid()) and pid_alive(os.getpid(), since=time.time())
    assert not pid_alive(2**22 + 7)
    # este processo foi criado depois de uma anotação de ontem: o número foi reaproveitado
    assert not pid_alive(os.getpid(), since=time.time() - DAY)


def test_an_export_started_during_the_cleanup_keeps_its_note(tmp_path):
    journal = RenderJournal(tmp_path / "dados")
    work, temporary = leftover_export(tmp_path)
    journal.begin([work, temporary])
    late = []

    def alive(pid, since):
        if not late:  # começa outra exportação enquanto a limpeza roda
            late.append(journal.begin([tmp_path / ".aceclip-render-nova"]))
        return False

    clean_leftovers(journal, tmp_path / "temp", tmp_path / "cache", alive=alive)
    assert [e["id"] for e in journal.entries()] == late and not work.exists()
