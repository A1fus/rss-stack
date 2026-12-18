"""Shared template setup and view queries."""

from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode, urlparse

from fastapi.templating import Jinja2Templates
from sqlalchemy import func
from sqlmodel import Session, col, select

from app.config import settings
from app.models import Item, Source, SourceKind, SourceStatus, utcnow

BASE_DIR = Path(__file__).parent
templates = Jinja2Templates(directory=BASE_DIR / "templates")


def reltime(dt: datetime | None) -> str:
    if not dt:
        return ""
    secs = (utcnow() - dt).total_seconds()
    if secs < 60:
        return "just now"
    if secs < 3600:
        return f"{int(secs // 60)}m"
    if secs < 86400:
        return f"{int(secs // 3600)}h"
    if secs < 7 * 86400:
        return f"{int(secs // 86400)}d"
    return localtime(dt, "%b %-d, %Y")


def localtime(dt: datetime | None, fmt: str = "%a %b %-d, %Y · %H:%M") -> str:
    if not dt:
        return ""
    return dt.astimezone().strftime(fmt)


def host(url: str | None) -> str:
    return urlparse(url or "").netloc.removeprefix("www.")


# The document a newsletter is shown in, inside a sandboxed iframe. Newsletters are designed for a
# white background, so the frame stays light in dark mode.
_EMAIL_DOC = """<!doctype html><html><head><meta charset="utf-8"><base target="_blank">
<style>
html {{ background: #fff; color: #1f1f1d; color-scheme: light; }}
body {{ margin: 0; padding: 16px; font: 16px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif; overflow-wrap: anywhere; }}
img {{ max-width: 100%; height: auto; }}
pre {{ white-space: pre-wrap; }}
</style></head><body>{content}</body></html>"""


def email_doc(content_html: str) -> str:
    """Wrap sanitised newsletter HTML in a full document for an iframe's srcdoc.

    The result is plain text, so autoescaping makes it safe inside the attribute.
    """
    return _EMAIL_DOC.format(content=content_html)


templates.env.filters["reltime"] = reltime
templates.env.filters["email_doc"] = email_doc
templates.env.filters["host"] = host
templates.env.filters["localtime"] = localtime


def view_qs(view: str, source_id: int | None, **extra) -> str:
    params: dict[str, object] = {"view": view}
    if source_id:
        params["source_id"] = source_id
    params.update({k: v for k, v in extra.items() if v is not None})
    return urlencode(params)


templates.env.globals["view_qs"] = view_qs


def sidebar_context(session: Session) -> dict:
    sources = session.exec(
        select(Source).where(Source.status == SourceStatus.active).order_by(func.lower(Source.title))
    ).all()
    pending = session.exec(
        select(func.count()).select_from(Source).where(Source.status == SourceStatus.pending)
    ).one()
    counts = dict(
        session.exec(
            select(Item.source_id, func.count())
            .where(Item.is_read == False)  # noqa: E712
            .group_by(col(Item.source_id))
        ).all()
    )
    return {
        "sources": sources,
        "feeds": [s for s in sources if s.kind == SourceKind.rss],
        "newsletters": [s for s in sources if s.kind == SourceKind.email],
        "pending_count": pending,
        "unread_counts": counts,
    }


def query_items(
    session: Session, view: str, source_id: int | None, offset: int = 0
) -> tuple[list[tuple[Item, Source]], bool]:
    stmt = select(Item, Source).join(Source).where(Source.status == SourceStatus.active)
    if source_id:
        stmt = stmt.where(Item.source_id == source_id)
    if view == "unread":
        stmt = stmt.where(Item.is_read == False)  # noqa: E712
    stmt = (
        stmt.order_by(col(Item.published_at).desc(), col(Item.id).desc())
        .offset(offset)
        .limit(settings.page_size + 1)
    )
    rows = list(session.exec(stmt).all())
    has_more = len(rows) > settings.page_size
    return rows[: settings.page_size], has_more
