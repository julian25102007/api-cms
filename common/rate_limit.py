import threading
import time
from collections import defaultdict, deque

from fastapi import Depends

from common.errors import ApiError
from common.security import Principal, get_principal


class SlidingWindowLimiter:
    """Límite por (consumidor, operación) en 60 s. En memoria: en producción usar Redis."""

    def __init__(self) -> None:
        self._hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, consumer: str, operation: str, limit: int) -> None:
        now = time.monotonic()
        with self._lock:
            q = self._hits[(consumer, operation)]
            while q and now - q[0] >= 60:
                q.popleft()
            if len(q) >= limit:
                retry = max(1, int(60 - (now - q[0])))
                raise ApiError(429, "rate_limited", f"Límite de {limit} peticiones por minuto excedido",
                               {"Retry-After": str(retry)})
            q.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = SlidingWindowLimiter()


def guard(scope: str, operation: str, limit_per_minute: int):
    """Autentica (401), autoriza por scope (403) y limita tráfico (429), en ese orden."""

    def dependency(principal: Principal = Depends(get_principal)) -> Principal:
        if scope not in principal.scopes:
            raise ApiError(403, "forbidden", f"Se requiere el scope {scope}")
        limiter.check(principal.user_id, operation, limit_per_minute)
        return principal

    return dependency
