import hashlib
import hmac
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from common.config import settings
from common.errors import ApiError


@dataclass(frozen=True)
class Principal:
    user_id: str
    scopes: frozenset[str]
    role: str


def create_token(sub: str, scopes: list[str], role: str, hours: int = 12) -> str:
    now = datetime.now(timezone.utc)
    payload = {"sub": sub, "scope": " ".join(scopes), "role": role,
               "iat": now, "exp": now + timedelta(hours=hours)}
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def _unauthorized(code: str, message: str) -> ApiError:
    return ApiError(401, code, message, {"WWW-Authenticate": "Bearer"})


bearer = HTTPBearer(auto_error=False)


def decode_token(token: str) -> Principal:
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm],
                             options={"require": ["exp", "sub"]}, leeway=10)
    except jwt.ExpiredSignatureError:
        raise _unauthorized("token_expired", "El token expiró; vuelve a iniciar sesión")
    except jwt.InvalidSignatureError:
        raise _unauthorized("invalid_signature", "Firma inválida")
    except jwt.PyJWTError:
        raise _unauthorized("invalid_token", "Token mal formado o incompleto")
    return Principal(str(payload["sub"]), frozenset(str(payload.get("scope", "")).split()),
                     str(payload.get("role", "usuario")))


def get_principal(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> Principal:
    if credentials is None:
        raise _unauthorized("token_missing", "Falta la cabecera Authorization: Bearer <token>")
    return decode_token(credentials.credentials)


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt_hex, digest_hex = stored.split("$")
    except ValueError:
        return False
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1, dklen=32)
    return hmac.compare_digest(digest.hex(), digest_hex)
