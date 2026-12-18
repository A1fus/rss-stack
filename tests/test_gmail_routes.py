import pytest
from fastapi.testclient import TestClient
from imapclient.exceptions import LoginError
from sqlmodel import Session, select

from app.config import settings as app_config
from app.db import get_session
from app.ingest import imap_gmail
from app.main import app
from app.models import AppSetting, Item, Source, SourceKind, SourceStatus
from app.services import credentials


@pytest.fixture
def client(engine):
    def override():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = override
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def no_env_gmail(monkeypatch):
    """Make sure READER_GMAIL_* settings from the developer's environment don't leak into tests."""
    monkeypatch.setattr(app_config, "gmail_address", None)
    monkeypatch.setattr(app_config, "gmail_app_password", None)


def _sender(engine, status: SourceStatus, key="digest@news.example.com", title="Digest") -> int:
    with Session(engine) as s:
        src = Source(kind=SourceKind.email, sender_key=key, title=title, status=status)
        s.add(src)
        s.commit()
        s.refresh(src)
        assert src.id is not None
        s.add(Item(source_id=src.id, external_id="1", title="An issue"))
        s.commit()
        assert src.id is not None
        return src.id


def _status(engine, source_id: int) -> SourceStatus:
    with Session(engine) as s:
        return s.get(Source, source_id).status  # type: ignore[union-attr]


# --- New senders queue -------------------------------------------------------------------


def test_pending_sender_is_listed_and_can_be_approved(client, engine):
    sid = _sender(engine, SourceStatus.pending)

    page = client.get("/senders")
    assert "Digest" in page.text and "An issue" in page.text

    r = client.post(f"/senders/{sid}/approve", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/senders"
    assert _status(engine, sid) == SourceStatus.active

    # Approved newsletters appear under Newsletters in the sidebar, not under Feeds.
    sidebar = client.get("/sidebar").text
    assert "Newsletters" in sidebar and "Digest" in sidebar
    assert "New senders" not in sidebar  # nothing pending any more


def test_mute_and_unmute_round_trip(client, engine):
    sid = _sender(engine, SourceStatus.pending)

    client.post(f"/senders/{sid}/mute")
    assert _status(engine, sid) == SourceStatus.muted
    assert "Muted" in client.get("/senders").text

    client.post(f"/senders/{sid}/unmute")
    assert _status(engine, sid) == SourceStatus.active


def test_rss_source_cannot_be_approved_from_the_senders_queue(client, engine):
    with Session(engine) as s:
        feed = Source(kind=SourceKind.rss, feed_url="https://example.com/feed", title="Feed")
        s.add(feed)
        s.commit()
        s.refresh(feed)
        fid = feed.id
    assert client.post(f"/senders/{fid}/approve").status_code == 404


def test_pending_count_appears_in_sidebar(client, engine):
    _sender(engine, SourceStatus.pending)
    assert "New senders" in client.get("/").text


# --- Gmail settings ----------------------------------------------------------------------


def test_save_gmail_stores_address_and_password_in_keychain(client, engine, no_env_gmail):
    r = client.post(
        "/settings/gmail",
        data={"address": " you.reads@gmail.com ", "password": "abcd efgh ijkl mnop"},
        follow_redirects=False,
    )
    assert r.status_code == 303 and r.headers["location"] == "/settings?saved=gmail"

    with Session(engine) as s:
        assert s.get(AppSetting, credentials.GMAIL_ADDRESS_KEY).value == "you.reads@gmail.com"  # type: ignore[union-attr]
    assert credentials.stored_password() == "abcd efgh ijkl mnop"

    page = client.get("/settings").text
    assert 'value="you.reads@gmail.com"' in page
    assert "Stored in the macOS Keychain" in page
    assert "abcd efgh" not in page  # the password itself is never rendered


def test_blank_password_keeps_the_saved_one(client, engine, no_env_gmail):
    client.post("/settings/gmail", data={"address": "a@gmail.com", "password": "secret"})
    client.post("/settings/gmail", data={"address": "b@gmail.com", "password": ""})
    assert credentials.stored_password() == "secret"
    with Session(engine) as s:
        assert s.get(AppSetting, credentials.GMAIL_ADDRESS_KEY).value == "b@gmail.com"  # type: ignore[union-attr]


def test_invalid_address_is_rejected(client, no_env_gmail):
    r = client.post("/settings/gmail", data={"address": "not-an-address", "password": "x"})
    assert r.status_code == 200 and "Enter the full Gmail address." in r.text


def test_env_fallback_is_used_when_nothing_is_saved(engine, monkeypatch):
    from pydantic import SecretStr

    monkeypatch.setattr(app_config, "gmail_address", "env@gmail.com")
    monkeypatch.setattr(app_config, "gmail_app_password", SecretStr("from-env"))
    with Session(engine) as s:
        creds = credentials.gmail_credentials(s)
    assert creds is not None and creds.address == "env@gmail.com" and creds.password == "from-env"
    assert credentials.password_source() == "env"


def test_test_connection_reports_success(client, monkeypatch, no_env_gmail):
    seen = {}

    def ok(address, password, timeout):
        seen.update(address=address, password=password)

    monkeypatch.setattr(imap_gmail, "test_login", ok)
    r = client.post(
        "/settings/gmail/test", data={"address": "me@gmail.com", "password": "pw"}
    )
    assert "Connected to me@gmail.com." in r.text
    assert seen == {"address": "me@gmail.com", "password": "pw"}


def test_test_connection_reports_bad_password(client, monkeypatch, no_env_gmail):
    def refuse(address, password, timeout):
        raise LoginError("[AUTHENTICATIONFAILED]")

    monkeypatch.setattr(imap_gmail, "test_login", refuse)
    r = client.post("/settings/gmail/test", data={"address": "me@gmail.com", "password": "bad"})
    assert "Gmail rejected the address or App Password" in r.text


def test_test_connection_uses_saved_credentials_when_form_is_blank(client, monkeypatch, no_env_gmail):
    client.post("/settings/gmail", data={"address": "me@gmail.com", "password": "saved-pw"})
    seen = {}

    def ok(address, password, timeout):
        seen["password"] = password

    monkeypatch.setattr(imap_gmail, "test_login", ok)
    r = client.post("/settings/gmail/test", data={"address": "", "password": ""})
    assert "Connected to me@gmail.com." in r.text
    assert seen["password"] == "saved-pw"


def test_test_connection_without_any_credentials(client, no_env_gmail):
    r = client.post("/settings/gmail/test", data={"address": "", "password": ""})
    assert "Save an address and App Password first." in r.text


def test_keychain_failure_saves_nothing_and_says_so(client, engine, monkeypatch, no_env_gmail):
    from keyring.errors import KeyringError

    def broken(*a, **k):
        raise KeyringError("no keychain")

    monkeypatch.setattr(credentials.keyring, "set_password", broken)
    r = client.post("/settings/gmail", data={"address": "me@gmail.com", "password": "pw"})
    assert r.status_code == 200 and "save the App Password to the Keychain" in r.text
    with Session(engine) as s:
        assert s.get(AppSetting, credentials.GMAIL_ADDRESS_KEY) is None


# --- Rendering ----------------------------------------------------------------------------


def test_newsletter_renders_in_a_sandboxed_iframe(client, engine):
    sid = _sender(engine, SourceStatus.active)
    with Session(engine) as s:
        item = s.exec(select(Item).where(Item.source_id == sid)).one()
        item.content_html = '<style>p { color: red }</style><p class="x">Hi &amp; bye</p>'
        s.add(item)
        s.commit()
        item_id = item.id

    html = client.get(f"/items/{item_id}").text

    assert '<iframe class="email-frame"' in html
    assert 'sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox"' in html
    assert "allow-scripts" not in html
    # The newsletter only appears escaped inside srcdoc, never as live markup in the app page.
    assert "<style>p" not in html
    assert "&lt;p class=&#34;x&#34;&gt;Hi &amp;amp; bye&lt;/p&gt;" in html


def test_feed_items_still_render_inline(client, engine):
    with Session(engine) as s:
        src = Source(kind=SourceKind.rss, feed_url="https://example.com/feed", title="Blog")
        s.add(src)
        s.commit()
        assert src.id is not None
        item = Item(source_id=src.id, external_id="1", title="Post", content_html="<p>Inline</p>")
        s.add(item)
        s.commit()
        item_id = item.id

    html = client.get(f"/items/{item_id}").text
    assert '<div class="content"><p>Inline</p></div>' in html
    assert "<iframe" not in html
