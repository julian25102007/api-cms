"""Genera docs/schema.sql (DDL de MySQL 8) desde los modelos. Úsalo para crear el esquema a mano en Aiven."""
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
import os  # noqa: E402
os.environ.setdefault("DATABASE_URL", "mysql+pymysql://x:x@localhost/x")
os.environ.setdefault("JWT_SECRET", "x" * 32)
os.environ.setdefault("VISITOR_SALT", "x" * 16)

from sqlalchemy.dialects import mysql  # noqa: E402
from sqlalchemy.schema import CreateIndex, CreateTable  # noqa: E402

from common import models  # noqa: E402,F401
from common.db import Base  # noqa: E402

dialect = mysql.dialect()
parts = ["-- Generado por scripts/export_schema.py (MySQL 8). No editar a mano.\n"]
for table in Base.metadata.sorted_tables:
    parts.append(str(CreateTable(table).compile(dialect=dialect)).strip() + ";\n")
    for idx in table.indexes:
        parts.append(str(CreateIndex(idx).compile(dialect=dialect)).strip() + ";\n")
(root / "docs" / "schema.sql").write_text("\n".join(parts), encoding="utf-8")
print("docs/schema.sql escrito")
