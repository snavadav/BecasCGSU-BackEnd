"""Configuración de seguridad leída de variables de entorno."""
import os


def _env_list(name: str, default: str) -> list[str]:
    raw = os.environ.get(name, default)
    return [item.strip().rstrip("/") for item in raw.split(",") if item.strip()]


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


# Orígenes del frontend autorizados para CORS (separados por comas).
# Ej. en Vercel: CORS_ORIGINS=https://becascgsu.vercel.app
CORS_ORIGINS = _env_list("CORS_ORIGINS", "http://localhost:5173")

# Swagger/ReDoc. Se recomienda ENABLE_DOCS=false en producción.
ENABLE_DOCS = _env_bool("ENABLE_DOCS", True)

# Detección de la IP real del cliente (para el límite de intentos).
# Vercel define VERCEL=1 automáticamente.
RUNNING_ON_VERCEL = os.environ.get("VERCEL") == "1"
# Detrás de Nginx: CLIENT_IP_HEADER=X-Real-IP. Vacío = usar la IP de la conexión.
CLIENT_IP_HEADER = os.environ.get("CLIENT_IP_HEADER", "").strip().lower()
# Solo se acepta CLIENT_IP_HEADER si la conexión viene de uno de estos proxies.
TRUSTED_PROXIES = set(_env_list("TRUSTED_PROXIES", "127.0.0.1,::1"))

# Límites de intentos para endpoints de autenticación.
LOGIN_MAX_ATTEMPTS = int(os.environ.get("LOGIN_MAX_ATTEMPTS", "5"))
LOGIN_WINDOW_SECONDS = int(os.environ.get("LOGIN_WINDOW_SECONDS", "300"))
REGISTER_MAX_ATTEMPTS = int(os.environ.get("REGISTER_MAX_ATTEMPTS", "5"))
REGISTER_WINDOW_SECONDS = int(os.environ.get("REGISTER_WINDOW_SECONDS", "3600"))
