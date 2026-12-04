import httpx
from fastapi import APIRouter, Depends, Form, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from sqlmodel import Session, col, delete, select, update

from app.db import get_session
from app.ingest.discovery import DiscoveredFeed, discover_feeds, normalise_url
from app.ingest.rss import make_client
from app.models import Item, Source, SourceKind
from app.services.refresh import refresh_source
from app.web import templates

router = APIRouter(prefix="/sources")


def _redirect(url: str) -> Response:
    return Response(status_code=204, headers={"HX-Redirect": url})


def _message(request: Request, text: str, error: bool = True) -> HTMLResponse:
    return templates.TemplateResponse(
        request, "_add_result.html", {"message": text, "error": error, "candidates": []}
    )


@router.post("", response_class=HTMLResponse)
async def add_source(
    request: Request,
    url: str = Form(...),
    direct: bool = Form(False),
    session: Session = Depends(get_session),
):
    if not url.strip():
        return _message(request, "Enter a website or feed URL.")
    url = normalise_url(url)

    async with make_client() as client:
        if direct:
            candidates = [DiscoveredFeed(url=url)]
        else:
            try:
                candidates = await discover_feeds(client, url)
            except httpx.HTTPStatusError as exc:
                return _message(request, f"Couldn't load that page (HTTP {exc.response.status_code}).")
            except httpx.HTTPError:
                return _message(request, "Couldn't reach that URL.")

        if not candidates:
            return _message(request, "No feed found at that URL.")
        if len(candidates) > 1:
            return templates.TemplateResponse(
                request, "_add_result.html", {"candidates": candidates, "message": None}
            )

        feed = candidates[0]
        existing = session.exec(select(Source).where(Source.feed_url == feed.url)).first()
        if existing:
            return _redirect(f"/?source_id={existing.id}")

        # Title comes from the feed itself; the <link title> is only a fallback.
        source = Source(kind=SourceKind.rss, feed_url=feed.url)
        session.add(source)
        session.commit()
        session.refresh(source)
        await refresh_source(session, source, client, fallback_title=(feed.title or "").strip() or None)

    # Any first-fetch error is shown in the source header after redirect.
    return _redirect(f"/?source_id={source.id}")


@router.post("/{source_id}/mark-read")
def mark_source_read(source_id: int, session: Session = Depends(get_session)):
    if not session.get(Source, source_id):
        raise HTTPException(404, "Source not found")
    session.exec(
        update(Item).where(col(Item.source_id) == source_id, col(Item.is_read) == False).values(is_read=True)  # noqa: E712
    )
    session.commit()
    return Response(status_code=204, headers={"HX-Trigger": "countsChanged, itemsChanged"})


@router.post("/{source_id}/rename")
def rename_source(
    source_id: int,
    hx_prompt: str | None = Header(None, alias="HX-Prompt"),
    session: Session = Depends(get_session),
):
    """Set a feed's display name. htmx sends the name from its hx-prompt dialog in HX-Prompt."""
    source = session.get(Source, source_id)
    if not source:
        raise HTTPException(404, "Source not found")
    title = (hx_prompt or "").strip()
    if not title:
        raise HTTPException(400, "Name can't be empty")
    source.title = title
    session.add(source)
    session.commit()
    return Response(status_code=204, headers={"HX-Trigger": "countsChanged, itemsChanged"})


@router.post("/{source_id}/delete")
def delete_source(source_id: int, session: Session = Depends(get_session)):
    source = session.get(Source, source_id)
    if not source:
        raise HTTPException(404, "Source not found")
    session.exec(delete(Item).where(col(Item.source_id) == source_id))
    session.delete(source)
    session.commit()
    return _redirect("/")
