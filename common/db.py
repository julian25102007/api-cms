import os
import tempfile
from collections.abc import Iterator
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from common.config import settings


class Base(DeclarativeBase):
    pass


def normalize_database_url(url: str) -> str:
    """Acepta mysql:// (lo que muestra Aiven) y lo convierte a mysql+pymysql://, con utf8mb4."""
    if url.startswith("mysql://"):
        url = "mysql+pymysql://" + url[len("mysql://"):]
    if url.startswith("mysql+pymysql://"):
        parts = urlsplit(url)
        query = dict(parse_qsl(parts.query))
        query.setdefault("charset", "utf8mb4")
        url = urlunsplit(parts._replace(query=urlencode(query)))
    return url


def _ssl_connect_args() -> dict:
    """Aiven exige TLS. settings.database_ssl_ca puede ser el PEM completo o una ruta a un .pem."""
    value = settings.database_ssl_ca
    if not value:
        return {}
    if os.path.exists(value):
        return {"ssl": {"ca": value}}
    pem = value.replace("\\n", "\n")  # en paneles de hosting los saltos llegan como \n literal
    fd, path = tempfile.mkstemp(prefix="db-ca-", suffix=".pem")
    with os.fdopen(fd, "w") as fh:
        fh.write(pem)
    return {"ssl": {"ca": path}}


DATABASE_URL = normalize_database_url(settings.database_url)
_url = make_url(DATABASE_URL)
_is_sqlite = _url.get_backend_name() == "sqlite"

engine_kwargs: dict = {"pool_pre_ping": True}
if _is_sqlite:
    engine_kwargs["connect_args"] = {"check_same_thread": False}
else:
    engine_kwargs.update(
        pool_recycle=280,   # Aiven/Render cierran conexiones inactivas; reciclar antes de ese corte
        pool_size=5,        # planes pequeños de MySQL tienen pocas conexiones máximas
        max_overflow=5,
        connect_args=_ssl_connect_args(),
    )

engine = create_engine(DATABASE_URL, **engine_kwargs)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
