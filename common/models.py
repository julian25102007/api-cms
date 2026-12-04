"""Esquema único de MySQL 8. Lo comparten las tres APIs. Ver docs/schema.sql."""
import uuid
from datetime import datetime, timezone

from sqlalchemy.dialects.mysql import MEDIUMTEXT
from sqlalchemy import (JSON, Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer,
                        String, Text, UniqueConstraint, Uuid)
from sqlalchemy.orm import Mapped, mapped_column

from common.db import Base
from common.ids import uuid7

# TEXT de MySQL solo admite ~64 KB; artículos y plantillas pueden ser más grandes.
LongText = Text().with_variant(MEDIUMTEXT(), "mysql")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ts() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class User(Base):
    __tablename__ = "users"
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    email: Mapped[str] = mapped_column(String(254), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    role: Mapped[str] = mapped_column(String(10), nullable=False, default="usuario")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = ts()
    __table_args__ = (CheckConstraint("role IN ('admin','usuario')", name="ck_user_role"),)


class Author(Base):
    __tablename__ = "authors"
    author_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.user_id", ondelete="SET NULL"), unique=True)
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    bio: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Category(Base):
    __tablename__ = "categories"
    category_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    slug: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Article(Base):
    __tablename__ = "articles"
    article_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    slug: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    summary: Mapped[str | None] = mapped_column(String(300))
    body_markdown: Mapped[str] = mapped_column(LongText, nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="DRAFT")
    author_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("authors.author_id", ondelete="RESTRICT"), nullable=False)
    category_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("categories.category_id", ondelete="RESTRICT"), nullable=False)
    cover_image_url: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = ts()
    updated_at: Mapped[datetime] = ts()
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        CheckConstraint("status IN ('DRAFT','PUBLISHED','ARCHIVED')", name="ck_article_status"),
        CheckConstraint("status = 'DRAFT' OR (length(trim(title)) > 0 AND length(trim(body_markdown)) > 0)",
                        name="ck_published_has_content"),
        CheckConstraint("(status = 'DRAFT' AND published_at IS NULL) OR (status <> 'DRAFT' AND published_at IS NOT NULL)",
                        name="ck_published_at_consistency"),
        Index("ix_articles_status_updated", "status", "updated_at"),
    )


class Comment(Base):
    __tablename__ = "comments"
    comment_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    article_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("articles.article_id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False)
    body: Mapped[str] = mapped_column(String(2000), nullable=False)
    edited: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = ts()
    __table_args__ = (Index("ix_comments_article_created", "article_id", "created_at"),
                      Index("ix_comments_user", "user_id"),)


class Template(Base):
    __tablename__ = "templates"
    template_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    origin: Mapped[str] = mapped_column(String(10), nullable=False, default="Subida")
    html: Mapped[str] = mapped_column(LongText, nullable=False)
    created_at: Mapped[datetime] = ts()
    __table_args__ = (CheckConstraint("origin IN ('Incluida','Subida')", name="ck_template_origin"),)


class LandingSection(Base):
    __tablename__ = "landing_sections"
    section_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    key: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    content: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_visible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_at: Mapped[datetime] = ts()


class Vlog(Base):
    __tablename__ = "vlogs"
    vlog_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    s3_key: Mapped[str] = mapped_column(String(300), unique=True, nullable=False)
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="Borrador")
    created_at: Mapped[datetime] = ts()
    __table_args__ = (CheckConstraint("status IN ('Borrador','Publicado')", name="ck_vlog_status"),)


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    consumer: Mapped[str] = mapped_column(String(64), nullable=False)
    endpoint: Mapped[str] = mapped_column(String(120), nullable=False)
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    status_code: Mapped[int] = mapped_column(Integer, nullable=False)
    response_body: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = ts()
    __table_args__ = (UniqueConstraint("consumer", "endpoint", "key", name="uq_idempotency"),)


class PageView(Base):
    """Métricas anónimas. visitor_hash = SHA-256(sal + visitor_id); nunca se guarda IP."""
    __tablename__ = "page_views"
    view_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    visitor_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    article_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("articles.article_id", ondelete="SET NULL"))
    path: Mapped[str] = mapped_column(String(300), nullable=False)
    duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = ts()
    __table_args__ = (Index("ix_page_views_created", "created_at"), Index("ix_page_views_article", "article_id"),)
