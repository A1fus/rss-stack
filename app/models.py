from datetime import UTC, datetime
from enum import Enum

from sqlalchemy import UniqueConstraint
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(UTC)


class SourceKind(str, Enum):
    rss = "rss"
    email = "email"


class SourceStatus(str, Enum):
    active = "active"
    pending = "pending"  # e.g. a new email sender awaiting approval (milestone 2)
    muted = "muted"


class Source(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    kind: SourceKind = SourceKind.rss
    title: str = ""
    status: SourceStatus = SourceStatus.active

    # RSS
    feed_url: str | None = Field(default=None, unique=True)
    site_url: str | None = None
    etag: str | None = None
    last_modified: str | None = None

    # Email (milestone 2)
    sender_key: str | None = Field(default=None, unique=True)
    list_unsubscribe: str | None = None

    last_fetched_at: datetime | None = None
    last_error: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


class AppSetting(SQLModel, table=True):
    """Single-user app preferences as key/value strings (see services/app_settings.py)."""

    key: str = Field(primary_key=True)
    value: str = ""


class MailSyncState(SQLModel, table=True):
    """Where the last sync of a mailbox got to. Only UIDs above last_uid are fetched next time."""

    mailbox: str = Field(primary_key=True)
    uidvalidity: int
    last_uid: int = 0


class Item(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("source_id", "external_id"),)

    id: int | None = Field(default=None, primary_key=True)
    source_id: int = Field(foreign_key="source.id", index=True)
    external_id: str
    title: str = ""
    author: str | None = None
    url: str | None = None
    published_at: datetime = Field(default_factory=utcnow, index=True)
    content_html: str = ""
    summary: str = ""
    is_read: bool = Field(default=False, index=True)
    is_starred: bool = False
    fetched_at: datetime = Field(default_factory=utcnow)
