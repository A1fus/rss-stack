"""Parse a raw email (RFC 822 / MIME) into a NormalisedItem plus the sender it belongs to."""

import hashlib
import html
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr, parsedate_to_datetime

from app.ingest.base import NormalisedItem
from app.models import utcnow

_ANGLE = re.compile(r"<([^>]+)>")


@dataclass
class ParsedEmail:
    item: NormalisedItem
    sender_key: str  # List-Id when present, otherwise the From address (lowercased)
    sender_name: str  # display name from From, or "" if none
    sender_address: str
    list_unsubscribe: str | None


def parse_message(raw: bytes) -> ParsedEmail:
    msg = BytesParser(policy=policy.default).parsebytes(raw)

    name, address = parseaddr(str(msg.get("From", "")))
    address = address.strip().lower()
    list_id = _list_id(str(msg.get("List-Id", "")))
    sender_key = list_id or address
    if not sender_key:
        raise ValueError("message has no From address or List-Id")

    subject = str(msg.get("Subject", "")).strip()
    message_id = str(msg.get("Message-ID", "")).strip().strip("<>")
    published = _date(str(msg.get("Date", "")))
    body = _body_html(msg)
    external_id = message_id or _hash(published.isoformat(), subject, address)

    list_unsub = str(msg.get("List-Unsubscribe", "")).strip() or None

    return ParsedEmail(
        item=NormalisedItem(
            external_id=external_id,
            title=subject or "(no subject)",
            published_at=published,
            content_html=body,
            author=name.strip() or address or None,
            url=None,
        ),
        sender_key=sender_key,
        sender_name=name.strip(),
        sender_address=address,
        list_unsubscribe=list_unsub,
    )


def _list_id(value: str) -> str:
    """'Weekly Digest <digest.example.com>' -> 'digest.example.com'."""
    value = value.strip()
    if not value:
        return ""
    match = _ANGLE.search(value)
    return (match.group(1) if match else value).strip().lower()


def _body_html(msg) -> str:
    part = msg.get_body(preferencelist=("html", "plain"))
    if part is None:
        return ""
    content = part.get_content()
    if part.get_content_type() == "text/plain":
        return f"<pre>{html.escape(content.rstrip())}</pre>"
    return content


def _date(value: str) -> datetime:
    if value:
        try:
            dt = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            dt = None
        if dt is not None:
            return dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)
    return utcnow()


def _hash(*parts: str) -> str:
    return "sha1:" + hashlib.sha1("\x00".join(parts).encode()).hexdigest()
