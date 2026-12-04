"""Crea el admin, su autor, la categoría General y los datos base.
Uso: python scripts/seed_admin.py admin@correo.com 'contraseña-larga'"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402

from common import models  # noqa: E402
from common.db import Base, SessionLocal, engine  # noqa: E402
from common.security import hash_password  # noqa: E402

if len(sys.argv) != 3:
    sys.exit("Uso: python scripts/seed_admin.py <correo> <contraseña>")
email, password = sys.argv[1].strip().lower(), sys.argv[2]
if len(password) < 8:
    sys.exit("La contraseña debe tener al menos 8 caracteres")

Base.metadata.create_all(engine)
with SessionLocal() as db:
    user = db.scalar(select(models.User).where(models.User.email == email))
    if user is None:
        user = models.User(email=email, password_hash=hash_password(password), display_name="Administrador", role="admin")
        db.add(user)
        db.flush()
    author = db.scalar(select(models.Author).where(models.Author.user_id == user.user_id))
    if author is None:
        db.add(models.Author(user_id=user.user_id, display_name=user.display_name))
    if db.scalar(select(models.Category).where(models.Category.slug == "general")) is None:
        db.add(models.Category(name="General", slug="general"))
    db.commit()
    print("Admin listo:", email)
