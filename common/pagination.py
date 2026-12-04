import base64
import uuid
from datetime import datetime, timezone

from common.errors import ApiError


def encode_cursor(article_id: uuid.UUID) -> str:
    return base64.urlsafe_b64encode(str(article_id).encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> uuid.UUID:
    try:
        return uuid.UUID(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode())
    except Exception:
        raise ApiError(400, "invalid_cursor", "cursor inválido")


def parse_limit(value: str | None, default: int = 50, maximum: int = 100) -> int:
    if value is None:
        return default
    try:
        n = int(value)
    except ValueError:
        raise ApiError(400, "invalid_limit", "limit debe ser un entero")
    if not 1 <= n <= maximum:
        raise ApiError(400, "invalid_limit", f"limit debe estar entre 1 y {maximum}")
    return n


def parse_iso8601(value: str) -> datetime:
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ApiError(422, "invalid_updated_since", "updated_since debe cumplir ISO 8601")
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
