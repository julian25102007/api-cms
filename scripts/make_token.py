"""Genera un JWT para probar el frontend sin pasar por el login.
Uso:
  python scripts/make_token.py admin            # rol admin (Panel completo)
  python scripts/make_token.py generador        # solo content:read (Generador/build)
Requiere JWT_SECRET en .env (o en el entorno), el mismo valor que en Render."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from common.scopes import ADMIN_SCOPES, GENERATOR_SCOPES  # noqa: E402
from common.security import create_token  # noqa: E402

PROFILES = {
    "admin": ("admin@local", ADMIN_SCOPES, "admin"),
    "generador": ("generador", GENERATOR_SCOPES, "generador"),
}
name = sys.argv[1] if len(sys.argv) > 1 else "admin"
if name not in PROFILES:
    sys.exit(f"Perfil desconocido. Usa uno de: {', '.join(PROFILES)}")
sub, scopes, role = PROFILES[name]
print(create_token(sub, scopes, role, hours=12))
