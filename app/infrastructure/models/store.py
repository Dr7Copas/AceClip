"""Modelos instalados pelo app em ``<dados>/models/<id>/<arquivo>``.

Download e instalação a partir de um arquivo passam pela mesma regra: o conteúdo só vai
para o nome final depois de conferido o tamanho e o SHA-256 do catálogo. Enquanto isso fica
num ``.part`` na mesma pasta, apagado em erro ou cancelamento. Só a biblioteca padrão.
"""

import contextlib
import hashlib
import logging
import os
import shutil
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable
from pathlib import Path

from app.domain.models import ModelError, ModelSpec

CHUNK = 1024 * 1024
TIMEOUT_SECONDS = 30.0
FREE_SPACE_MARGIN = 200 * 1024 * 1024  # além do próprio modelo
USER_AGENT = "AceClip"  # genérico: nada do usuário nos cabeçalhos

Opener = Callable[[urllib.request.Request, float], object]
_logger = logging.getLogger(__name__)


def _open(request: urllib.request.Request, timeout: float):
    return urllib.request.urlopen(request, timeout=timeout)


class FileModelStore:
    def __init__(self, root: Path, opener: Opener = _open) -> None:
        self._root = root
        self._opener = opener

    def location(self, spec: ModelSpec) -> Path:
        return self._root / spec.model_id / spec.file_name

    def installed_path(self, spec: ModelSpec) -> Path | None:
        """Instalado = arquivo no lugar com o tamanho do catálogo (o SHA-256 é conferido na
        instalação; conferir 574 MB a cada abertura custaria segundos)."""
        path = self.location(spec)
        try:
            return path if path.stat().st_size == spec.size else None
        except OSError:
            return None

    # --- instalar ---
    def download(
        self, spec: ModelSpec, on_progress: Callable[[float], None], check: Callable[[], None]
    ) -> Path:
        folder = self._prepare(spec)
        part = folder / f".{spec.file_name}.{uuid.uuid4().hex}.part"
        request = urllib.request.Request(spec.url, headers={"User-Agent": USER_AGENT})
        try:
            digest = hashlib.sha256()
            received = 0
            with self._fetch(request) as response, part.open("wb") as target:
                while chunk := response.read(CHUNK):
                    check()
                    received += len(chunk)
                    if received > spec.size:
                        raise ModelError(_mismatch(spec))
                    digest.update(chunk)
                    target.write(chunk)
                    on_progress(received / spec.size)
            if received != spec.size or digest.hexdigest() != spec.sha256:
                raise ModelError(_mismatch(spec))
            return self._finish(spec, part)
        except OSError as error:  # disco cheio, conexão caída no meio, etc.
            raise ModelError(f"O download falhou: {_reason(error)}") from error
        finally:
            with contextlib.suppress(OSError):
                part.unlink(missing_ok=True)

    def install_file(
        self,
        spec: ModelSpec,
        source: Path,
        on_progress: Callable[[float], None],
        check: Callable[[], None],
    ) -> Path:
        """Instala uma cópia que o usuário já tem (sem baixar de novo), conferida antes.

        Na mesma unidade usa um link físico: não ocupa espaço a mais e o original pode ser
        apagado depois. Em outra unidade, copia."""
        try:
            size = source.stat().st_size
        except OSError as error:
            raise ModelError(f"Não foi possível ler o arquivo: {_reason(error)}") from error
        if size != spec.size:
            raise ModelError(_mismatch(spec))
        digest = hashlib.sha256()
        read = 0
        try:
            with source.open("rb") as stream:
                while chunk := stream.read(CHUNK):
                    check()
                    digest.update(chunk)
                    read += len(chunk)
                    on_progress(0.9 * read / spec.size)
        except OSError as error:
            raise ModelError(f"Não foi possível ler o arquivo: {_reason(error)}") from error
        if digest.hexdigest() != spec.sha256:
            raise ModelError(_mismatch(spec))
        final = self.location(spec)
        if final.exists() and os.path.samefile(final, source):
            return final
        try:
            final.parent.mkdir(parents=True, exist_ok=True)
            same_drive = os.stat(final.parent).st_dev == os.stat(source).st_dev
        except OSError:
            same_drive = False
        # mesma unidade: link físico, sem espaço a mais; outra unidade: cópia inteira
        folder = self._prepare(spec, needed=0 if same_drive else None)
        part = folder / f".{spec.file_name}.{uuid.uuid4().hex}.part"
        try:
            try:
                os.link(source, part)
            except OSError:  # outra unidade ou sistema sem links
                check()
                shutil.copyfile(source, part)
            on_progress(1.0)
            return self._finish(spec, part)
        except OSError as error:
            raise ModelError(f"Não foi possível instalar: {_reason(error)}") from error
        finally:
            with contextlib.suppress(OSError):
                part.unlink(missing_ok=True)

    # --- remover ---
    def remove(self, spec: ModelSpec) -> None:
        """Apaga só a cópia instalada pelo app (nunca a pasta de desenvolvimento)."""
        folder = self.location(spec).parent
        try:
            self.location(spec).unlink(missing_ok=True)
        except PermissionError as error:
            raise ModelError(
                "O modelo está em uso (por exemplo, numa análise em andamento). "
                "Espere terminar e tente de novo."
            ) from error
        except OSError as error:
            raise ModelError(f"Não foi possível remover: {_reason(error)}") from error
        self._clean_partial(folder)
        with contextlib.suppress(OSError):
            folder.rmdir()  # só se ficou vazia

    def clean_partials(self, spec: ModelSpec) -> None:
        """Apaga restos de um download interrompido (ex.: app fechado à força no meio)."""
        self._clean_partial(self.location(spec).parent)

    # --- auxiliares ---
    def _fetch(self, request: urllib.request.Request):
        try:
            return self._opener(request, TIMEOUT_SECONDS)
        except urllib.error.HTTPError as error:
            raise ModelError(f"O servidor recusou o download (HTTP {error.code}).") from error
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise ModelError(
                f"Sem conexão com {request.host or 'o servidor'}: {_reason(error)}"
            ) from error

    def _prepare(self, spec: ModelSpec, needed: int | None = None) -> Path:
        folder = self.location(spec).parent
        try:
            folder.mkdir(parents=True, exist_ok=True)
            free = shutil.disk_usage(folder).free
        except OSError as error:
            raise ModelError(f"Não foi possível usar a pasta {folder}: {_reason(error)}") from error
        self._clean_partial(folder)
        need = spec.size + FREE_SPACE_MARGIN if needed is None else needed
        if free < need:
            raise ModelError(
                f"Espaço insuficiente em {folder.anchor or folder}: são necessários "
                f"{_megabytes(need)} e há {_megabytes(free)} livres."
            )
        return folder

    def _finish(self, spec: ModelSpec, part: Path) -> Path:
        final = self.location(spec)
        os.replace(part, final)
        _logger.info("Modelo instalado: %s", final)
        return final

    @staticmethod
    def _clean_partial(folder: Path) -> None:
        """Restos de uma instalação interrompida (ex.: app fechado no meio do download)."""
        for leftover in folder.glob(".*.part") if folder.is_dir() else ():
            with contextlib.suppress(OSError):
                leftover.unlink()


def _mismatch(spec: ModelSpec) -> str:
    return (
        f"O arquivo não confere com o {spec.name} publicado (tamanho ou SHA-256 diferente). "
        "Nada foi instalado."
    )


def _reason(error: BaseException) -> str:
    reason = getattr(error, "reason", None) or getattr(error, "strerror", None) or error
    return str(reason)


def _megabytes(value: int) -> str:
    return f"{value / 1_000_000:,.0f} MB".replace(",", ".")
