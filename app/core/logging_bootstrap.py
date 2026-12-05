"""Liga a infraestrutura de logs na inicialização do AceClip."""

import logging
import os
import platform
import sys
from collections.abc import Mapping
from importlib import metadata
from pathlib import Path

from app.infrastructure.logging import (
    LoggingSetupError,
    configure_logging,
    install_exception_hooks,
    is_valid_log_level,
    parse_log_level,
)

LOG_LEVEL_ENV = "ACECLIP_LOG_LEVEL"

_logger = logging.getLogger(__name__)


def default_log_dir(environ: Mapping[str, str] = os.environ) -> Path:
    # Provisório: a Etapa 0.4 centraliza os caminhos do app em infrastructure/filesystem.
    base = environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "AceClip" / "logs"


def setup_logging(
    environ: Mapping[str, str] = os.environ, log_dir: Path | None = None
) -> Path | None:
    """Configura logs e hooks de exceção. Retorna o arquivo de log, ou ``None`` se
    só o console estiver disponível (a falha é registrada, mas não impede o app de abrir).
    """
    raw_level = environ.get(LOG_LEVEL_ENV)
    level = parse_log_level(raw_level)
    target_dir = log_dir or default_log_dir(environ)

    try:
        log_file = configure_logging(target_dir, level)
    except LoggingSetupError:
        logging.basicConfig(level=level)
        _logger.exception("Logs em arquivo indisponíveis; usando apenas o console")
        log_file = None

    install_exception_hooks()

    if raw_level is not None and not is_valid_log_level(raw_level):
        _logger.warning(
            "%s=%r inválido; usando %s", LOG_LEVEL_ENV, raw_level, logging.getLevelName(level)
        )
    _logger.info(
        "AceClip %s iniciando | Python %s | %s | log: %s",
        _app_version(),
        sys.version.split()[0],
        platform.platform(),
        log_file,
    )
    return log_file


def _app_version() -> str:
    try:
        return metadata.version("aceclip")
    except metadata.PackageNotFoundError:
        return "desconhecida"
