from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # MySQL 8. En Aiven: mysql+pymysql://usuario:contraseña@host:puerto/defaultdb
    database_url: str = "mysql+pymysql://cms:cms@localhost:3306/cms?charset=utf8mb4"
    # Certificado CA de Aiven (contenido PEM, o ruta a un archivo). Obligatorio en Aiven.
    database_ssl_ca: str | None = None
    jwt_secret: str = Field(min_length=32)  # RFC 7518: HS256 necesita 32+ bytes
    jwt_algorithm: str = "HS256"
    visitor_salt: str = Field(min_length=16)  # hashea visitor_id: no se guardan IPs ni IDs crudos
    deploy_hook_url: str | None = None
    # Orígenes del frontend separados por comas, p. ej. https://mi-cms.vercel.app,http://localhost:5173
    cors_origins: str = "http://localhost:5173"
    # Opcional, p. ej. https://mi-cms-.*\.vercel\.app para previews de Vercel
    cors_origin_regex: str | None = None

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
