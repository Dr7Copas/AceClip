"""Configuração dos handlers de log do AceClip (arquivo rotativo + console)."""

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_FILE_NAME = "aceclip.log"
MAX_LOG_BYTES = 5 * 1024 * 1024
LOG_BACKUP_COUNT = 5
LOG_FORMAT = "%(asctime)s %(levelname)-8s [%(threadName)s] %(name)s: %(message)s"

# Marca os handlers criados aqui para que reconfigurar não duplique saídas
# nem remova handlers de terceiros (por exemplo, o caplog do pytest).
_HANDLER_MARK = "_aceclip_handler"


class LoggingSetupError(RuntimeError):
    """Não foi possível preparar o destino dos logs."""


def configure_logging(log_dir: Path, level: int = logging.INFO, *, console: bool = True) -> Path:
    """Configura o logger raiz e retorna o caminho do arquivo de log.

    Pode ser chamada novamente (por exemplo, ao mudar o nível): handlers anteriores
    do AceClip são fechados e substituídos.
    """
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise LoggingSetupError(f"Não foi possível criar a pasta de logs: {log_dir}") from error

    log_file = log_dir / LOG_FILE_NAME
    formatter = logging.Formatter(LOG_FORMAT)

    root = logging.getLogger()
    remove_aceclip_handlers(root)

    file_handler = RotatingFileHandler(
        log_file,
        maxBytes=MAX_LOG_BYTES,
        backupCount=LOG_BACKUP_COUNT,
        encoding="utf-8",
        delay=True,
    )
    _add_handler(root, file_handler, formatter)

    # Em builds --windowed (PyInstaller) sys.stderr pode ser None.
    if console and sys.stderr is not None:
        _add_handler(root, logging.StreamHandler(sys.stderr), formatter)

    root.setLevel(level)
    logging.captureWarnings(True)
    return log_file


def remove_aceclip_handlers(logger: logging.Logger) -> None:
    for handler in list(logger.handlers):
        if getattr(handler, _HANDLER_MARK, False):
            logger.removeHandler(handler)
            handler.close()


def _add_handler(
    logger: logging.Logger, handler: logging.Handler, formatter: logging.Formatter
) -> None:
    handler.setFormatter(formatter)
    setattr(handler, _HANDLER_MARK, True)
    logger.addHandler(handler)
