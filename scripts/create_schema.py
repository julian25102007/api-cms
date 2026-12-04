"""Crea las tablas en la base configurada (DATABASE_URL). Idempotente."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from common import models  # noqa: E402,F401
from common.db import Base, engine  # noqa: E402

Base.metadata.create_all(engine)
print("Tablas listas:", ", ".join(sorted(Base.metadata.tables)))
