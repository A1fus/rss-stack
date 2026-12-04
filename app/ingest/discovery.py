"""Turn a site URL (or a feed URL) into one or more feed URLs."""

from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from app.ingest.rss import FeedError, parse_feed

FEED_TYPES = {
    "application/rss+xml",
    "application/atom+xml",
    "application/feed+json",
    "application/json",
    "application/rdf+xml",
    "text/xml",
    "application/xml",
}
COMMON_PATHS = ["/feed", "/rss", "/feed.xml", "/rss.xml", "/atom.xml", "/index.xml", "/feed.json"]


@dataclass
class DiscoveredFeed:
    url: str
    title: str | None = None


def normalise_url(url: str) -> str:
    url = url.strip()
    if not urlparse(url).scheme:
        url = "https://" + url
    return url


def _try_parse(content: bytes, url: str) -> DiscoveredFeed | None:
    try:
        result = parse_feed(content, base_url=url)
    except FeedError:
        return None
    if not result.items and not result.title:
        return None
    return DiscoveredFeed(url=url, title=result.title)


async def discover_feeds(client: httpx.AsyncClient, url: str) -> list[DiscoveredFeed]:
    url = normalise_url(url)
    resp = await client.get(url)
    resp.raise_for_status()
    final_url = str(resp.url)
    ctype = resp.headers.get("content-type", "").split(";")[0].strip().lower()

    # 1. The URL is already a feed.
    if "html" not in ctype:
        feed = _try_parse(resp.content, final_url)
        if feed:
            return [feed]

    # 2. <link rel="alternate"> tags in the page.
    found: list[DiscoveredFeed] = []
    seen: set[str] = set()
    soup = BeautifulSoup(resp.text, "html.parser")
    for link in soup.find_all("link", href=True):
        rels = [r.lower() for r in (link.get("rel") or [])]
        ltype = str(link.get("type") or "").lower()
        if "alternate" in rels and ltype in FEED_TYPES:
            href = urljoin(final_url, str(link["href"]))
            if href not in seen:
                seen.add(href)
                title = link.get("title")
                found.append(DiscoveredFeed(url=href, title=str(title) if title else None))
    if found:
        return found

    # 3. Guess common feed locations.
    base = f"{urlparse(final_url).scheme}://{urlparse(final_url).netloc}"
    for path in COMMON_PATHS:
        candidate = base + path
        try:
            r = await client.get(candidate)
        except httpx.HTTPError:
            continue
        if r.status_code == 200:
            feed = _try_parse(r.content, str(r.url))
            if feed:
                return [feed]
    return []
