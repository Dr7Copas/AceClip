"""Erros do domínio do AceClip."""


class DomainValidationError(ValueError):
    """Um valor viola uma regra do domínio (ex.: resolução ímpar, nome vazio)."""
