"""Configuración común de las tres APIs: errores, CORS para el frontend de Vercel y /health para Render."""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from common.config import settings
from common.errors import register_error_handlers


def configure_app(app: FastAPI) -> None:
    register_error_handlers(app)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_origin_regex=settings.cors_origin_regex,
        allow_credentials=False,  # la autenticación va en Authorization: Bearer, no en cookies
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "If-None-Match"],
        expose_headers=["ETag", "Retry-After", "Idempotent-Replayed"],
        max_age=600,
    )

    @app.get("/health", include_in_schema=False)
    def health() -> dict:
        return {"status": "ok"}
