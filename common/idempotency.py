from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from common.errors import ApiError
from common.models import IdempotencyRecord

TTL = timedelta(hours=24)


def run_idempotent(db: Session, consumer: str, endpoint: str, raw_key: str | None,
                   status_code: int, operation: Callable[[], BaseModel]) -> JSONResponse:
    """Operación + registro de la clave en UNA transacción: misma clave en 24 h = misma respuesta."""
    key = (raw_key or "").strip()
    if not key:
        raise ApiError(400, "missing_idempotency_key", "Falta la cabecera Idempotency-Key")
    if len(key) > 64:
        raise ApiError(400, "invalid_idempotency_key", "Idempotency-Key excede 64 caracteres")

    now = datetime.now(timezone.utc)
    rec = db.scalar(select(IdempotencyRecord).where(
        IdempotencyRecord.consumer == consumer, IdempotencyRecord.endpoint == endpoint,
        IdempotencyRecord.key == key))
    if rec is not None:
        created = rec.created_at if rec.created_at.tzinfo else rec.created_at.replace(tzinfo=timezone.utc)
        if now - created <= TTL:
            return JSONResponse(status_code=rec.status_code, content=rec.response_body,
                                headers={"Idempotent-Replayed": "true"})
        db.delete(rec)  # venció la ventana: la clave puede reutilizarse
        db.flush()

    body = operation().model_dump(mode="json")
    db.add(IdempotencyRecord(consumer=consumer, endpoint=endpoint, key=key,
                             status_code=status_code, response_body=body, created_at=now))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ApiError(409, "concurrent_request", "Petición duplicada en curso; reintenta")
    return JSONResponse(status_code=status_code, content=body)
