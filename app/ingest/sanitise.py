"""HTML sanitising for untrusted feed/email content."""

import nh3
from bs4 import BeautifulSoup

_ALLOWED_SCHEMES = {"http", "https", "mailto"}

# Newsletters are laid out with <style> blocks, inline styles and old table attributes. They are
# shown in a sandboxed iframe (see _reader.html), so their CSS can't reach the app and is kept.
_EMAIL_TAGS = nh3.ALLOWED_TAGS | {"style", "font"}
_EMAIL_ATTRIBUTES = {
    **nh3.ALLOWED_ATTRIBUTES,
    "*": {
        "style", "class", "id", "dir", "width", "height", "align", "valign",
        "bgcolor", "border", "cellpadding", "cellspacing", "color",
    },
    "font": {"face", "size"},
}


def sanitise_html(html: str) -> str:
    if not html:
        return ""
    return nh3.clean(
        html,
        url_schemes=_ALLOWED_SCHEMES,
        link_rel="noopener noreferrer nofollow",
        set_tag_attribute_values={"a": {"target": "_blank"}},
    )


def sanitise_email_html(html: str) -> str:
    """Like sanitise_html, but keeps the styling newsletters need. Only render it in a sandbox."""
    if not html:
        return ""
    return nh3.clean(
        html,
        tags=_EMAIL_TAGS,
        clean_content_tags={"script"},
        attributes=_EMAIL_ATTRIBUTES,
        url_schemes=_ALLOWED_SCHEMES,
        link_rel="noopener noreferrer nofollow",
        set_tag_attribute_values={"a": {"target": "_blank"}},
    )


def html_to_text(html: str, limit: int = 280) -> str:
    if not html:
        return ""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["style", "script"]):  # newsletters keep <style> blocks; that's not text
        tag.decompose()
    text = " ".join(soup.get_text(" ").split())
    if len(text) > limit:
        text = text[: limit - 1].rsplit(" ", 1)[0] + "…"
    return text
