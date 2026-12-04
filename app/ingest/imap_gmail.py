"""Gmail IMAP intake: log in and fetch raw messages that are newer than the last sync.

This module does blocking network I/O. Call it from a worker thread, never from the event loop.
"""

from dataclasses import dataclass, field
from datetime import date

from imapclient import IMAPClient
from imapclient.exceptions import IMAPClientError, LoginError

GMAIL_HOST = "imap.gmail.com"
# Gmail's spam folder is included because newsletters sometimes land there.
MAILBOXES = ("INBOX", "[Gmail]/Spam")
FETCH_BATCH = 200


@dataclass
class MailboxResult:
    mailbox: str
    uidvalidity: int
    last_uid: int  # highest UID now seen; unchanged when there is nothing new
    messages: list[tuple[int, bytes]] = field(default_factory=list)  # (uid, raw RFC 822)


def connect(address: str, password: str, timeout: float) -> IMAPClient:
    client = IMAPClient(GMAIL_HOST, ssl=True, timeout=timeout)
    try:
        client.login(address, password)
    except Exception:
        client.shutdown()
        raise
    return client


def test_login(address: str, password: str, timeout: float) -> None:
    """Log in and open INBOX read-only. Raises on failure."""
    client = connect(address, password, timeout)
    try:
        client.select_folder("INBOX", readonly=True)
    finally:
        client.logout()


def fetch_mailbox(
    client: IMAPClient,
    mailbox: str,
    known_uidvalidity: int | None,
    known_last_uid: int,
    backfill_since: date,
) -> MailboxResult:
    """Fetch messages new since the last sync of this mailbox.

    If the stored UIDVALIDITY no longer matches, the UIDs are meaningless, so this falls back to
    a date-bounded backfill. Items already stored are skipped later by external_id.
    """
    info = client.select_folder(mailbox, readonly=True)
    uidvalidity = int(info[b"UIDVALIDITY"])

    if known_uidvalidity == uidvalidity:
        # "N:*" always matches the newest message even when N is past it, so filter explicitly.
        uids = [u for u in client.search(f"UID {known_last_uid + 1}:*") if u > known_last_uid]
    else:
        uids = list(client.search(f"SINCE {_imap_date(backfill_since)}"))

    last_uid = max(uids) if uids else (known_last_uid if known_uidvalidity == uidvalidity else 0)
    messages: list[tuple[int, bytes]] = []
    uids.sort()
    for start in range(0, len(uids), FETCH_BATCH):
        batch = uids[start : start + FETCH_BATCH]
        # BODY.PEEK so fetching does not mark the message as read in Gmail.
        data = client.fetch(batch, [b"BODY.PEEK[]"])
        for uid in batch:
            parts = data.get(uid, {})
            raw = parts.get(b"BODY[]") or parts.get(b"BODY.PEEK[]")
            if isinstance(raw, bytes):
                messages.append((uid, raw))
    return MailboxResult(mailbox, uidvalidity, last_uid, messages)


_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _imap_date(d: date) -> str:
    """IMAP dates always use English month names, whatever the system locale."""
    return f"{d.day}-{_MONTHS[d.month - 1]}-{d.year}"


def describe_error(exc: Exception) -> str:
    if isinstance(exc, LoginError):
        return "Gmail rejected the address or App Password"
    if isinstance(exc, (OSError, TimeoutError, IMAPClientError)):
        return f"Couldn't reach {GMAIL_HOST}"
    return str(exc)[:500] or exc.__class__.__name__
