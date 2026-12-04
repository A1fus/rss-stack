from datetime import UTC, datetime

import pytest

from app.ingest.email_parse import parse_message
from tests.conftest import fixture_bytes


def test_newsletter_groups_by_list_id_and_prefers_html():
    p = parse_message(fixture_bytes("newsletter.eml"))
    assert p.sender_key == "digest.news.example.com"
    assert p.sender_name == "Weekly Digest"
    assert p.sender_address == "digest@news.example.com"
    assert p.item.external_id == "issue-12@news.example.com"
    assert p.item.title == "Issue 12: Things we learned"
    assert p.item.author == "Weekly Digest"
    assert p.item.published_at == datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
    assert "<h1>Issue 12</h1>" in p.item.content_html
    assert "Plain text version" not in p.item.content_html
    assert p.list_unsubscribe == "<https://news.example.com/unsub?u=1>"


def test_plain_text_is_escaped_and_falls_back_to_address():
    p = parse_message(fixture_bytes("plain.eml"))
    assert p.sender_key == "alice@example.org"
    assert p.item.content_html == "<pre>Are you free &lt;today&gt; &amp; tomorrow?</pre>"
    assert p.list_unsubscribe is None
    # No Message-ID, so the external id is a hash. It must be stable across re-parses.
    assert p.item.external_id.startswith("sha1:")
    assert parse_message(fixture_bytes("plain.eml")).item.external_id == p.item.external_id


def test_missing_subject_gets_placeholder_title():
    p = parse_message(b"From: a@example.com\r\n\r\nbody")
    assert p.item.title == "(no subject)"


def test_message_without_sender_is_rejected():
    with pytest.raises(ValueError):
        parse_message(b"Subject: nobody\r\n\r\nbody")
