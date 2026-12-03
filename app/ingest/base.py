"""Source-agnostic types. Every ingestor (RSS now, email in milestone 2) produces these."""

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class NormalisedItem:
    external_id: str
    title: str
    published_at: datetime  # tz-aware UTC
    content_html: str = ""
    author: str | None = None
    url: str | None = None


@dataclass
class FetchResult:
    items: list[NormalisedItem] = field(default_factory=list)
    title: str | None = None
    site_url: str | None = None
    etag: str | None = None
    last_modified: str | None = None
    not_modified: bool = False
