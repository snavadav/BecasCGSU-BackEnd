"""
Limitador de intentos en memoria (ventana deslizante), sin dependencias.

Limitación conocida: en Vercel cada instancia serverless tiene su propia
memoria, así que el límite es por instancia. Frena ataques de fuerza bruta
sencillos; para un límite global usar un almacén compartido (p. ej. Redis)
o reglas del firewall de Vercel.
"""
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

from core import config


class RateLimiter:
    def __init__(self, max_attempts: int, window_seconds: int):
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, bucket: deque, now: float) -> None:
        while bucket and now - bucket[0] > self.window_seconds:
            bucket.popleft()

    def hit(self, key: str) -> None:
        """Registra un intento; lanza 429 si se supera el límite."""
        now = time.monotonic()
        with self._lock:
            bucket = self._hits[key]
            self._prune(bucket, now)
            if len(bucket) >= self.max_attempts:
                retry_after = int(self.window_seconds - (now - bucket[0])) + 1
                raise HTTPException(
                    status_code=429,
                    detail="Demasiados intentos. Intenta de nuevo más tarde.",
                    headers={"Retry-After": str(max(retry_after, 1))},
                )
            bucket.append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._hits.clear()


def client_ip(request: Request) -> str:
    """
    IP real del cliente, sin confiar en cabeceras que el cliente pueda falsificar.

    - En Vercel (VERCEL=1): X-Vercel-Forwarded-For, que la plataforma sobrescribe.
    - Detrás de un proxy propio (Nginx): la cabecera de CLIENT_IP_HEADER
      (p. ej. X-Real-IP), solo si la conexión viene de un proxy de TRUSTED_PROXIES.
    - En cualquier otro caso: la IP de la conexión TCP.
    """
    peer = request.client.host if request.client else "unknown"

    if config.RUNNING_ON_VERCEL:
        vercel_ip = request.headers.get("x-vercel-forwarded-for")
        if vercel_ip:
            return vercel_ip.split(",")[0].strip()
        return peer

    if config.CLIENT_IP_HEADER and peer in config.TRUSTED_PROXIES:
        forwarded = request.headers.get(config.CLIENT_IP_HEADER)
        if forwarded:
            return forwarded.split(",")[0].strip()

    return peer
