"""interfaz-api: registro, login, perfil, publicaciones y comentarios del usuario normal (y del admin)."""
import uuid
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, Header, Query, Response
from fastapi.responses import JSONResponse
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from common.config import settings
from common.db import get_db
from common.errors import ApiError
from common.web import configure_app
from common.idempotency import run_idempotent
from common.models import Article, Author, Category, Comment, User, utcnow
from common.pagination import decode_cursor, encode_cursor, parse_limit
from common.rate_limit import guard
from common.schemas import (CommentIn, CommentOut, LoginIn, MeOut, PublicArticle, PublicArticleDetail,
                            RegisterIn, TokenOut, UserArticleIn, ArticleCreated, ArticlePublished)
from common.scopes import ADMIN_SCOPES, USER_SCOPES
from common.security import Principal, create_token, get_principal, hash_password, verify_password

app = FastAPI(title="interfaz-api", version="0.1.0",
              description="Usuarios, comentarios y publicaciones de usuario. Lectura pública de artículos publicados.")
configure_app(app)

INVALID = "Correo o contraseña incorrectos"


def _token_for(user: User) -> TokenOut:
    scopes = ADMIN_SCOPES if user.role == "admin" else USER_SCOPES
    token = create_token(str(user.user_id), scopes, user.role)
    return TokenOut(access_token=token, role=user.role, scopes=scopes, expires_in=12 * 3600)


def _author_for(db: Session, user: User) -> Author:
    author = db.scalar(select(Author).where(Author.user_id == user.user_id))
    if author is None:
        author = Author(user_id=user.user_id, display_name=user.display_name)
        db.add(author)
        db.flush()
    return author


def _current_user(db: Session, principal: Principal) -> User:
    user = db.get(User, uuid.UUID(principal.user_id))
    if user is None or not user.is_active:
        raise ApiError(401, "unauthorized", "Usuario inactivo o inexistente")
    return user


# ---------- Cuenta ----------
@app.post("/api/v1/auth/register", status_code=201, response_model=TokenOut, tags=["Cuenta"])
def register(payload: RegisterIn, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    if db.scalar(select(User.user_id).where(User.email == email)):
        raise ApiError(409, "email_taken", "Ese correo ya está registrado")
    user = User(email=email, password_hash=hash_password(payload.password),
                display_name=payload.display_name.strip(), role="usuario")
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ApiError(409, "email_taken", "Ese correo ya está registrado")
    return _token_for(user)


@app.post("/api/v1/auth/login", response_model=TokenOut, tags=["Cuenta"])
def login(payload: LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == payload.email.strip().lower()))
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise ApiError(401, "invalid_credentials", INVALID)  # mismo mensaje: no revela si existe el correo
    return _token_for(user)


@app.get("/api/v1/me", response_model=MeOut, tags=["Cuenta"])
def me(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    user = _current_user(db, principal)
    return MeOut.model_validate(user)


# ---------- Lectura pública ----------
@app.get("/api/v1/articles", tags=["Públicas"])
def public_articles(
    q: str | None = Query(default=None, max_length=100),
    limit: str | None = Query(default=None),
    cursor: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    n = parse_limit(limit, default=20)
    stmt = (select(Article, Author.display_name).join(Author, Author.author_id == Article.author_id)
            .where(Article.status == "PUBLISHED"))
    if q:
        stmt = stmt.where(or_(Article.title.ilike(f"%{q}%"), Article.summary.ilike(f"%{q}%")))
    if cursor:
        stmt = stmt.where(Article.article_id > decode_cursor(cursor))
    rows = db.execute(stmt.order_by(Article.article_id).limit(n + 1)).all()
    items = rows[:n]
    return {
        "items": [PublicArticle(article_id=a.article_id, slug=a.slug, title=a.title, summary=a.summary,
                                author_name=name, published_at=a.published_at).model_dump(mode="json")
                  for a, name in items],
        "next_cursor": encode_cursor(items[-1][0].article_id) if len(rows) > n else None,
    }


def _published_by_slug(db: Session, slug: str) -> tuple[Article, str]:
    row = db.execute(select(Article, Author.display_name).join(Author, Author.author_id == Article.author_id)
                     .where(Article.slug == slug, Article.status == "PUBLISHED")).first()
    if row is None:
        raise ApiError(404, "not_found", "La publicación no existe")
    return row[0], row[1]


@app.get("/api/v1/articles/{slug}", response_model=PublicArticleDetail, tags=["Públicas"])
def public_article(slug: str, db: Session = Depends(get_db)):
    a, name = _published_by_slug(db, slug)
    return PublicArticleDetail(article_id=a.article_id, slug=a.slug, title=a.title, summary=a.summary,
                               author_name=name, published_at=a.published_at, body_markdown=a.body_markdown)


@app.get("/api/v1/articles/{slug}/comments", tags=["Comentarios"])
def article_comments(slug: str, db: Session = Depends(get_db)):
    article, _ = _published_by_slug(db, slug)
    rows = db.execute(select(Comment, User.display_name, Article.title)
                      .join(User, User.user_id == Comment.user_id)
                      .join(Article, Article.article_id == Comment.article_id)
                      .where(Comment.article_id == article.article_id)
                      .order_by(Comment.created_at).limit(100)).all()
    return {"items": [CommentOut(comment_id=c.comment_id, article_id=c.article_id, article_title=t,
                                 author_name=n, body=c.body, edited=c.edited,
                                 created_at=c.created_at).model_dump(mode="json") for c, n, t in rows]}


# ---------- Comentarios (usuario autenticado) ----------
@app.post("/api/v1/articles/{article_id}/comments", status_code=201, response_model=CommentOut, tags=["Comentarios"])
def create_comment(
    article_id: uuid.UUID,
    payload: CommentIn,
    principal: Principal = Depends(guard("comments:write", "create_comment", 30)),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
):
    def op():
        article = db.scalar(select(Article).where(Article.article_id == article_id, Article.status == "PUBLISHED"))
        if article is None:
            raise ApiError(404, "not_found", "La publicación no existe o no está publicada")
        user = _current_user(db, principal)
        c = Comment(article_id=article.article_id, user_id=user.user_id, body=payload.body.strip())
        db.add(c)
        db.flush()
        return CommentOut(comment_id=c.comment_id, article_id=c.article_id, article_title=article.title,
                          author_name=user.display_name, body=c.body, edited=False, created_at=c.created_at)

    return run_idempotent(db, principal.user_id, f"POST /articles/{article_id}/comments", idempotency_key, 201, op)


@app.get("/api/v1/me/comments", tags=["Comentarios"])
def my_comments(
    q: str | None = Query(default=None, max_length=100),
    principal: Principal = Depends(guard("comments:read", "my_comments", 60)),
    db: Session = Depends(get_db),
):
    stmt = (select(Comment, Article.title, User.display_name)
            .join(Article, Article.article_id == Comment.article_id)
            .join(User, User.user_id == Comment.user_id)
            .where(Comment.user_id == uuid.UUID(principal.user_id)))
    if q:
        stmt = stmt.where(or_(Comment.body.ilike(f"%{q}%"), Article.title.ilike(f"%{q}%")))
    rows = db.execute(stmt.order_by(Comment.created_at.desc()).limit(100)).all()
    return {"items": [CommentOut(comment_id=c.comment_id, article_id=c.article_id, article_title=t,
                                 author_name=n, body=c.body, edited=c.edited,
                                 created_at=c.created_at).model_dump(mode="json") for c, t, n in rows]}


def _own_comment(db: Session, comment_id: uuid.UUID, principal: Principal, allow_admin: bool) -> Comment:
    c = db.get(Comment, comment_id)
    if c is None:
        raise ApiError(404, "not_found", "El comentario no existe")
    if str(c.user_id) != principal.user_id and not (allow_admin and principal.role == "admin"):
        raise ApiError(403, "not_owner", "Solo puedes modificar tus propios comentarios")
    return c


@app.patch("/api/v1/comments/{comment_id}", response_model=CommentOut, tags=["Comentarios"])
def edit_comment(
    comment_id: uuid.UUID,
    payload: CommentIn,
    principal: Principal = Depends(guard("comments:write", "edit_comment", 60)),
    db: Session = Depends(get_db),
):
    c = _own_comment(db, comment_id, principal, allow_admin=False)
    c.body, c.edited = payload.body.strip(), True
    db.commit()
    article = db.get(Article, c.article_id)
    user = db.get(User, c.user_id)
    return CommentOut(comment_id=c.comment_id, article_id=c.article_id, article_title=article.title,
                      author_name=user.display_name, body=c.body, edited=True, created_at=c.created_at)


@app.delete("/api/v1/comments/{comment_id}", status_code=204, tags=["Comentarios"])
def delete_comment(
    comment_id: uuid.UUID,
    principal: Principal = Depends(guard("comments:write", "delete_comment", 60)),
    db: Session = Depends(get_db),
):
    c = _own_comment(db, comment_id, principal, allow_admin=True)  # el admin puede moderar
    db.delete(c)
    db.commit()
    return Response(status_code=204)


# ---------- Publicaciones del usuario ----------
@app.post("/api/v1/me/articles", status_code=201, response_model=ArticleCreated, tags=["Mis publicaciones"])
def create_my_article(
    payload: UserArticleIn,
    principal: Principal = Depends(guard("me:articles:write", "create_my_article", 20)),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
):
    def op():
        user = _current_user(db, principal)
        if db.get(Category, payload.category_id) is None:
            raise ApiError(422, "invalid_category", "category_id no existe")
        if db.scalar(select(Article.article_id).where(Article.slug == payload.slug)):
            raise ApiError(409, "slug_conflict", "El slug ya existe")
        author = _author_for(db, user)
        a = Article(slug=payload.slug, title=payload.title, summary=payload.summary,
                    body_markdown=payload.body_markdown, author_id=author.author_id,
                    category_id=payload.category_id, status="DRAFT")
        db.add(a)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            raise ApiError(409, "slug_conflict", "El slug ya existe")
        return ArticleCreated.model_validate(a)

    return run_idempotent(db, principal.user_id, "POST /me/articles", idempotency_key, 201, op)


@app.get("/api/v1/me/articles", tags=["Mis publicaciones"])
def my_articles(principal: Principal = Depends(guard("me:articles:write", "my_articles", 60)),
                db: Session = Depends(get_db)):
    rows = db.execute(select(Article).join(Author, Author.author_id == Article.author_id)
                      .where(Author.user_id == uuid.UUID(principal.user_id))
                      .order_by(Article.updated_at.desc()).limit(100)).scalars().all()
    return {"items": [{"article_id": str(a.article_id), "slug": a.slug, "title": a.title, "status": a.status}
                      for a in rows]}


@app.post("/api/v1/me/articles/{article_id}/publish", response_model=ArticlePublished, tags=["Mis publicaciones"])
def publish_my_article(
    article_id: uuid.UUID,
    principal: Principal = Depends(guard("me:articles:publish", "publish_my_article", 20)),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
):
    def op():
        a = db.get(Article, article_id)
        if a is None:
            raise ApiError(404, "not_found", "La publicación no existe")
        author = db.get(Author, a.author_id)
        if author.user_id is None or str(author.user_id) != principal.user_id:
            raise ApiError(403, "not_owner", "Solo puedes publicar tus propias publicaciones")
        if a.status == "PUBLISHED":
            return ArticlePublished.model_validate(a)
        if not a.title.strip() or not a.body_markdown.strip():
            raise ApiError(422, "not_publishable", "title y body_markdown no pueden estar vacíos")
        now = utcnow()
        a.status, a.published_at, a.updated_at = "PUBLISHED", now, now
        db.flush()
        return ArticlePublished.model_validate(a)

    return run_idempotent(db, principal.user_id, f"POST /me/articles/{article_id}/publish", idempotency_key, 200, op)


# ---------- Categorías (formulario de publicaciones) ----------
@app.get("/api/v1/categories", tags=["Públicas"])
def categories(db: Session = Depends(get_db)):
    rows = db.scalars(select(Category).where(Category.is_active.is_(True)).order_by(Category.name)).all()
    return {"items": [{"category_id": str(c.category_id), "name": c.name, "slug": c.slug} for c in rows]}
