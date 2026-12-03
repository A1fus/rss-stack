import httpx
import respx

from app.ingest.discovery import discover_feeds
from tests.conftest import fixture_bytes

HTML = b"""<html><head>
<link rel="alternate" type="application/rss+xml" title="Posts" href="/feed.xml">
<link rel="alternate" type="application/atom+xml" title="Comments" href="https://site.example/comments.atom">
<link rel="stylesheet" href="/style.css">
</head><body></body></html>"""


@respx.mock
async def test_html_page_with_alternate_links():
    respx.get("https://site.example/").respond(200, content=HTML, headers={"content-type": "text/html"})
    async with httpx.AsyncClient() as c:
        feeds = await discover_feeds(c, "site.example/")
    assert [f.url for f in feeds] == ["https://site.example/feed.xml", "https://site.example/comments.atom"]
    assert feeds[0].title == "Posts"


@respx.mock
async def test_direct_feed_url():
    respx.get("https://example.com/feed").respond(
        200, content=fixture_bytes("rss2.xml"), headers={"content-type": "application/rss+xml"}
    )
    async with httpx.AsyncClient() as c:
        feeds = await discover_feeds(c, "https://example.com/feed")
    assert len(feeds) == 1 and feeds[0].title == "Example Blog"


@respx.mock
async def test_fallback_common_paths():
    respx.get("https://bare.example/").respond(200, content=b"<html></html>", headers={"content-type": "text/html"})
    respx.get("https://bare.example/feed").respond(404)
    respx.get("https://bare.example/rss").respond(200, content=fixture_bytes("rss2.xml"))
    async with httpx.AsyncClient() as c:
        feeds = await discover_feeds(c, "https://bare.example/")
    assert [f.url for f in feeds] == ["https://bare.example/rss"]
