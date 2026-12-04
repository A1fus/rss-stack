from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlmodel import Session, col, func, select

from app.db import get_session
from app.models import Item, Source, SourceKind, SourceStatus
from app.web import templates

router = APIRouter(prefix="/senders")


def _email_source(session: Session, source_id: int) -> Source:
    source = session.get(Source, source_id)
    if not source or source.kind != SourceKind.email:
        raise HTTPException(404, "Sender not found")
    return source


def _rows(session: Session, status: SourceStatus) -> list[dict]:
    """Senders with a status, each with its item count and most recent subject."""
    sources = session.exec(
        select(Source)
        .where(Source.kind == SourceKind.email, Source.status == status)
        .order_by(func.lower(Source.title))
    ).all()
    rows = []
    for s in sources:
        count = session.exec(select(func.count()).select_from(Item).where(Item.source_id == s.id)).one()
        latest = session.exec(
            select(Item).where(Item.source_id == s.id).order_by(col(Item.published_at).desc()).limit(1)
        ).first()
        rows.append({"source": s, "count": count, "latest": latest})
    return rows


@router.get("", response_class=HTMLResponse)
def senders_page(request: Request, session: Session = Depends(get_session)):
    ctx = {
        "pending": _rows(session, SourceStatus.pending),
        "muted": _rows(session, SourceStatus.muted),
    }
    return templates.TemplateResponse(request, "senders.html", ctx)


def _set_status(session: Session, source_id: int, status: SourceStatus) -> RedirectResponse:
    source = _email_source(session, source_id)
    source.status = status
    session.add(source)
    session.commit()
    return RedirectResponse("/senders", status_code=303)


@router.post("/{source_id}/approve")
def approve(source_id: int, session: Session = Depends(get_session)):
    return _set_status(session, source_id, SourceStatus.active)


@router.post("/{source_id}/mute")
def mute(source_id: int, session: Session = Depends(get_session)):
    return _set_status(session, source_id, SourceStatus.muted)


@router.post("/{source_id}/unmute")
def unmute(source_id: int, session: Session = Depends(get_session)):
    return _set_status(session, source_id, SourceStatus.active)
