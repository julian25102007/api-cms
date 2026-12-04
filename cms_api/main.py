"""cms-api: artículos, landing, plantillas y vlogs. Lo usa el Panel (admin) y el Generador (build)."""
import hashlib
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import Depends, FastAPI, Header, Path, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from common.db import get_db
from common.errors import ApiError
from common.web import configure_app
from common.hooks import notify_deploy
from common.idempotency import run_idempotent
from common.models import Article, Author, Category, LandingSection, Template, User, Vlog, utcnow
from common.pagination import decode_cursor, encode_cursor, parse_iso8601, parse_limit
from common.rate_limit import guard
from common.schemas import (ArticleCreate, ArticleCreated, ArticlePublished, ArticleSummary, BuildItem,
                            BuildPage, LandingOut, LandingSectionIn, LandingSectionOut, TemplateIn,
                            TemplateOut, VlogIn, VlogOut)
from common.security import Principal

KEY_RE = r"^[a-z][a-z0-9-]{1,39}$"

app = FastAPI(
    title="cms-api",
    version="0.2.0",
    description="CMS: artículos, landing, plantillas y vlogs. Scopes en common/scopes.py.",
)
configure_app(app)


def _idem(raw: str | None) -> str | None:
    return raw


# ---------- Artículos (Panel: crear, publicar, listar) ----------
@app.post("/api/v1/articles", status_code=201, response_model=ArticleCreated, tags=["Artículos"])
def create_article(
    payload: ArticleCreate,
    principal: Principal = Depends(guard("articles:write", "create_article", 30)),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
):
    def op():
        author = db.get(Author, payload.author_id)
        if author is None or not author.is_active:
            raise ApiError(422, "invalid_author", "author_id no existe o está inactivo")
        category = db.get(Category, payload.category_id)
        if category is None or not category.is_active:
            raise ApiError(422, "invalid_category", "category_id no existe o está inactiva")
        if db.scalar(select(Article.article_id).where(Article.slug == payload.slug)):
            raise ApiError(409, "slug_conflict", "El slug ya existe")
        article = Article(**payload.model_dump(), status="DRAFT")
        db.add(article)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            raise ApiError(409, "slug_conflict", "El slug ya existe")
        return ArticleCreated.model_validate(article)

    return run_idempotent(db, principal.user_id, "POST /articles", idempotency_key, 201, op)


@app.post("/api/v1/articles/{article_id}/publish", response_model=ArticlePublished, tags=["Artículos"])
def publish_article(
    article_id: uuid.UUID,
    principal: Principal = Depends(guard("articles:publish", "publish_article", 20)),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
):
    def op():
        article = db.get(Article, article_id)
        if article is None:
            raise ApiError(404, "not_found", "El artículo no existe")
        if article.status == "ARCHIVED":
            raise ApiError(409, "invalid_transition", "Un artículo ARCHIVED no puede publicarse")
        if article.status == "PUBLISHED":
            return ArticlePublished.model_validate(article)
        if not article.title.strip() or not article.body_markdown.strip():
            raise ApiError(422, "not_publishable", "title y body_markdown no pueden estar vacíos")
        now = utcnow()
        article.status, article.published_at, article.updated_at = "PUBLISHED", now, now
        db.flush()
        return ArticlePublished.model_validate(article)

    result = run_idempotent(db, principal.user_id, f"POST /articles/{article_id}/publish", idempotency_key, 200, op)
    notify_deploy("article.published")
    return result


@app.get("/api/v1/articles", response_model=list[ArticleSummary], tags=["Artículos"])
def list_articles(
    status: str | None = Query(default=None, pattern="^(DRAFT|PUBLISHED|ARCHIVED)$"),
    limit: int = Query(default=50, ge=1, le=100),
    principal: Principal = Depends(guard("articles:write", "list_articles", 60)),
    db: Session = Depends(get_db),
):
    stmt = select(Article).order_by(Article.updated_at.desc()).limit(limit)
    if status:
        stmt = stmt.where(Article.status == status)
    return [ArticleSummary.model_validate(a) for a in db.scalars(stmt)]


# ---------- Generador: build ----------
@app.get("/api/v1/build/articles", response_model=BuildPage, tags=["Build"])
def build_articles(
    request: Request,
    limit: str | None = Query(default=None, description="1 a 100 (por defecto 50)"),
    cursor: str | None = Query(default=None),
    updated_since: str | None = Query(default=None, description="ISO 8601"),
    _: Principal = Depends(guard("content:read", "build_articles", 20)),
    db: Session = Depends(get_db),
):
    n = parse_limit(limit)
    after = decode_cursor(cursor) if cursor else None
    since = parse_iso8601(updated_since) if updated_since else None
    stmt = select(Article).where(Article.status == "PUBLISHED")
    if after is not None:
        stmt = stmt.where(Article.article_id > after)
    if since is not None:
        stmt = stmt.where(Article.updated_at >= since)
    rows = list(db.scalars(stmt.order_by(Article.article_id).limit(n + 1)))
    items = rows[:n]
    page = BuildPage(items=[BuildItem.model_validate(a) for a in items],
                     next_cursor=encode_cursor(items[-1].article_id) if len(rows) > n else None)
    return _etag_response(request, page)


@app.get("/api/v1/build/landing", response_model=LandingOut, tags=["Build"])
def build_landing(
    request: Request,
    _: Principal = Depends(guard("content:read", "build_landing", 20)),
    db: Session = Depends(get_db),
):
    sections = db.scalars(select(LandingSection).where(LandingSection.is_visible.is_(True))
                          .order_by(LandingSection.position)).all()
    page = LandingOut(sections=[LandingSectionOut.model_validate(s) for s in sections])
    return _etag_response(request, page)


@app.get("/api/v1/build/vlogs", tags=["Build"])
def build_vlogs(
    request: Request,
    _: Principal = Depends(guard("content:read", "build_vlogs", 20)),
    db: Session = Depends(get_db),
):
    rows = db.scalars(select(Vlog).where(Vlog.status == "Publicado").order_by(Vlog.created_at.desc())).all()
    page = {"items": [VlogOut.model_validate(v).model_dump(mode="json") for v in rows]}
    return _etag_response(request, page)


def _etag_response(request: Request, model: BaseModel | dict):
    import json
    body = model.model_dump(mode="json") if isinstance(model, BaseModel) else model
    text = json.dumps(body, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    etag = '"' + hashlib.sha256(text.encode()).hexdigest()[:32] + '"'
    headers = {"ETag": etag, "Cache-Control": "private, max-age=0, must-revalidate"}
    sent = [t.strip().removeprefix("W/") for t in request.headers.get("if-none-match", "").split(",")]
    if etag in sent:
        return Response(status_code=304, headers=headers)
    return Response(content=text, media_type="application/json", headers=headers)


# ---------- Landing (Admin) ----------
@app.put("/api/v1/landing/sections/{key}", response_model=LandingSectionOut, tags=["Landing"])
def put_landing_section(
    payload: LandingSectionIn,
    key: str = Path(pattern=KEY_RE),
    _: Principal = Depends(guard("landing:write", "put_landing", 30)),
    db: Session = Depends(get_db),
):
    section = db.scalar(select(LandingSection).where(LandingSection.key == key))
    if section is None:
        section = LandingSection(key=key)
        db.add(section)
    section.content, section.position, section.is_visible = payload.content, payload.position, payload.is_visible
    section.updated_at = utcnow()
    db.commit()
    notify_deploy("landing.updated")
    return LandingSectionOut.model_validate(section)


# ---------- Plantillas (Admin) ----------
@app.get("/api/v1/templates", response_model=list[TemplateOut], tags=["Plantillas"])
def list_templates(
    _: Principal = Depends(guard("templates:write", "list_templates", 60)),
    db: Session = Depends(get_db),
):
    return [TemplateOut.model_validate(t) for t in db.scalars(select(Template).order_by(Template.created_at.desc()))]


@app.post("/api/v1/templates", status_code=201, response_model=TemplateOut, tags=["Plantillas"])
def create_template(
    payload: TemplateIn,
    principal: Principal = Depends(guard("templates:write", "create_template", 30)),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
):
    def op():
        t = Template(name=payload.name, html=payload.html, origin="Subida")
        db.add(t)
        db.flush()
        return TemplateOut.model_validate(t)

    return run_idempotent(db, principal.user_id, "POST /templates", idempotency_key, 201, op)


# ---------- Vlogs (Admin) ----------
@app.get("/api/v1/vlogs", response_model=list[VlogOut], tags=["Vlogs"])
def list_vlogs(
    _: Principal = Depends(guard("vlogs:write", "list_vlogs", 60)),
    db: Session = Depends(get_db),
):
    return [VlogOut.model_validate(v) for v in db.scalars(select(Vlog).order_by(Vlog.created_at.desc()))]


@app.post("/api/v1/vlogs", status_code=201, response_model=VlogOut, tags=["Vlogs"])
def create_vlog(
    payload: VlogIn,
    _: Principal = Depends(guard("vlogs:write", "create_vlog", 30)),
    db: Session = Depends(get_db),
):
    """El video se sube directo a S3 (presigned URL); aquí solo se registra s3_key."""
    if db.scalar(select(Vlog.vlog_id).where(Vlog.s3_key == payload.s3_key)):
        raise ApiError(409, "vlog_conflict", "Ese archivo ya está registrado")
    vlog = Vlog(**payload.model_dump(), status="Borrador")
    db.add(vlog)
    db.commit()
    return VlogOut.model_validate(vlog)


@app.post("/api/v1/vlogs/{vlog_id}/publish", response_model=VlogOut, tags=["Vlogs"])
def publish_vlog(
    vlog_id: uuid.UUID,
    _: Principal = Depends(guard("vlogs:write", "publish_vlog", 30)),
    db: Session = Depends(get_db),
):
    vlog = db.get(Vlog, vlog_id)
    if vlog is None:
        raise ApiError(404, "not_found", "El vlog no existe")
    vlog.status = "Publicado"
    db.commit()
    notify_deploy("vlog.published")
    return VlogOut.model_validate(vlog)


# ---------- Autores (Admin: elegir autor al crear artículos) ----------
@app.get("/api/v1/authors", tags=["Artículos"])
def list_authors(
    _: Principal = Depends(guard("articles:write", "list_authors", 60)),
    db: Session = Depends(get_db),
):
    rows = db.scalars(select(Author).where(Author.is_active.is_(True)).order_by(Author.display_name)).all()
    return {"items": [{"author_id": str(a.author_id), "display_name": a.display_name} for a in rows]}


# ---------- Landing pública (sin token): solo el hero ----------
@app.get("/api/v1/public/landing", tags=["Público"])
def public_landing(db: Session = Depends(get_db)):
    hero = db.scalar(select(LandingSection).where(
        LandingSection.key == "hero", LandingSection.is_visible.is_(True)))
    content = (hero.content or {}) if hero else {}
    return {
        "title": content.get("title", ""),
        "subtitle": content.get("subtitle", ""),
        "cta": content.get("cta", ""),
    }


# ---------- Inicio del panel (Admin) ----------
@app.get("/api/v1/dashboard/summary", tags=["Panel"])
def dashboard_summary(
    _: Principal = Depends(guard("articles:write", "dashboard_summary", 60)),
    db: Session = Depends(get_db),
):
    counts = dict(db.execute(select(Article.status, func.count()).group_by(Article.status)).all())
    drafts = db.scalars(select(Article).where(Article.status == "DRAFT")
                        .order_by(Article.updated_at.desc()).limit(5)).all()
    return {
        "templates": db.scalar(select(func.count()).select_from(Template)) or 0,
        "drafts": counts.get("DRAFT", 0),
        "published": counts.get("PUBLISHED", 0),
        "archived": counts.get("ARCHIVED", 0),
        "vlogs": db.scalar(select(func.count()).select_from(Vlog)) or 0,
        "vlogs_published": db.scalar(select(func.count()).select_from(Vlog).where(Vlog.status == "Publicado")) or 0,
        "users": db.scalar(select(func.count()).select_from(User).where(User.role == "usuario")) or 0,
        "recent_drafts": [{"article_id": str(a.article_id), "title": a.title,
                           "updated_at": a.updated_at.isoformat()} for a in drafts],
    }


@app.put("/api/v1/templates/{template_id}", response_model=TemplateOut, tags=["Plantillas"])
def update_template(
    template_id: uuid.UUID,
    payload: TemplateIn,
    _: Principal = Depends(guard("templates:write", "update_template", 30)),
    db: Session = Depends(get_db),
):
    t = db.get(Template, template_id)
    if t is None:
        raise ApiError(404, "not_found", "La plantilla no existe")
    t.name, t.html = payload.name, payload.html
    db.commit()
    return TemplateOut.model_validate(t)


# ---------- Plantillas para usuarios (sin token: son contenido público) ----------
@app.get("/api/v1/public/templates", tags=["Público"])
def public_templates(db: Session = Depends(get_db)):
    rows = db.scalars(select(Template).order_by(Template.created_at.desc())).all()
    return {"items": [{"template_id": str(t.template_id), "name": t.name, "origin": t.origin,
                       "html": t.html, "created_at": t.created_at.isoformat()} for t in rows]}
