"""metricas-api: vistas, tiempo y reportes. Anónimo por diseño: solo un hash del visitor_id."""
import hashlib
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone

from fastapi import Depends, FastAPI, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from common.config import settings
from common.db import get_db
from common.errors import ApiError
from common.web import configure_app
from common.models import Article, PageView, User, utcnow
from common.rate_limit import guard
from common.schemas import HeartbeatIn, PageviewIn
from common.security import Principal

MAX_SECONDS_PER_VIEW = 3600

app = FastAPI(title="metricas-api", version="0.1.0",
              description="Eventos anónimos de vistas y tiempo, y reportes para el Admin (scope metrics:read).")
configure_app(app)


def _visitor_hash(visitor_id: str) -> str:
    return hashlib.sha256((settings.visitor_salt + visitor_id).encode()).hexdigest()


def _since(days: int) -> datetime:
    return utcnow() - timedelta(days=days)


# ---------- Eventos públicos (los llama el Blog desde el navegador) ----------
@app.post("/api/v1/events/pageview", status_code=201, tags=["Eventos"])
def pageview(payload: PageviewIn, db: Session = Depends(get_db)):
    view = PageView(visitor_hash=_visitor_hash(payload.visitor_id), article_id=payload.article_id,
                    path=payload.path)
    db.add(view)
    db.commit()
    return {"view_id": str(view.view_id)}


@app.post("/api/v1/events/heartbeat", tags=["Eventos"])
def heartbeat(payload: HeartbeatIn, db: Session = Depends(get_db)):
    view = db.get(PageView, payload.view_id)
    if view is None:
        raise ApiError(404, "not_found", "Vista no encontrada")
    view.duration_seconds = min(view.duration_seconds + payload.seconds, MAX_SECONDS_PER_VIEW)
    db.commit()
    return {"duration_seconds": view.duration_seconds}


# ---------- Reportes (Admin) ----------
@app.get("/api/v1/reports/summary", tags=["Reportes"])
def summary(
    days: int = Query(default=30, ge=1, le=365),
    _: Principal = Depends(guard("metrics:read", "summary", 60)),
    db: Session = Depends(get_db),
):
    since = _since(days)
    views = db.scalar(select(func.count()).select_from(PageView).where(PageView.created_at >= since)) or 0
    uniques = db.scalar(select(func.count(func.distinct(PageView.visitor_hash)))
                        .where(PageView.created_at >= since)) or 0
    avg = db.scalar(select(func.avg(PageView.duration_seconds))
                    .where(PageView.created_at >= since, PageView.duration_seconds > 0)) or 0
    registered = db.scalar(select(func.count()).select_from(User).where(User.role == "usuario")) or 0
    return {"days": days, "views": views, "unique_visitors": uniques,
            "avg_seconds": round(float(avg)), "registered_users": registered}


@app.get("/api/v1/reports/top-articles", tags=["Reportes"])
def top_articles(
    days: int = Query(default=30, ge=1, le=365),
    limit: int = Query(default=5, ge=1, le=50),
    _: Principal = Depends(guard("metrics:read", "top_articles", 60)),
    db: Session = Depends(get_db),
):
    since = _since(days)
    rows = db.execute(
        select(PageView.article_id, func.count().label("views"),
               func.count(func.distinct(PageView.visitor_hash)).label("visitors"),
               func.avg(PageView.duration_seconds).label("avg_seconds"))
        .where(PageView.created_at >= since, PageView.article_id.is_not(None))
        .group_by(PageView.article_id).order_by(func.count().desc()).limit(limit)).all()
    titles = dict(db.execute(select(Article.article_id, Article.title)
                             .where(Article.article_id.in_([r.article_id for r in rows]))).all()) if rows else {}
    return {"items": [{"article_id": str(r.article_id), "title": titles.get(r.article_id, "—"),
                       "views": r.views, "visitors": r.visitors, "avg_seconds": round(float(r.avg_seconds or 0))}
                      for r in rows]}


@app.get("/api/v1/reports/views-by-day", tags=["Reportes"])
def views_by_day(
    days: int = Query(default=30, ge=1, le=365),
    _: Principal = Depends(guard("metrics:read", "views_by_day", 60)),
    db: Session = Depends(get_db),
):
    since = _since(days)
    stamps = db.scalars(select(PageView.created_at).where(PageView.created_at >= since)).all()
    counts = Counter(s.astimezone(timezone.utc).date().isoformat() for s in stamps)
    today = utcnow().date()
    series = [{"date": (today - timedelta(days=i)).isoformat(),
               "views": counts.get((today - timedelta(days=i)).isoformat(), 0)}
              for i in range(days - 1, -1, -1)]
    return {"items": series}
