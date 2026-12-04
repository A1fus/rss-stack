import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.db import get_session
from app.main import app
from app.models import Item, Source
from app.services.app_settings import NEW_FEEDS_START_READ, get_bool, set_bool
from app.services.refresh import refresh_all
from tests.conftest import fixture_bytes

FEED = "https://example.com/feed"
OTHER = "https://other.example/feed"


@pytest.fixture
def client(engine):
    def override():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = override
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def add_source(session, url, title="X"):
    s = Source(feed_url=url, title=title)
    session.add(s)
    session.commit()
    session.refresh(s)
    return s


def read_flags(session, source_id):
    return [i.is_read for i in session.exec(select(Item).where(Item.source_id == source_id)).all()]


@respx.mock
async def test_new_feed_starts_unread_by_default(session):
    src = add_source(session, FEED)
    respx.get(FEED).respond(200, content=fixture_bytes("rss2.xml"))
    async with httpx.AsyncClient() as c:
        await refresh_all(session, c)
    assert read_flags(session, src.id) == [False, False]


def _rss(*guids):
    items = "".join(
        f"<item><title>Post {g}</title><guid>{g}</guid><link>https://example.com/{g}</link>"
        f"<description>x</description></item>"
        for g in guids
    )
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>T</title>{items}</channel></rss>'.encode()


@respx.mock
async def test_setting_applies_only_to_first_load(session):
    set_bool(session, NEW_FEEDS_START_READ, True)
    src = add_source(session, FEED)
    route = respx.get(FEED)
    async with httpx.AsyncClient() as c:
        route.respond(200, content=_rss("a", "b"))
        await refresh_all(session, c)
        assert read_flags(session, src.id) == [True, True]

        # Feed gains a new item later: it arrives unread, not as part of the initial load.
        route.respond(200, content=_rss("a", "b", "c"))
        summary = await refresh_all(session, c)
    assert summary.new_items == 1
    new = session.exec(select(Item).where(Item.title == "Post c")).one()
    assert new.is_read is False


def test_setting_defaults_to_false_and_round_trips(session):
    assert get_bool(session, NEW_FEEDS_START_READ) is False
    set_bool(session, NEW_FEEDS_START_READ, True)
    assert get_bool(session, NEW_FEEDS_START_READ) is True
    set_bool(session, NEW_FEEDS_START_READ, False)
    assert get_bool(session, NEW_FEEDS_START_READ) is False


def test_mark_source_read_only_touches_that_source(client, engine):
    with Session(engine) as s:
        a = add_source(s, FEED, "A")
        b = add_source(s, OTHER, "B")
        assert a.id is not None and b.id is not None
        s.add(Item(source_id=a.id, external_id="1", title="a1"))
        s.add(Item(source_id=a.id, external_id="2", title="a2", is_read=True))
        s.add(Item(source_id=b.id, external_id="3", title="b1"))
        s.commit()
        aid, bid = a.id, b.id

    r = client.post(f"/sources/{aid}/mark-read")
    assert r.status_code == 204
    assert "itemsChanged" in r.headers["HX-Trigger"]
    with Session(engine) as s:
        assert read_flags(s, aid) == [True, True]
        assert read_flags(s, bid) == [False]


def test_mark_source_read_404_for_unknown_source(client):
    assert client.post("/sources/9999/mark-read").status_code == 404


def test_feed_header_has_mark_all_read_button(client, engine):
    with Session(engine) as s:
        src = add_source(s, FEED, "A")
        sid = src.id
    page = client.get(f"/?source_id={sid}")
    assert f'hx-post="/sources/{sid}/mark-read"' in page.text
    assert "Mark all as read" in page.text
    assert "mark-read" not in client.get("/").text


def test_settings_page_save_and_reload(client, engine):
    page = client.get("/settings")
    assert page.status_code == 200 and "Start new feeds as read" in page.text
    assert "checked" not in page.text.split('id="new_feeds_start_read"')[1].split(">")[0]

    r = client.post("/settings", data={"new_feeds_start_read": "1"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/settings?saved=1"
    with Session(engine) as s:
        assert get_bool(s, NEW_FEEDS_START_READ) is True

    page = client.get("/settings?saved=1")
    assert "checked" in page.text.split('id="new_feeds_start_read"')[1].split(">")[0]
    assert "Saved" in page.text

    client.post("/settings", data={}, follow_redirects=False)
    with Session(engine) as s:
        assert get_bool(s, NEW_FEEDS_START_READ) is False


def test_sidebar_links_to_settings(client):
    assert 'href="/settings"' in client.get("/").text


def _seed_feed_with_one_read(engine):
    with Session(engine) as s:
        src = add_source(s, FEED, "A")
        assert src.id is not None
        s.add(Item(source_id=src.id, external_id="u", title="Fresh post"))
        s.add(Item(source_id=src.id, external_id="r", title="Seen post", is_read=True))
        s.commit()
        return src.id


def _seg_on(html):
    from bs4 import BeautifulSoup

    seg = BeautifulSoup(html, "html.parser").select_one(".seg")
    assert seg is not None
    links = [a.get_text(strip=True) for a in seg.find_all("a")]
    on = [a.get_text(strip=True) for a in seg.find_all("a", class_="on")]
    return links, on


def test_default_view_is_unread(client, engine):
    sid = _seed_feed_with_one_read(engine)
    links, on = _seg_on(client.get("/").text)
    assert links == ["Unread", "All"] and on == ["Unread"]
    html = client.get("/").text
    assert "Fresh post" in html and "Seen post" not in html
    assert "Seen post" in client.get(f"/?source_id={sid}&view=all").text


def test_saved_default_view_applies_on_launch_and_feed_open(client, engine):
    sid = _seed_feed_with_one_read(engine)
    client.post("/settings", data={"default_view": "all"}, follow_redirects=False)
    links, on = _seg_on(client.get("/").text)
    assert on == ["All"]
    assert "Seen post" in client.get(f"/?source_id={sid}").text
    assert "Seen post" in client.get("/items").text
    # An explicit view in the URL still wins over the default.
    assert _seg_on(client.get("/?view=unread").text)[1] == ["Unread"]
    assert "Seen post" not in client.get("/items?view=unread").text


def _checked_default_view(client):
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(client.get("/settings").text, "html.parser")
    checked = soup.select('input[name="default_view"][checked]')
    assert len(checked) == 1
    return checked[0]["value"]


def test_settings_page_shows_and_saves_default_view(client, engine):
    assert _checked_default_view(client) == "unread"
    client.post("/settings", data={"default_view": "all"}, follow_redirects=False)
    assert _checked_default_view(client) == "all"
    client.post("/settings", data={}, follow_redirects=False)
    assert _checked_default_view(client) == "unread"


def test_sidebar_has_no_unread_link_and_gear_is_in_footer(client, engine):
    from bs4 import BeautifulSoup

    _seed_feed_with_one_read(engine)
    soup = BeautifulSoup(client.get("/").text, "html.parser")
    nav_names = [a.get_text(strip=True) for a in soup.select(".nav a")]
    assert nav_names == ["All items"]
    foot = soup.select_one("aside.sidebar > footer.sidebar-foot")
    assert foot is not None and foot.select_one('a[href="/settings"][aria-label="Settings"] svg')
    feed_link = soup.select_one(".source-list a.nav-link")
    assert feed_link is not None
    href = str(feed_link["href"])
    assert href.startswith("/?source_id=") and "view=" not in href
