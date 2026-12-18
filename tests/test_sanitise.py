from app.ingest.sanitise import html_to_text, sanitise_email_html, sanitise_html

NEWSLETTER = (
    "<html><head><style>.lead { color: red }</style></head><body>"
    '<table width="600" bgcolor="#eeeeee" style="margin: 0 auto" class="lead">'
    '<tr><td valign="top" onclick="steal()">Hello<script>alert(1)</script></td></tr></table>'
    '<img src="https://example.com/a.png" onerror="steal()">'
    '<a href="javascript:steal()">bad</a><a href="https://example.com">good</a>'
    "</body></html>"
)


def test_email_sanitiser_keeps_layout_and_styles():
    out = sanitise_email_html(NEWSLETTER)
    assert "<style>.lead { color: red }</style>" in out
    for kept in ['width="600"', 'bgcolor="#eeeeee"', 'style="margin: 0 auto"', 'class="lead"', 'valign="top"']:
        assert kept in out


def test_email_sanitiser_strips_scripts_handlers_and_bad_links():
    out = sanitise_email_html(NEWSLETTER)
    assert "<script" not in out and "alert(1)" not in out
    assert "onclick" not in out and "onerror" not in out
    assert "javascript:" not in out
    assert 'href="https://example.com"' in out and 'target="_blank"' in out


def test_feed_sanitiser_still_drops_styles():
    out = sanitise_html(NEWSLETTER)
    assert "<style" not in out and "style=" not in out and "class=" not in out


def test_summary_ignores_style_blocks():
    assert html_to_text(sanitise_email_html(NEWSLETTER)) == "Hello bad good"
