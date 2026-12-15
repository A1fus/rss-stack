import pytest
import respx
from bs4 import BeautifulSoup, Tag
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.db import get_session
from app.main import app
from app.models import Item, Source
from tests.conftest import fixture_bytes

FEED = "https://example.com/feed"


@pytest.fixture
def client(engine):
    def override():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = override
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def _one(soup: BeautifulSoup, selector: str) -> Tag:
    """Return the single element matching ``selector``, failing the test if absent."""
    el = soup.select_one(selector)
    assert isinstance(el, Tag), f"no element matches {selector!r}"
    return el


def test_empty_index(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "No feeds yet" in r.text


def test_add_feed_then_read(client, engine):
    with respx.mock(assert_all_called=False) as mock:
        mock.get(FEED).respond(200, content=fixture_bytes("rss2.xml"), headers={"content-type": "application/rss+xml"})
        r = client.post("/sources", data={"url": FEED})
    assert r.status_code == 204
    with Session(engine) as s:
        src = s.exec(select(Source)).one()
        assert r.headers["HX-Redirect"] == f"/?source_id={src.id}"
        item = s.exec(select(Item).where(Item.title == "Second post")).one()

    page = client.get(f"/?source_id={src.id}")
    assert "Example Blog" in page.text and "Second post" in page.text

    r = client.get(f"/items/{item.id}")
    assert r.status_code == 200 and "Hello" in r.text
    assert r.headers.get("HX-Trigger") == "countsChanged"
    with Session(engine) as s:
        read_item = s.get(Item, item.id)
        assert read_item is not None and read_item.is_read

    unread = client.get("/items?view=unread")
    assert "First post" in unread.text and "Second post" not in unread.text


def test_add_feed_no_feed_found(client):
    with respx.mock(assert_all_called=False) as mock:
        mock.get("https://nofeed.example/").respond(200, content=b"<html></html>", headers={"content-type": "text/html"})
        mock.route(host="nofeed.example").respond(404)
        r = client.post("/sources", data={"url": "https://nofeed.example/"})
    assert "No feed found" in r.text


def test_rename_source(client, engine):
    with Session(engine) as s:
        src = Source(feed_url=FEED, title="Old name")
        s.add(src)
        s.commit()
        sid = src.id
    r = client.post(f"/sources/{sid}/rename", headers={"HX-Prompt": "  New name  "})
    assert r.status_code == 204
    assert "itemsChanged" in r.headers["HX-Trigger"]
    with Session(engine) as s:
        src = s.get(Source, sid)
        assert src is not None and src.title == "New name"


def test_rename_source_rejects_blank_name(client, engine):
    with Session(engine) as s:
        src = Source(feed_url=FEED, title="Keep me")
        s.add(src)
        s.commit()
        sid = src.id
    assert client.post(f"/sources/{sid}/rename", headers={"HX-Prompt": "   "}).status_code == 400
    assert client.post(f"/sources/{sid}/rename").status_code == 400
    with Session(engine) as s:
        src = s.get(Source, sid)
        assert src is not None and src.title == "Keep me"


def test_rename_missing_source(client):
    assert client.post("/sources/999/rename", headers={"HX-Prompt": "X"}).status_code == 404


def test_rename_shows_in_list_header(client, engine):
    with Session(engine) as s:
        src = Source(feed_url=FEED, title="Before")
        s.add(src)
        s.commit()
        sid = src.id
    client.post(f"/sources/{sid}/rename", headers={"HX-Prompt": "After"})
    body = client.get(f"/items?source_id={sid}").text
    assert "After" in body and "Before" not in body


def test_rename_button_prefills_current_name(client, engine):
    with Session(engine) as s:
        src = Source(feed_url=FEED, title="Current & name")
        s.add(src)
        s.commit()
        sid = src.id
    body = client.get(f"/items?source_id={sid}").text
    assert 'data-rename-name="Current &amp; name"' in body
    assert f'data-rename-url="/sources/{sid}/rename"' in body


def test_delete_source(client, engine):
    with Session(engine) as s:
        src = Source(feed_url=FEED, title="X")
        s.add(src)
        s.commit()
        sid = src.id
        assert sid is not None
        s.add(Item(source_id=sid, external_id="a", title="t"))
        s.commit()
    r = client.post(f"/sources/{sid}/delete")
    assert r.status_code == 204
    with Session(engine) as s:
        assert s.get(Source, sid) is None
        assert s.exec(select(Item)).all() == []


def test_htmx_swaps_do_not_inherit_container_outerhtml(client, engine):
    """Regression: rows/buttons inherited hx-swap="outerHTML" from their pane and
    destroyed their targets (#reader, #toast, #add-result) on first use."""
    with Session(engine) as s:
        src = Source(feed_url=FEED, title="X")
        s.add(src)
        s.commit()
        src_id = src.id
        assert src_id is not None
        s.add(Item(source_id=src_id, external_id="a", title="t"))
        s.commit()

    soup = BeautifulSoup(client.get("/").text, "html.parser")
    for pane_id in ("sidebar", "item-list"):
        pane = _one(soup, f"#{pane_id}")
        assert pane["hx-swap"] == "outerHTML"
        assert pane["hx-disinherit"] == "*"
    row = _one(soup, ".row")
    assert row["hx-target"] == "#reader" and row["hx-swap"] == "innerHTML"
    assert _one(soup, '[hx-post="/refresh"]')["hx-swap"] == "innerHTML"
    assert _one(soup, 'form[hx-post="/sources"]')["hx-swap"] == "innerHTML"


def test_page_load_triggers_refresh_but_boosted_navigation_does_not(client, engine):
    """A full page load refreshes all feeds; htmx-boosted navigation (HX-Request) does not."""
    assert 'hx-trigger="load"' not in client.get("/").text  # no feeds yet, nothing to refresh

    with Session(engine) as s:
        s.add(Source(feed_url=FEED, title="X"))
        s.commit()

    assert 'hx-post="/refresh?mail=0" hx-trigger="load"' in client.get("/").text
    assert 'hx-trigger="load"' not in client.get("/", headers={"HX-Request": "true"}).text


def test_in_app_navigation_is_boosted(client, engine):
    """Feed links and the Unread/All toggles must swap in place, not reload the page,
    otherwise every click would count as a full page load and refresh all feeds."""
    with Session(engine) as s:
        s.add(Source(feed_url=FEED, title="X"))
        s.commit()
        sid = s.exec(select(Source)).one().id

    soup = BeautifulSoup(client.get("/").text, "html.parser")
    assert _one(soup, f'a[href="/?source_id={sid}"]')["hx-boost"] == "true"
    assert _one(soup, 'a[href="/"].nav-link')["hx-boost"] == "true"
    assert _one(soup, 'a[href="/settings"]')["hx-boost"] == "true"
    assert _one(soup, 'a[href^="/?view=unread"]')["hx-boost"] == "true"
    assert _one(soup, 'a[href^="/?view=all"]')["hx-boost"] == "true"
