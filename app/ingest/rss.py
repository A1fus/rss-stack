"""Fetch and parse RSS 2.0 / Atom / JSON Feed."""

import hashlib
import html
import json
import ssl
from datetime import UTC, datetime
from time import struct_time

import feedparser
import httpx
import truststore

from app.config import settings
from app.ingest.base import FetchResult, NormalisedItem
from app.models import utcnow


class FeedError(Exception):
    pass


def make_client() -> httpx.AsyncClient:
    # Use the OS trust store (macOS Keychain) so TLS works behind corporate
    # proxies / custom roots, matching what browsers and curl accept.
    ctx = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    return httpx.AsyncClient(
        verify=ctx,
        timeout=settings.fetch_timeout,
        follow_redirects=True,
        headers={"User-Agent": settings.user_agent},
    )


async def fetch_feed(
    client: httpx.AsyncClient,
    url: str,
    etag: str | None = None,
    last_modified: str | None = None,
) -> FetchResult:
    headers = {}
    if etag:
        headers["If-None-Match"] = etag
    if last_modified:
        headers["If-Modified-Since"] = last_modified

    resp = await client.get(url, headers=headers)
    if resp.status_code == 304:
        return FetchResult(not_modified=True, etag=etag, last_modified=last_modified)
    resp.raise_for_status()

    result = parse_feed(resp.content, base_url=str(resp.url))
    result.etag = resp.headers.get("ETag")
    result.last_modified = resp.headers.get("Last-Modified")
    return result


def parse_feed(content: bytes, base_url: str = "") -> FetchResult:
    if content.lstrip()[:1] == b"{":
        return _parse_json_feed(content)

    d = feedparser.parse(content, response_headers={"content-location": base_url})
    if d.bozo and not d.entries and not d.feed.get("title"):
        raise FeedError(f"Not a valid feed: {d.get('bozo_exception', 'unknown error')}")

    items = [_normalise_entry(e) for e in d.entries]
    return FetchResult(
        items=items,
        title=(d.feed.get("title") or "").strip() or None,
        site_url=d.feed.get("link"),
    )


def _normalise_entry(e) -> NormalisedItem:
    content = ""
    if e.get("content"):
        html_parts = [c for c in e.content if "html" in c.get("type", "")]
        content = (html_parts or e.content)[0].get("value", "")
    if not content:
        content = e.get("summary", "")

    title = (e.get("title") or "").strip()
    link = e.get("link")
    published = _struct_to_dt(e.get("published_parsed") or e.get("updated_parsed"))
    external_id = e.get("id") or link or _hash(title, content)

    return NormalisedItem(
        external_id=external_id,
        title=title or "(untitled)",
        published_at=published or utcnow(),
        content_html=content,
        author=e.get("author"),
        url=link,
    )


def _parse_json_feed(content: bytes) -> FetchResult:
    try:
        data = json.loads(content)
    except ValueError as exc:
        raise FeedError(f"Invalid JSON feed: {exc}") from exc
    if "jsonfeed.org" not in str(data.get("version", "")):
        raise FeedError("JSON document is not a JSON Feed")

    items = []
    for it in data.get("items", []):
        body = it.get("content_html")
        if not body and it.get("content_text"):
            body = f"<p>{html.escape(it['content_text'])}</p>"
        body = body or it.get("summary", "")
        authors = it.get("authors") or ([it["author"]] if it.get("author") else [])
        title = (it.get("title") or "").strip()
        items.append(
            NormalisedItem(
                external_id=str(it.get("id") or it.get("url") or _hash(title, body)),
                title=title or "(untitled)",
                published_at=_iso_to_dt(it.get("date_published") or it.get("date_modified"))
                or utcnow(),
                content_html=body,
                author=(authors[0].get("name") if authors else None),
                url=it.get("url"),
            )
        )
    return FetchResult(items=items, title=data.get("title"), site_url=data.get("home_page_url"))


def _struct_to_dt(t: struct_time | None) -> datetime | None:
    if not t:
        return None
    return datetime(*t[:6], tzinfo=UTC)  # feedparser normalises to UTC


def _iso_to_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    return dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)


def _hash(*parts: str) -> str:
    return "sha1:" + hashlib.sha1("\x00".join(parts).encode()).hexdigest()
