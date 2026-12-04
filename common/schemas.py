import uuid
from datetime import datetime, timezone
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, field_validator

SLUG_PATTERN = r"^[a-z0-9]+(-[a-z0-9]+)*$"
MAX_TEMPLATE_CHARS = 2 * 1024 * 1024  # 2 MB, igual que la UI


def _iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


UtcDT = Annotated[datetime, PlainSerializer(_iso, return_type=str)]


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- Artículos (cms-api) ----------
class ArticleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slug: str = Field(min_length=3, max_length=80, pattern=SLUG_PATTERN)
    title: str = Field(min_length=5, max_length=150)
    summary: str | None = Field(default=None, max_length=300)
    body_markdown: str = Field(min_length=1, max_length=200_000)
    author_id: uuid.UUID
    category_id: uuid.UUID

    @field_validator("title")
    @classmethod
    def _single_line(cls, v: str) -> str:
        if "\n" in v or "\r" in v:
            raise ValueError("title no puede tener saltos de línea")
        return v


class ArticleCreated(_Out):
    article_id: uuid.UUID
    status: str
    created_at: UtcDT
    updated_at: UtcDT


class ArticlePublished(_Out):
    article_id: uuid.UUID
    status: str
    published_at: UtcDT
    updated_at: UtcDT


class ArticleSummary(_Out):
    article_id: uuid.UUID
    slug: str
    title: str
    status: str
    author_id: uuid.UUID
    category_id: uuid.UUID
    published_at: UtcDT | None
    updated_at: UtcDT


class BuildItem(_Out):
    article_id: uuid.UUID
    slug: str
    title: str
    summary: str | None
    body_markdown: str
    author_id: uuid.UUID
    category_id: uuid.UUID
    published_at: UtcDT


class BuildPage(BaseModel):
    items: list[BuildItem]
    next_cursor: str | None = None


# ---------- Landing, plantillas y vlogs (cms-api) ----------
class LandingSectionIn(BaseModel):
    content: dict[str, Any] = Field(default_factory=dict)
    position: int = Field(default=0, ge=0, le=100)
    is_visible: bool = True


class LandingSectionOut(_Out):
    key: str
    content: dict[str, Any]
    position: int
    is_visible: bool
    updated_at: UtcDT


class LandingOut(BaseModel):
    sections: list[LandingSectionOut]


class TemplateIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    html: str = Field(min_length=1, max_length=MAX_TEMPLATE_CHARS)


class TemplateOut(_Out):
    template_id: uuid.UUID
    name: str
    origin: str
    created_at: UtcDT


class VlogIn(BaseModel):
    title: str = Field(min_length=5, max_length=150)
    s3_key: str = Field(min_length=1, max_length=300)
    duration_seconds: int | None = Field(default=None, ge=0)


class VlogOut(_Out):
    vlog_id: uuid.UUID
    title: str
    status: str
    duration_seconds: int | None
    created_at: UtcDT


# ---------- Usuarios, comentarios y publicaciones de usuario (interfaz-api) ----------
class RegisterIn(BaseModel):
    email: str = Field(min_length=5, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(min_length=2, max_length=80)


class LoginIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    scopes: list[str]
    expires_in: int


class MeOut(_Out):
    user_id: uuid.UUID
    email: str
    display_name: str
    role: str


class PublicArticle(_Out):
    article_id: uuid.UUID
    slug: str
    title: str
    summary: str | None
    author_name: str
    published_at: UtcDT


class PublicArticleDetail(PublicArticle):
    body_markdown: str


class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=2000)


class CommentOut(BaseModel):
    comment_id: uuid.UUID
    article_id: uuid.UUID
    article_title: str
    author_name: str
    body: str
    edited: bool
    created_at: UtcDT


class UserArticleIn(BaseModel):
    slug: str = Field(min_length=3, max_length=80, pattern=SLUG_PATTERN)
    title: str = Field(min_length=5, max_length=150)
    summary: str | None = Field(default=None, max_length=300)
    body_markdown: str = Field(min_length=1, max_length=200_000)
    category_id: uuid.UUID


# ---------- Métricas (metricas-api) ----------
class PageviewIn(BaseModel):
    visitor_id: str = Field(min_length=8, max_length=64)
    path: str = Field(min_length=1, max_length=300)
    article_id: uuid.UUID | None = None


class HeartbeatIn(BaseModel):
    view_id: uuid.UUID
    seconds: int = Field(ge=1, le=60)
