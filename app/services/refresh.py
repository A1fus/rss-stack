"""Fetch all active sources and store new items."""

import asyncio
from dataclasses import dataclass, field
from urllib.parse import urlparse

import httpx
from sqlmodel import Session, col, select

from app.config import settings
from app.ingest.base import FetchResult, NormalisedItem
from app.ingest.rss import fetch_feed
from app.ingest.sanitise import html_to_text, sanitise_email_html, sanitise_html
from app.models import Item, Source, SourceKind, SourceStatus, utcnow
from app.services.app_settings import NEW_FEEDS_START_READ, get_bool


@dataclass
class RefreshSummary:
    sources_checked: int = 0
    new_items: int = 0
    new_senders: int = 0  # email senders seen for the first time (milestone 2)
    failures: list[tuple[str, str]] = field(default_factory=list)


def store_items(session: Session, source: Source, items: list[NormalisedItem]) -> int:
    """Insert items not already stored for this source. Returns count inserted."""
    if not items:
        return 0
    assert source.id is not None, "sources must be persisted before storing items"
    # A feed with nothing stored yet is being loaded for the first time.
    initial = session.exec(select(Item.id).where(Item.source_id == source.id).limit(1)).first() is None
    start_read = initial and get_bool(session, NEW_FEEDS_START_READ)
    ids = [i.external_id for i in items]
    existing = set(
        session.exec(
            select(Item.external_id).where(
                Item.source_id == source.id, col(Item.external_id).in_(ids)
            )
        ).all()
    )
    sanitise = sanitise_email_html if source.kind == SourceKind.email else sanitise_html
    added = 0
    for it in items:
        if it.external_id in existing:
            continue
        existing.add(it.external_id)
        clean = sanitise(it.content_html)
        session.add(
            Item(
                source_id=source.id,
                external_id=it.external_id,
                title=it.title,
                author=it.author,
                url=it.url,
                published_at=it.published_at,
                content_html=clean,
                summary=html_to_text(clean),
                is_read=start_read,
            )
        )
        added += 1
    return added


def _feed_url(source: Source) -> str:
    if not source.feed_url:
        raise ValueError(f"source {source.id} has no feed URL")
    return source.feed_url


def apply_result(
    session: Session,
    source: Source,
    result: FetchResult | None,
    error: Exception | None,
    fallback_title: str | None = None,
) -> int:
    source.last_fetched_at = utcnow()
    if error is not None:
        source.last_error = _describe(error)
        session.add(source)
        return 0

    assert result is not None, "a fetch must produce either a result or an error"
    source.last_error = None
    if result.not_modified:
        session.add(source)
        return 0
    source.etag = result.etag
    source.last_modified = result.last_modified
    if not source.title:
        source.title = (
            result.title
            or fallback_title
            or urlparse(source.feed_url or "").netloc
            or "Untitled feed"
        )
    if not source.site_url and result.site_url:
        source.site_url = result.site_url
    session.add(source)
    return store_items(session, source, result.items)


async def refresh_source(
    session: Session,
    source: Source,
    client: httpx.AsyncClient,
    fallback_title: str | None = None,
) -> int:
    try:
        result, error = await fetch_feed(client, _feed_url(source), source.etag, source.last_modified), None
    except Exception as exc:  # noqa: BLE001 - per-source failures must not abort refresh
        result, error = None, exc
    added = apply_result(session, source, result, error, fallback_title)
    if not source.title:  # first fetch failed; still give it a usable name
        source.title = fallback_title or urlparse(source.feed_url or "").netloc
        session.add(source)
    session.commit()
    return added


async def refresh_all(session: Session, client: httpx.AsyncClient) -> RefreshSummary:
    sources = session.exec(
        select(Source).where(
            Source.kind == SourceKind.rss, Source.status == SourceStatus.active
        )
    ).all()
    sem = asyncio.Semaphore(settings.fetch_concurrency)

    async def fetch_one(src: Source):
        async with sem:
            try:
                return src, await fetch_feed(client, _feed_url(src), src.etag, src.last_modified), None
            except Exception as exc:  # noqa: BLE001
                return src, None, exc

    # Network in parallel; DB writes sequentially on this task (SQLite-friendly).
    results = await asyncio.gather(*(fetch_one(s) for s in sources))
    summary = RefreshSummary(sources_checked=len(sources))
    for src, result, error in results:
        summary.new_items += apply_result(session, src, result, error)
        if error is not None:
            summary.failures.append((src.title or src.feed_url or "", src.last_error or ""))
    session.commit()
    return summary


def _describe(exc: Exception) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    if isinstance(exc, httpx.TimeoutException):
        return "Timed out"
    if isinstance(exc, httpx.HTTPError):
        return f"Network error: {exc.__class__.__name__}"
    return str(exc)[:500] or exc.__class__.__name__
