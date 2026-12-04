from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlmodel import Session

from app.config import settings
from app.db import get_session
from app.ingest.rss import make_client
from app.models import Item, Source
from app.services.app_settings import get_default_view
from app.services.mail import refresh_mail
from app.services.refresh import refresh_all
from app.web import query_items, sidebar_context, templates

router = APIRouter()
View = Literal["all", "unread"]


def _view(session: Session, view: View | None) -> str:
    """An explicit ?view= wins; otherwise the default chosen in Settings."""
    return view or get_default_view(session)


def _list_context(session: Session, view: str, source_id: int | None, offset: int = 0) -> dict:
    rows, has_more = query_items(session, view, source_id, offset)
    current_source = session.get(Source, source_id) if source_id else None
    return {
        "view": view,
        "source_id": source_id,
        "current_source": current_source,
        "rows": rows,
        "has_more": has_more,
        "next_offset": offset + settings.page_size,
    }


def _mark_read(session: Session, item: Item) -> bool:
    if item.is_read:
        return False
    item.is_read = True
    session.add(item)
    session.commit()
    return True


@router.get("/", response_class=HTMLResponse)
def index(
    request: Request,
    view: View | None = None,
    source_id: int | None = None,
    item: int | None = None,
    session: Session = Depends(get_session),
):
    selected = session.get(Item, item) if item else None
    if selected:
        _mark_read(session, selected)
    sidebar_ctx = sidebar_context(session)
    ctx = {
        **sidebar_ctx,
        **_list_context(session, _view(session, view), source_id),
        "selected": selected,
        "selected_source": session.get(Source, selected.source_id) if selected else None,
        # Full page loads and browser reloads refresh every feed. htmx-boosted navigation
        # (clicking a feed or filter) also sends HX-Request, so it does not.
        "refresh_on_load": not request.headers.get("HX-Request") and bool(sidebar_ctx["feeds"]),
    }
    return templates.TemplateResponse(request, "index.html", ctx)


@router.get("/sidebar", response_class=HTMLResponse)
def sidebar(
    request: Request,
    source_id: int | None = None,
    session: Session = Depends(get_session),
):
    ctx = {**sidebar_context(session), "source_id": source_id}
    return templates.TemplateResponse(request, "_sidebar.html", ctx)


@router.get("/items", response_class=HTMLResponse)
def item_list(
    request: Request,
    view: View | None = None,
    source_id: int | None = None,
    offset: int = 0,
    session: Session = Depends(get_session),
):
    ctx = _list_context(session, _view(session, view), source_id, offset)
    # Pagination requests get only the extra rows; full refreshes get the whole pane.
    tpl = "_item_rows.html" if offset else "_item_list.html"
    return templates.TemplateResponse(request, tpl, ctx)


@router.get("/items/{item_id}", response_class=HTMLResponse)
def read_item(request: Request, item_id: int, session: Session = Depends(get_session)):
    item = session.get(Item, item_id)
    if not item:
        raise HTTPException(404, "Item not found")
    changed = _mark_read(session, item)
    resp = templates.TemplateResponse(
        request,
        "_reader.html",
        {"selected": item, "selected_source": session.get(Source, item.source_id)},
    )
    if changed:
        resp.headers["HX-Trigger"] = "countsChanged"
    return resp


@router.post("/refresh", response_class=HTMLResponse)
async def refresh(
    request: Request,
    # The Refresh button checks Gmail too. Page-load refreshes pass mail=0 to stay fast.
    mail: bool = True,
    session: Session = Depends(get_session),
):
    async with make_client() as client:
        summary = await refresh_all(session, client)
    if mail:
        await refresh_mail(session, summary)
    resp = templates.TemplateResponse(request, "_refresh_status.html", {"summary": summary})
    resp.headers["HX-Trigger"] = "itemsChanged"
    return resp
