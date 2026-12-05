"""Conversão de níveis de log vindos de configuração/ambiente."""

import logging

DEFAULT_LEVEL = logging.INFO

_NAMED_LEVELS = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
    "CRITICAL": logging.CRITICAL,
}


def parse_log_level(value: str | int | None, default: int = DEFAULT_LEVEL) -> int:
    """Converte ``"debug"``, ``"INFO"``, ``10`` etc. em nível do ``logging``.

    Valores ausentes ou inválidos retornam ``default`` em vez de interromper a
    inicialização: um ``ACECLIP_LOG_LEVEL`` digitado errado não deve impedir o app de abrir.
    """
    if value is None:
        return default
    if isinstance(value, int):
        return value if value in _NAMED_LEVELS.values() else default
    text = value.strip().upper()
    if text.isdigit():
        return parse_log_level(int(text), default)
    return _NAMED_LEVELS.get(text, default)


def is_valid_log_level(value: str | int | None) -> bool:
    sentinel = -1
    return parse_log_level(value, default=sentinel) != sentinel
