from datetime import date

import pytest
from imapclient.exceptions import IMAPClientError, LoginError
from sqlmodel import select

from app.ingest import imap_gmail
from app.models import Item, MailSyncState, Source, SourceKind, SourceStatus
from app.services import mail
from app.services.credentials import GmailCredentials
from app.services.refresh import RefreshSummary
from app.web import query_items
from tests.conftest import fixture_bytes


def _msg(mid: str, subject: str, sender: str = "digest@news.example.com", list_id: str | None = None) -> bytes:
    lines = [
        f"From: Digest <{sender}>",
        f"Subject: {subject}",
        "Date: Tue, 01 Dec 2026 09:00:00 +0000",
        f"Message-ID: <{mid}>",
    ]
    if list_id:
        lines.append(f"List-Id: <{list_id}>")
    return ("\r\n".join(lines) + f"\r\nContent-Type: text/html\r\n\r\n<p>Body of {subject}</p>").encode()


class FakeIMAP:
    """Just enough of IMAPClient for the intake code: select_folder, search, fetch, logout."""

    def __init__(self, mailboxes: dict[str, tuple[int, dict[int, bytes]]]):
        self.mailboxes = mailboxes
        self.selected: str | None = None
        self.criteria: list[str] = []
        self.fail_select: set[str] = set()

    def put(self, mailbox: str, uid: int, raw: bytes) -> None:
        self.mailboxes[mailbox][1][uid] = raw

    def select_folder(self, name, readonly=False):
        if name in self.fail_select:
            raise IMAPClientError("boom")
        self.selected = name
        uidvalidity, msgs = self.mailboxes[name]
        return {b"UIDVALIDITY": uidvalidity, b"EXISTS": len(msgs)}

    def search(self, criteria):
        self.criteria.append(criteria)
        uids = sorted(self.mailboxes[self.selected][1])  # type: ignore[index]
        if criteria.startswith("UID "):
            start = int(criteria.split()[1].split(":")[0])
            hits = [u for u in uids if u >= start]
            # Real IMAP returns the newest message for "N:*" even when N is past it.
            return hits or uids[-1:]
        assert criteria.startswith("SINCE "), criteria
        return uids  # the fake ignores dates

    def fetch(self, uids, parts):
        msgs = self.mailboxes[self.selected][1]  # type: ignore[index]
        return {u: {b"BODY[]": msgs[u]} for u in uids}

    def logout(self):
        pass


@pytest.fixture
def fake(monkeypatch):
    client = FakeIMAP({"INBOX": (100, {}), "[Gmail]/Spam": (200, {})})
    monkeypatch.setattr(imap_gmail, "connect", lambda *a, **k: client)
    monkeypatch.setattr(mail, "gmail_credentials", lambda session: GmailCredentials("me@gmail.com", "pw"))
    return client


async def sync(session) -> RefreshSummary:
    summary = RefreshSummary()
    await mail.refresh_mail(session, summary)
    return summary


def _sender(session, key: str) -> Source:
    return session.exec(select(Source).where(Source.sender_key == key)).one()


async def test_first_sync_backfills_then_only_fetches_new(session, fake):
    fake.put("INBOX", 1, _msg("a", "First"))
    fake.put("INBOX", 2, _msg("b", "Second"))

    first = await sync(session)
    assert first.new_items == 2 and first.new_senders == 1 and not first.failures
    assert fake.criteria[0].startswith("SINCE ")  # first sync is a date-bounded backfill

    fake.put("INBOX", 3, _msg("c", "Third"))
    second = await sync(session)
    assert second.new_items == 1 and second.new_senders == 0
    assert "UID 3:*" in fake.criteria
    assert len(session.exec(select(Item)).all()) == 3

    state = session.get(MailSyncState, "INBOX")
    assert state is not None and state.uidvalidity == 100 and state.last_uid == 3


async def test_uidvalidity_change_rebackfills_without_duplicates(session, fake):
    fake.put("INBOX", 1, _msg("a", "First"))
    await sync(session)

    fake.mailboxes["INBOX"] = (555, fake.mailboxes["INBOX"][1])  # Gmail renumbered the mailbox
    searches_before = len(fake.criteria)
    again = await sync(session)

    # INBOX is searched first in each sync. Old UIDs are meaningless now, so search by date.
    assert fake.criteria[searches_before].startswith("SINCE ")
    assert again.new_items == 0
    assert len(session.exec(select(Item)).all()) == 1
    state = session.get(MailSyncState, "INBOX")
    assert state is not None and state.uidvalidity == 555


async def test_new_sender_is_pending_and_hidden_until_approved(session, fake):
    fake.put("INBOX", 1, _msg("a", "Hello"))
    await sync(session)

    source = _sender(session, "digest@news.example.com")
    assert source.kind == SourceKind.email and source.status == SourceStatus.pending
    assert source.title == "Digest"
    rows, _ = query_items(session, "all", None)
    assert rows == []  # stored, but not in the timeline yet

    source.status = SourceStatus.active
    session.add(source)
    session.commit()
    rows, _ = query_items(session, "all", None)
    assert [item.title for item, _src in rows] == ["Hello"]


async def test_same_list_id_from_different_addresses_is_one_sender(session, fake):
    fake.put("INBOX", 1, _msg("a", "One", sender="a@news.example.com", list_id="weekly.example.com"))
    fake.put("INBOX", 2, _msg("b", "Two", sender="b@news.example.com", list_id="weekly.example.com"))
    summary = await sync(session)

    assert summary.new_senders == 1
    assert len(session.exec(select(Source)).all()) == 1


async def test_muted_sender_is_stored_but_hidden_and_restored_on_unmute(session, fake):
    fake.put("INBOX", 1, _msg("a", "Old issue"))
    await sync(session)
    source = _sender(session, "digest@news.example.com")
    source.status = SourceStatus.muted
    session.add(source)
    session.commit()

    fake.put("INBOX", 2, _msg("b", "New issue"))
    summary = await sync(session)

    assert summary.new_items == 0  # a muted sender does not count as new items
    assert len(session.exec(select(Item)).all()) == 2
    assert query_items(session, "all", None)[0] == []

    source.status = SourceStatus.active
    session.add(source)
    session.commit()
    rows, _ = query_items(session, "all", None)
    assert {item.title for item, _ in rows} == {"Old issue", "New issue"}


async def test_newsletter_html_is_sanitised_on_store(session, fake):
    fake.put("INBOX", 1, fixture_bytes("newsletter.eml"))
    await sync(session)

    item = session.exec(select(Item)).one()
    assert "<h1>Issue 12</h1>" in item.content_html
    assert "<script" not in item.content_html
    source = _sender(session, "digest.news.example.com")
    assert source.list_unsubscribe == "<https://news.example.com/unsub?u=1>"


async def test_login_failure_is_reported_and_state_untouched(session, monkeypatch):
    def refuse(*a, **k):
        raise LoginError("[AUTHENTICATIONFAILED] Invalid credentials")

    monkeypatch.setattr(imap_gmail, "connect", refuse)
    monkeypatch.setattr(mail, "gmail_credentials", lambda session: GmailCredentials("me@gmail.com", "pw"))
    summary = await sync(session)

    assert summary.failures == [("Gmail", "Gmail rejected the address or App Password")]
    assert session.exec(select(MailSyncState)).all() == []


async def test_one_mailbox_failing_does_not_stop_the_other(session, fake):
    fake.put("INBOX", 1, _msg("a", "Inbox mail"))
    fake.fail_select.add("[Gmail]/Spam")
    summary = await sync(session)

    assert summary.new_items == 1
    assert summary.failures == [("Gmail [Gmail]/Spam", "Couldn't reach imap.gmail.com")]
    assert session.get(MailSyncState, "INBOX") is not None
    assert session.get(MailSyncState, "[Gmail]/Spam") is None


async def test_malformed_message_is_skipped_and_not_retried(session, fake):
    fake.put("INBOX", 1, b"Subject: no sender\r\n\r\nbody")
    fake.put("INBOX", 2, _msg("b", "Fine"))
    summary = await sync(session)

    assert summary.new_items == 1
    assert len(summary.failures) == 1 and "Skipped message 1" in summary.failures[0][1]
    state = session.get(MailSyncState, "INBOX")
    assert state is not None and state.last_uid == 2


async def test_does_nothing_when_gmail_is_not_configured(session, monkeypatch):
    monkeypatch.setattr(mail, "gmail_credentials", lambda session: None)

    def must_not_connect(*a, **k):
        raise AssertionError("should not connect without credentials")

    monkeypatch.setattr(imap_gmail, "connect", must_not_connect)
    summary = await sync(session)
    assert summary.new_items == 0 and summary.failures == []
