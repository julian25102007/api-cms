import uuid

from common import models


def auth(token: str, key: str | None = None) -> dict:
    h = {"Authorization": f"Bearer {token}"}
    if key:
        h["Idempotency-Key"] = key
    return h


def admin_token(env):
    return env["interfaz"].post("/api/v1/auth/login",
                                json={"email": "admin@correo.com", "password": "admin12345"}).json()["access_token"]


def register(env, email="ana@correo.com"):
    r = env["interfaz"].post("/api/v1/auth/register",
                             json={"email": email, "password": "clave-segura-1", "display_name": "Ana Pérez"})
    assert r.status_code == 201
    return r.json()["access_token"]


def new_article(env, token, slug="mi-primer-articulo"):
    body = {"slug": slug, "title": "Mi primer artículo", "body_markdown": "# Hola", **env["refs"]}
    return env["cms"].post("/api/v1/articles", json=body, headers=auth(token, str(uuid.uuid4())))


# ---------- Cuenta ----------
def test_register_login_me(env):
    tok = register(env)
    assert env["interfaz"].post("/api/v1/auth/register", json={"email": "ana@correo.com", "password": "clave-segura-1", "display_name": "Otra"}).status_code == 409
    assert env["interfaz"].post("/api/v1/auth/login", json={"email": "ana@correo.com", "password": "mala-clave-1"}).status_code == 401
    me = env["interfaz"].get("/api/v1/me", headers=auth(tok)).json()
    assert me["role"] == "usuario" and me["display_name"] == "Ana Pérez"


def test_user_token_cannot_use_cms(env):
    tok = register(env)
    r = env["cms"].post("/api/v1/articles", json={}, headers=auth(tok, "k"))
    assert r.status_code == 403


# ---------- CMS (admin) ----------
def test_admin_creates_publishes_and_build_shows_only_published(env):
    tok = admin_token(env)
    aid = new_article(env, tok).json()["article_id"]
    assert env["cms"].get("/api/v1/build/articles", headers=env["generador"]).json()["items"] == []
    r = env["cms"].post(f"/api/v1/articles/{aid}/publish", headers=auth(tok, str(uuid.uuid4())))
    assert r.status_code == 200 and r.json()["status"] == "PUBLISHED"
    items = env["cms"].get("/api/v1/build/articles", headers=env["generador"]).json()["items"]
    assert [i["article_id"] for i in items] == [aid]


def test_slug_conflict_and_idempotency(env):
    tok = admin_token(env)
    first = new_article(env, tok)
    assert first.status_code == 201
    again = env["cms"].post("/api/v1/articles", json={"slug": "mi-primer-articulo", "title": "Mi primer artículo",
                                                      "body_markdown": "x", **env["refs"]},
                            headers=auth(tok, "otra-clave"))
    assert again.status_code == 409 and again.json()["code"] == "slug_conflict"
    key = str(uuid.uuid4())
    body = {"slug": "idem-test", "title": "Clave repetida", "body_markdown": "x", **env["refs"]}
    r1 = env["cms"].post("/api/v1/articles", json=body, headers=auth(tok, key))
    r2 = env["cms"].post("/api/v1/articles", json=body, headers=auth(tok, key))
    assert r2.json() == r1.json() and r2.headers["Idempotent-Replayed"] == "true"


def test_landing_and_vlog_flow(env):
    tok = admin_token(env)
    r = env["cms"].put("/api/v1/landing/sections/hero", json={"content": {"title": "Hola"}, "position": 0},
                       headers=auth(tok))
    assert r.status_code == 200
    hero = env["cms"].get("/api/v1/build/landing", headers=env["generador"]).json()["sections"]
    assert hero[0]["key"] == "hero" and hero[0]["content"]["title"] == "Hola"
    v = env["cms"].post("/api/v1/vlogs", json={"title": "Nuestro proceso", "s3_key": "vlogs/a.mp4"}, headers=auth(tok))
    assert v.status_code == 201 and v.json()["status"] == "Borrador"
    env["cms"].post(f"/api/v1/vlogs/{v.json()['vlog_id']}/publish", headers=auth(tok))
    assert len(env["cms"].get("/api/v1/build/vlogs", headers=env["generador"]).json()["items"]) == 1


# ---------- Usuario: publicar y comentar ----------
def test_user_publishes_own_article(env):
    tok = register(env)
    r = env["interfaz"].post("/api/v1/me/articles", json={"slug": "mi-nota", "title": "Mi nota de usuario",
                                                          "body_markdown": "Texto", "category_id": env["refs"]["category_id"]},
                             headers=auth(tok, str(uuid.uuid4())))
    assert r.status_code == 201
    aid = r.json()["article_id"]
    p = env["interfaz"].post(f"/api/v1/me/articles/{aid}/publish", headers=auth(tok, str(uuid.uuid4())))
    assert p.status_code == 200 and p.json()["status"] == "PUBLISHED"
    assert env["interfaz"].get("/api/v1/articles/mi-nota").json()["title"] == "Mi nota de usuario"


def test_comments_owner_rules(env):
    tok_admin = admin_token(env)
    aid = new_article(env, tok_admin).json()["article_id"]
    env["cms"].post(f"/api/v1/articles/{aid}/publish", headers=auth(tok_admin, str(uuid.uuid4())))
    ana, luis = register(env, "ana@correo.com"), register(env, "luis@correo.com")
    c = env["interfaz"].post(f"/api/v1/articles/{aid}/comments", json={"body": "Excelente"},
                             headers=auth(ana, str(uuid.uuid4())))
    assert c.status_code == 201
    cid = c.json()["comment_id"]
    assert env["interfaz"].get("/api/v1/articles/mi-primer-articulo/comments").json()["items"][0]["body"] == "Excelente"
    assert env["interfaz"].patch(f"/api/v1/comments/{cid}", json={"body": "Editado"}, headers=auth(luis)).status_code == 403
    edited = env["interfaz"].patch(f"/api/v1/comments/{cid}", json={"body": "Editado"}, headers=auth(ana))
    assert edited.status_code == 200 and edited.json()["edited"] is True
    mine = env["interfaz"].get("/api/v1/me/comments?q=edit", headers=auth(ana)).json()["items"]
    assert len(mine) == 1
    assert env["interfaz"].delete(f"/api/v1/comments/{cid}", headers=auth(luis)).status_code == 403
    assert env["interfaz"].delete(f"/api/v1/comments/{cid}", headers=auth(ana)).status_code == 204


def test_comment_on_draft_is_404(env):
    tok_admin = admin_token(env)
    aid = new_article(env, tok_admin).json()["article_id"]
    r = env["interfaz"].post(f"/api/v1/articles/{aid}/comments", json={"body": "hola"},
                             headers=auth(register(env), str(uuid.uuid4())))
    assert r.status_code == 404


# ---------- Métricas ----------
def test_metrics_pageview_heartbeat_and_reports(env):
    v = env["metricas"].post("/api/v1/events/pageview", json={"visitor_id": "visitante-uno-123", "path": "/mi-primer-articulo"})
    assert v.status_code == 201
    view_id = v.json()["view_id"]
    hb = env["metricas"].post("/api/v1/events/heartbeat", json={"view_id": view_id, "seconds": 45})
    assert hb.json()["duration_seconds"] == 45
    env["metricas"].post("/api/v1/events/pageview", json={"visitor_id": "visitante-dos-456", "path": "/"})
    tok = admin_token(env)
    s = env["metricas"].get("/api/v1/reports/summary", headers=auth(tok)).json()
    assert s["views"] == 2 and s["unique_visitors"] == 2 and s["avg_seconds"] == 45
    assert s["registered_users"] == 0
    assert len(env["metricas"].get("/api/v1/reports/views-by-day?days=7", headers=auth(tok)).json()["items"]) == 7


def test_metrics_reports_need_admin(env):
    tok = register(env)
    assert env["metricas"].get("/api/v1/reports/summary", headers=auth(tok)).status_code == 403


def test_visitor_is_hashed_not_stored_raw(env):
    from sqlalchemy import select
    from common.db import SessionLocal
    env["metricas"].post("/api/v1/events/pageview", json={"visitor_id": "visitante-secreto-789", "path": "/"})
    with SessionLocal() as db:
        view = db.scalars(select(models.PageView)).first()
        assert "visitante-secreto-789" not in view.visitor_hash and len(view.visitor_hash) == 64



# ---------- Roles de login, categorías y autores (para el panel) ----------
def test_login_admin_and_user_roles(env):
    admin = env["interfaz"].post("/api/v1/auth/login", json={"email": "admin@correo.com", "password": "admin12345"}).json()
    assert admin["role"] == "admin" and "articles:write" in admin["scopes"]
    register(env)
    user = env["interfaz"].post("/api/v1/auth/login", json={"email": "ana@correo.com", "password": "clave-segura-1"}).json()
    assert user["role"] == "usuario" and "articles:write" not in user["scopes"]


def test_categories_and_authors_lists(env):
    cats = env["interfaz"].get("/api/v1/categories").json()["items"]
    assert [c["slug"] for c in cats] == ["general"]
    tok = admin_token(env)
    authors = env["cms"].get("/api/v1/authors", headers=auth(tok)).json()["items"]
    assert len(authors) == 1
    assert env["cms"].get("/api/v1/authors", headers=env["generador"]).status_code == 403


def test_public_landing_hero(env):
    tok = admin_token(env)
    env["cms"].put("/api/v1/landing/sections/hero",
                   json={"content": {"title": "Hola", "subtitle": "Sub", "cta": "Ir"}, "position": 0},
                   headers=auth(tok))
    r = env["cms"].get("/api/v1/public/landing")
    assert r.status_code == 200
    assert r.json() == {"title": "Hola", "subtitle": "Sub", "cta": "Ir"}


def test_dashboard_summary(env):
    tok = admin_token(env)
    new_article(env, tok)
    r = env["cms"].get("/api/v1/dashboard/summary", headers=auth(tok))
    assert r.status_code == 200
    body = r.json()
    assert body["drafts"] == 1 and body["published"] == 0
    assert len(body["recent_drafts"]) == 1
    assert {"vlogs", "vlogs_published", "users", "templates"} <= body.keys()


def test_template_update_and_public_list(env):
    tok = admin_token(env)
    created = env["cms"].post("/api/v1/templates", json={"name": "Portafolio", "html": "<h1>Hola</h1>"},
                              headers=auth(tok, str(uuid.uuid4()))).json()
    tid = created["template_id"]
    r = env["cms"].put(f"/api/v1/templates/{tid}", json={"name": "Portafolio 2", "html": "<h1>Nuevo</h1>"},
                       headers=auth(tok))
    assert r.status_code == 200 and r.json()["name"] == "Portafolio 2"
    pub = env["cms"].get("/api/v1/public/templates")
    assert pub.status_code == 200
    items = pub.json()["items"]
    assert items[0]["name"] == "Portafolio 2" and items[0]["html"] == "<h1>Nuevo</h1>"
    assert env["cms"].put(f"/api/v1/templates/{uuid.uuid4()}", json={"name": "x", "html": "x"},
                          headers=auth(tok)).status_code == 404
