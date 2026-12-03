from datetime import UTC, datetime

import pytest

from app.ingest.rss import FeedError, parse_feed
from tests.conftest import fixture_bytes


def test_rss2():
    r = parse_feed(fixture_bytes("rss2.xml"), "https://example.com/feed")
    assert r.title == "Example Blog"
    assert r.site_url == "https://example.com/"
    second, first = r.items
    assert second.external_id == "https://example.com/?p=2"
    assert second.published_at == datetime(2025, 12, 2, 9, 0, tzinfo=UTC)  # +0100 -> UTC
    assert "Hello" in second.content_html
    # No guid: falls back to link
    assert first.external_id == "https://example.com/first"


def test_atom_prefers_full_content_and_resolves_links():
    r = parse_feed(fixture_bytes("atom.xml"), "https://atom.example/feed.xml")
    (e,) = r.items
    assert r.title == "Atom Site"
    assert e.external_id == "urn:uuid:entry-1"
    assert e.author == "Sam"
    assert e.url == "https://atom.example/posts/1"
    assert "Full" in e.content_html
    assert 'href="https://atom.example/rel"' in e.content_html


def test_json_feed():
    r = parse_feed(fixture_bytes("feed.json"))
    (e,) = r.items
    assert r.title == "JSON Site"
    assert e.title == "JSON one"
    assert e.author == "Kim"
    assert e.published_at == datetime(2025, 12, 2, 13, 30, tzinfo=UTC)
    assert e.content_html == "<p>Text &lt;body&gt;</p>"


def test_garbage_raises():
    with pytest.raises(FeedError):
        parse_feed(b"this is not a feed at all")
