"""Tamanho, limite e limpeza do cache (Etapa 7.3).

Dois grupos, pelo custo de refazer (medido na 7.1 com uma live de 114 min):
- rápido: miniaturas (0,4 s), formas de onda (12 s) e quadros do preview (0,3 s)
  e trechos com efeitos (segundos cada; têm limite próprio);
- demorado: transcrições (minutos na placa, mais de 1 h sem ela; guardam o texto das falas),
  leituras da imagem e das músicas e análises de destaques.

O limite automático só apaga o grupo rápido, os mais antigos primeiro; o demorado só sai
quando o usuário pede. Só arquivos: as pastas ficam (quem grava cria o temporário dentro
delas), arquivos ``.*`` em andamento ficam (as sobras velhas são da limpeza ao abrir) e um
arquivo aberto (o Windows não deixa apagar) fica para a próxima vez. Todos os leitores tratam
um arquivo que sumiu como "refazer".
"""

import contextlib
import logging
from pathlib import Path

from app.domain.cache import CacheUsage

QUICK_FOLDERS = (
    "thumbnails",
    "waveforms",
    "preview_frames",
    "preview_effects",
    "preview_transitions",
    "preview_captions",
)
# "footage" e "music": de análises que saíram na 9.2; seguem na lista para poder limpá-las
SLOW_FOLDERS = ("transcripts", "analysis", "footage", "music")
CACHE_LIMIT_BYTES = 1024**3  # rede de segurança: pelos números da 7.1, quase nunca chega

_logger = logging.getLogger(__name__)


class FileCacheStore:
    def __init__(self, cache_dir: Path, limit: int = CACHE_LIMIT_BYTES) -> None:
        self._dir = cache_dir
        self._limit = limit

    def usage(self) -> CacheUsage:
        def total(folders):
            return sum(size for _path, size, _time in self._files(folders))

        return CacheUsage(total(QUICK_FOLDERS), total(SLOW_FOLDERS))

    def clear(self, everything: bool) -> int:
        folders = QUICK_FOLDERS + (SLOW_FOLDERS if everything else ())
        freed = sum(self._remove(path, size) for path, size, _time in self._files(folders))
        _logger.info("Cache limpo (%s): %.1f MB", "tudo" if everything else "rápido", freed / 2**20)
        return freed

    def trim(self) -> int:
        files = sorted(self._files(QUICK_FOLDERS), key=lambda item: item[2])
        excess = sum(size for _path, size, _time in files) - self._limit
        freed = 0
        for path, size, _time in files:
            if freed >= excess:
                break
            freed += self._remove(path, size)
        if freed:
            _logger.info("Cache acima do limite: %.1f MB apagados", freed / 2**20)
        return freed

    def _files(self, folders) -> list[tuple[Path, int, float]]:
        found = []
        for name in folders:
            folder = self._dir / name
            if not folder.is_dir():
                continue
            for path in folder.rglob("*"):
                if path.name.startswith("."):
                    continue
                with contextlib.suppress(OSError):
                    if path.is_file():
                        stat = path.stat()
                        found.append((path, stat.st_size, stat.st_mtime))
        return found

    @staticmethod
    def _remove(path: Path, size: int) -> int:
        try:
            path.unlink()
        except FileNotFoundError:
            return 0
        except OSError as error:
            _logger.info("Não apagado agora (%s): %s", path.name, error)
            return 0
        return size
