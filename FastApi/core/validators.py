"""Validadores reutilizables para entradas del usuario."""
from typing import Annotated, Optional
from urllib.parse import urlparse
from uuid import UUID

from pydantic import AfterValidator, StringConstraints


def _uuid_str(value: str) -> str:
    try:
        return str(UUID(value))
    except (ValueError, AttributeError, TypeError):
        raise ValueError("Debe ser un UUID válido")


def _http_url(value: Optional[str]) -> Optional[str]:
    """Solo se aceptan enlaces http(s); bloquea javascript:, data:, etc."""
    if value is None:
        return value
    value = value.strip()
    if not value:
        return None
    if "://" not in value:
        # "udg.mx/becas" se acepta como dominio sin esquema, pero cualquier
        # prefijo tipo esquema ("javascript:", "data:", "vbscript:") se rechaza.
        prefix = value.split(":", 1)[0] if ":" in value else ""
        if prefix and "." not in prefix and "/" not in prefix:
            raise ValueError("La URL debe comenzar con http:// o https://")
    parsed = urlparse(value if "://" in value else f"https://{value}")
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise ValueError("La URL debe comenzar con http:// o https://")
    if any(ch.isspace() for ch in value):
        raise ValueError("La URL no puede contener espacios")
    return value


UUIDStr = Annotated[str, AfterValidator(_uuid_str)]
HttpUrlStr = Annotated[Optional[str], StringConstraints(max_length=2048), AfterValidator(_http_url)]


def is_uuid(value: str) -> bool:
    try:
        UUID(value)
        return True
    except (ValueError, AttributeError, TypeError):
        return False
