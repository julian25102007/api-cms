import os
import tempfile

# Por defecto SQLite temporal. Para probar contra MySQL: TEST_DATABASE_URL=mysql+pymysql://... pytest
# ¡Ojo! Esa base se vacía (drop_all) en cada prueba: usa una base de pruebas, nunca la de producción.
_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False).name
os.environ.update({
    "DATABASE_URL": os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_db}",
    "JWT_SECRET": "secreto-de-pruebas-de-32-caracteres-min",
    "VISITOR_SALT": "sal-de-pruebas-0123456789",
})

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from common import models  # noqa: E402
from common.db import Base, SessionLocal, engine  # noqa: E402
from common.rate_limit import limiter  # noqa: E402
from common.security import create_token, hash_password  # noqa: E402
from common.scopes import ADMIN_SCOPES, GENERATOR_SCOPES  # noqa: E402
from cms_api.main import app as cms_app  # noqa: E402
from interfaz_api.main import app as interfaz_app  # noqa: E402
from metricas_api.main import app as metricas_app  # noqa: E402


@pytest.fixture()
def env():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    limiter.reset()
    with SessionLocal() as db:
        admin = models.User(email="admin@correo.com", password_hash=hash_password("admin12345"),
                            display_name="Admin", role="admin")
        db.add(admin)
        db.flush()
        author = models.Author(user_id=admin.user_id, display_name="Admin")
        category = models.Category(name="General", slug="general")
        db.add_all([author, category])
        db.commit()
        refs = {"author_id": str(author.author_id), "category_id": str(category.category_id)}
    return {
        "cms": TestClient(cms_app),
        "interfaz": TestClient(interfaz_app),
        "metricas": TestClient(metricas_app),
        "refs": refs,
        "generador": {"Authorization": "Bearer " + create_token("generador", GENERATOR_SCOPES, "generador")},
    }


def auth(token: str, key: str | None = None) -> dict:
    h = {"Authorization": f"Bearer {token}"}
    if key:
        h["Idempotency-Key"] = key
    return h
