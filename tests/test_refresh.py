import httpx
import respx
from sqlmodel import select

from app.models import Item, Source
from app.services.refresh import refresh_all
from tests.conftest import fixture_bytes

FEED = "https://example.com/feed"


def add_source(session, url=FEED, title=""):
    s = Source(feed_url=url, title=title)
    session.add(s)
    session.commit()
    session.refresh(s)
    return s


@respx.mock
async def test_refresh_stores_dedupes_and_sanitizes(session):
    src = add_source(session)
    respx.get(FEED).respond(200, content=fixture_bytes("rss2.xml"), headers={"ETag": '"v1"'})
    async with httpx.AsyncClient() as c:
        first = await refresh_all(session, c)
        second = await refresh_all(session, c)

    assert first.new_items == 2 and second.new_items == 0
    items = session.exec(select(Item)).all()
    assert len(items) == 2
    session.refresh(src)
    assert src.title == "Example Blog"
    assert src.etag == '"v1"'
    post = next(i for i in items if i.title == "Second post")
    assert "<script" not in post.content_html
    assert "onerror" not in post.content_html
    assert post.summary.startswith("Hello world")


@respx.mock
async def test_conditional_get_304(session):
    src = add_source(session, title="Kept")
    src.etag = '"v1"'
    session.add(src)
    session.commit()
    route = respx.get(FEED).respond(304)
    async with httpx.AsyncClient() as c:
        summary = await refresh_all(session, c)
    assert route.calls.last.request.headers["If-None-Match"] == '"v1"'
    assert summary.new_items == 0 and not summary.failures
    session.refresh(src)
    assert src.etag == '"v1"' and src.last_error is None


@respx.mock
async def test_failure_is_recorded_not_fatal(session):
    bad = add_source(session, "https://bad.example/feed", "Bad")
    add_source(session, FEED)
    respx.get("https://bad.example/feed").respond(500)
    respx.get(FEED).respond(200, content=fixture_bytes("rss2.xml"))
    async with httpx.AsyncClient() as c:
        summary = await refresh_all(session, c)
    assert summary.new_items == 2
    assert summary.failures == [("Bad", "HTTP 500")]
    session.refresh(bad)
    assert bad.last_error == "HTTP 500"
