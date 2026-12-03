"""HTML sanitising for untrusted feed/email content."""

import nh3
from bs4 import BeautifulSoup

_ALLOWED_SCHEMES = {"http", "https", "mailto"}


def sanitise_html(html: str) -> str:
    if not html:
        return ""
    return nh3.clean(
        html,
        url_schemes=_ALLOWED_SCHEMES,
        link_rel="noopener noreferrer nofollow",
        set_tag_attribute_values={"a": {"target": "_blank"}},
    )


def html_to_text(html: str, limit: int = 280) -> str:
    if not html:
        return ""
    text = " ".join(BeautifulSoup(html, "html.parser").get_text(" ").split())
    if len(text) > limit:
        text = text[: limit - 1].rsplit(" ", 1)[0] + "…"
    return text
