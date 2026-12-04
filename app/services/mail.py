"""Gmail intake: fetch new mail, group it by sender, and store it.

New senders are created as `pending` and their mail is stored but hidden until approved.
Muted senders keep storing mail, hidden, so unmuting shows the history again.
"""

import asyncio
from collections import defaultdict

from sqlmodel import Session, select

from app.config import settings
from app.ingest import imap_gmail
from app.ingest.email_parse import ParsedEmail, parse_message
from app.models import MailSyncState, Source, SourceKind, SourceStatus
from app.services.credentials import gmail_credentials
from app.services.refresh import RefreshSummary, store_items

SOURCE_NAME = "Gmail"


def _fetch_all(
    address: str, password: str, known: dict[str, tuple[int | None, int]]
) -> list[tuple[str, imap_gmail.MailboxResult | None, Exception | None]]:
    """Runs in a worker thread. Raises if the login fails. Per-mailbox errors are returned."""
    client = imap_gmail.connect(address, password, settings.fetch_timeout)
    results: list[tuple[str, imap_gmail.MailboxResult | None, Exception | None]] = []
    try:
        for mailbox in imap_gmail.MAILBOXES:
            uidvalidity, last_uid = known.get(mailbox, (None, 0))
            try:
                result = imap_gmail.fetch_mailbox(
                    client, mailbox, uidvalidity, last_uid, settings.mail_backfill_since
                )
                results.append((mailbox, result, None))
            except Exception as exc:  # noqa: BLE001 - one mailbox failing must not stop the other
                results.append((mailbox, None, exc))
    finally:
        try:
            client.logout()
        except Exception:  # noqa: BLE001 - the connection may already be gone
            pass
    return results


async def refresh_mail(session: Session, summary: RefreshSummary) -> None:
    """Sync Gmail into the database and add the outcome to `summary`. Does nothing if not configured."""
    creds = gmail_credentials(session)
    if creds is None:
        return

    states = {s.mailbox: s for s in session.exec(select(MailSyncState)).all()}
    known: dict[str, tuple[int | None, int]] = {}
    for m in imap_gmail.MAILBOXES:
        state = states.get(m)
        known[m] = (state.uidvalidity, state.last_uid) if state else (None, 0)
    try:
        results = await asyncio.to_thread(_fetch_all, creds.address, creds.password, known)
    except Exception as exc:  # noqa: BLE001 - reported to the user, not fatal
        summary.failures.append((SOURCE_NAME, imap_gmail.describe_error(exc)))
        return

    for mailbox, result, error in results:
        if error is not None:
            summary.failures.append((f"{SOURCE_NAME} {mailbox}", imap_gmail.describe_error(error)))
            continue
        assert result is not None, "a mailbox fetch must produce either a result or an error"
        _store_mailbox(session, summary, result)


def _store_mailbox(session: Session, summary: RefreshSummary, result: imap_gmail.MailboxResult) -> None:
    by_sender: dict[str, list[ParsedEmail]] = defaultdict(list)
    for uid, raw in result.messages:
        try:
            parsed = parse_message(raw)
        except Exception as exc:  # noqa: BLE001 - a malformed message must not block the rest
            summary.failures.append((f"{SOURCE_NAME} {result.mailbox}", f"Skipped message {uid}: {exc}"))
            continue
        by_sender[parsed.sender_key].append(parsed)

    for key, parsed_list in by_sender.items():
        source, created = _get_or_create_sender(session, key, parsed_list[0])
        if created:
            summary.new_senders += 1
        _remember_unsubscribe(source, parsed_list)
        added = store_items(session, source, [p.item for p in parsed_list])
        if source.status != SourceStatus.muted:
            summary.new_items += added
        session.add(source)

    # Advance only after this mailbox's messages are stored. A message that failed to parse is
    # reported above and not retried, so it cannot block the mailbox forever.
    state = session.get(MailSyncState, result.mailbox) or MailSyncState(
        mailbox=result.mailbox, uidvalidity=result.uidvalidity
    )
    state.uidvalidity = result.uidvalidity
    state.last_uid = result.last_uid
    session.add(state)
    session.commit()


def _get_or_create_sender(session: Session, key: str, first: ParsedEmail) -> tuple[Source, bool]:
    source = session.exec(select(Source).where(Source.sender_key == key)).first()
    if source:
        return source, False
    source = Source(
        kind=SourceKind.email,
        sender_key=key,
        title=first.sender_name or first.sender_address or key,
        status=SourceStatus.pending,
    )
    session.add(source)
    session.flush()  # the id is needed to store items
    return source, True


def _remember_unsubscribe(source: Source, parsed_list: list[ParsedEmail]) -> None:
    if source.list_unsubscribe:
        return
    source.list_unsubscribe = next((p.list_unsubscribe for p in parsed_list if p.list_unsubscribe), None)
