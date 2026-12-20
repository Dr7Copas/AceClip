"""Instalação de modelos: download de um servidor local (127.0.0.1, sem internet),
conferência de tamanho e SHA-256, cancelamento, espaço em disco e remoção."""

import hashlib
import threading
import urllib.request
from dataclasses import replace
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from app.application.task_manager import TaskCancelled
from app.domain.models import ModelError, ModelSpec
from app.infrastructure.models import FileModelStore
from app.infrastructure.models import store as store_module

CONTENT = bytes(range(256)) * 9000  # ~2,3 MB: vários pedaços de 1 MB
SPEC = ModelSpec(
    model_id="teste",
    name="Modelo de teste",
    purpose="testes",
    file_name="modelo-teste.bin",
    url="https://exemplo.invalid/modelo-teste.bin",
    size=len(CONTENT),
    sha256=hashlib.sha256(CONTENT).hexdigest(),
    license_name="MIT",
    license_url="https://exemplo.invalid/licenca",
)


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = self.server.routes.get(self.path)
        self.server.requests.append(dict(self.headers))
        if body is None:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    httpd.routes = {"/modelo-teste.bin": CONTENT}
    httpd.requests = []
    thread = threading.Thread(target=httpd.serve_forever, args=(0.02,), daemon=True)
    thread.start()
    yield httpd
    httpd.shutdown()
    httpd.server_close()


def local_opener(server, request, timeout):
    """O catálogo só aceita HTTPS; o teste troca a origem pelo servidor local."""
    path = urllib.request.urlparse(request.full_url).path
    local = urllib.request.Request(
        f"http://127.0.0.1:{server.server_port}{path}", headers=dict(request.header_items())
    )
    return urllib.request.urlopen(local, timeout=timeout)


@pytest.fixture
def store(tmp_path, server):
    return FileModelStore(tmp_path / "models", opener=partial(local_opener, server))


def leftovers(tmp_path):
    return sorted(p.name for p in (tmp_path / "models").rglob("*") if p.is_file())


def test_download_reports_progress_and_installs_after_checking(store, server, tmp_path):
    seen = []

    path = store.download(SPEC, seen.append, lambda: None)

    assert path == tmp_path / "models" / "teste" / "modelo-teste.bin"
    assert path.read_bytes() == CONTENT and store.installed_path(SPEC) == path
    assert seen[-1] == 1.0 and len(seen) == 3 and seen == sorted(seen)
    assert leftovers(tmp_path) == ["modelo-teste.bin"]
    assert server.requests[0]["User-Agent"] == "AceClip"


@pytest.mark.parametrize(
    "body",
    [CONTENT[:-1] + b"x", CONTENT[:-10], CONTENT + b"extra"],
    ids=["sha-diferente", "menor", "maior"],
)
def test_a_file_that_does_not_match_is_never_installed(store, server, tmp_path, body):
    server.routes["/modelo-teste.bin"] = body
    with pytest.raises(ModelError, match="não confere"):
        store.download(SPEC, lambda f: None, lambda: None)
    assert leftovers(tmp_path) == [] and store.installed_path(SPEC) is None


def test_http_error_and_no_connection_are_readable(store, tmp_path):
    missing = replace(SPEC, url="https://exemplo.invalid/nao-existe.bin")
    with pytest.raises(ModelError, match="HTTP 404"):
        store.download(missing, lambda f: None, lambda: None)
    offline = FileModelStore(
        tmp_path / "models",
        opener=lambda request, timeout: (_ for _ in ()).throw(OSError("rede fora")),
    )
    with pytest.raises(ModelError, match=r"Sem conexão com exemplo\.invalid"):
        offline.download(SPEC, lambda f: None, lambda: None)
    assert leftovers(tmp_path) == []


def test_cancel_leaves_nothing_behind(store, tmp_path):
    calls = []

    def check():
        calls.append(1)
        if len(calls) == 2:
            raise TaskCancelled()

    with pytest.raises(TaskCancelled):
        store.download(SPEC, lambda f: None, check)
    assert leftovers(tmp_path) == []


def test_not_enough_free_space_is_refused_before_downloading(store, server, monkeypatch):
    usage = type("Usage", (), {"free": SPEC.size})()
    monkeypatch.setattr(store_module.shutil, "disk_usage", lambda path: usage)
    with pytest.raises(ModelError, match="Espaço insuficiente"):
        store.download(SPEC, lambda f: None, lambda: None)
    assert server.requests == []


def test_leftover_part_from_an_interrupted_install_is_cleaned(store, tmp_path):
    folder = tmp_path / "models" / "teste"
    folder.mkdir(parents=True)
    (folder / ".modelo-teste.bin.antigo.part").write_bytes(b"meio")
    store.download(SPEC, lambda f: None, lambda: None)
    assert leftovers(tmp_path) == ["modelo-teste.bin"]


def test_startup_cleans_an_interrupted_download(store, tmp_path):
    folder = tmp_path / "models" / "teste"
    folder.mkdir(parents=True)
    (folder / ".modelo-teste.bin.abc.part").write_bytes(b"x" * 1000)
    store.clean_partials(SPEC)
    assert leftovers(tmp_path) == []
    store.clean_partials(replace(SPEC, model_id="outro"))  # pasta inexistente: nada


def test_install_from_another_drive_needs_free_space(store, tmp_path, monkeypatch):
    own = tmp_path / "modelo.bin"
    own.write_bytes(CONTENT)
    real_stat = store_module.os.stat
    calls = []

    def other_drive(path, *args, **kwargs):
        result = real_stat(path, *args, **kwargs)
        calls.append(path)
        if Path(path) == own:
            return type("Stat", (), {"st_dev": result.st_dev + 1, "st_size": result.st_size})()
        return result

    usage = type("Usage", (), {"free": SPEC.size})()
    monkeypatch.setattr(store_module.os, "stat", other_drive)
    monkeypatch.setattr(store_module.shutil, "disk_usage", lambda path: usage)
    with pytest.raises(ModelError, match="Espaço insuficiente"):
        store.install_file(SPEC, own, lambda f: None, lambda: None)


def test_install_from_a_file_the_user_already_has(store, tmp_path):
    own = tmp_path / "Downloads com acento é" / "modelo.bin"
    own.parent.mkdir()
    own.write_bytes(CONTENT)
    seen = []

    path = store.install_file(SPEC, own, seen.append, lambda: None)

    assert path.read_bytes() == CONTENT and own.exists()  # o original fica
    assert seen[-1] == 1.0
    # na mesma unidade é um link físico: não ocupa o dobro
    assert path.stat().st_ino == own.stat().st_ino
    assert store.install_file(SPEC, path, lambda f: None, lambda: None) == path  # já é ele


def test_install_from_a_wrong_file_is_refused(store, tmp_path):
    other = tmp_path / "outro.bin"
    other.write_bytes(CONTENT[:-1] + b"x")
    with pytest.raises(ModelError, match="não confere"):
        store.install_file(SPEC, other, lambda f: None, lambda: None)
    with pytest.raises(ModelError, match="Não foi possível ler"):
        store.install_file(SPEC, tmp_path / "sumiu.bin", lambda f: None, lambda: None)
    assert store.installed_path(SPEC) is None


def test_remove_deletes_the_file_and_the_empty_folder(store, tmp_path, monkeypatch):
    path = store.download(SPEC, lambda f: None, lambda: None)

    def in_use(self, missing_ok=False):
        raise PermissionError(13, "em uso")

    monkeypatch.setattr(Path, "unlink", in_use)
    with pytest.raises(ModelError, match="em uso"):
        store.remove(SPEC)
    monkeypatch.undo()
    store.remove(SPEC)
    assert not path.exists() and not path.parent.exists()
    store.remove(SPEC)  # já removido: nada a fazer


def test_catalog_entries_are_checked():
    with pytest.raises(ValueError, match="HTTPS"):
        replace(SPEC, url="http://exemplo.invalid/a.bin")
    with pytest.raises(ValueError, match="nome de arquivo"):
        replace(SPEC, file_name="modelo é.bin")
