"""Crea o repara .env con JWT_SECRET y VISITOR_SALT aleatorios: python scripts/init_env.py"""
import secrets
from pathlib import Path

env = Path(__file__).resolve().parent.parent / ".env"
lines = env.read_text(encoding="utf-8").splitlines() if env.exists() else []
values = {l.split("=", 1)[0]: l.split("=", 1)[1] for l in lines if "=" in l and not l.startswith("#")}
changed = False
for key in ("JWT_SECRET", "VISITOR_SALT"):
    if len(values.get(key, "")) < 32:
        values[key] = secrets.token_hex(32)
        changed = True
values.setdefault("DATABASE_URL", "mysql+pymysql://cms:cms@localhost:3306/cms?charset=utf8mb4")
values.setdefault("DATABASE_SSL_CA", "")
values.setdefault("DEPLOY_HOOK_URL", "")
values.setdefault("CORS_ORIGINS", "http://localhost:5173")
values.setdefault("CORS_ORIGIN_REGEX", "")
env.write_text("\n".join(f"{k}={v}" for k, v in values.items()) + "\n", encoding="utf-8")
print(".env listo." if changed else ".env ya tenía secretos válidos; no se cambiaron.")
