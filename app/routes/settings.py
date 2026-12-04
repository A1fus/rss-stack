import asyncio
from typing import Literal

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from keyring.errors import KeyringError
from sqlmodel import Session

from app.config import settings as app_config
from app.db import get_session
from app.ingest import imap_gmail
from app.services.app_settings import (
    DEFAULT_VIEW,
    NEW_FEEDS_START_READ,
    get_bool,
    get_default_view,
    set_bool,
    set_str,
)
from app.services.credentials import (
    address_source,
    gmail_credentials,
    password_source,
    save_gmail,
    stored_address,
)
from app.web import templates

router = APIRouter()


def _gmail_context(session: Session) -> dict:
    return {
        "gmail_address": stored_address(session) or "",
        "gmail_address_source": address_source(session),
        "gmail_password_source": password_source(),
    }


def _page(request: Request, session: Session, **extra) -> HTMLResponse:
    ctx = {
        "new_feeds_start_read": get_bool(session, NEW_FEEDS_START_READ),
        "default_view": get_default_view(session),
        "saved": None,
        "gmail_message": None,
        "gmail_error": False,
        **_gmail_context(session),
        **extra,
    }
    return templates.TemplateResponse(request, "settings.html", ctx)


@router.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request, saved: str | None = None, session: Session = Depends(get_session)):
    return _page(request, session, saved=saved)


@router.post("/settings")
def save_settings(
    new_feeds_start_read: bool = Form(False),
    default_view: Literal["unread", "all"] = Form("unread"),
    session: Session = Depends(get_session),
):
    set_bool(session, NEW_FEEDS_START_READ, new_feeds_start_read)
    set_str(session, DEFAULT_VIEW, default_view)
    return RedirectResponse("/settings?saved=1", status_code=303)


@router.post("/settings/gmail", response_class=HTMLResponse)
def save_gmail_settings(
    request: Request,
    address: str = Form(""),
    password: str = Form(""),
    session: Session = Depends(get_session),
):
    address = address.strip()
    if "@" not in address:
        return _page(request, session, gmail_message="Enter the full Gmail address.", gmail_error=True)
    try:
        save_gmail(session, address, password.strip())
    except KeyringError:
        return _page(
            request,
            session,
            gmail_message="Couldn't save the App Password to the Keychain. Use READER_GMAIL_APP_PASSWORD instead.",
            gmail_error=True,
        )
    return RedirectResponse("/settings?saved=gmail", status_code=303)


@router.post("/settings/gmail/test", response_class=HTMLResponse)
async def test_gmail(
    request: Request,
    address: str = Form(""),
    password: str = Form(""),
    session: Session = Depends(get_session),
):
    """Check the login. Uses the values in the form if given, otherwise the saved credentials."""
    address = address.strip()
    password = password.strip()
    if address and password:
        creds_address, creds_password = address, password
    else:
        creds = gmail_credentials(session)
        if creds is None:
            return templates.TemplateResponse(
                request,
                "_gmail_test.html",
                {"message": "Save an address and App Password first.", "error": True},
            )
        creds_address, creds_password = creds.address, creds.password

    try:
        await asyncio.to_thread(
            imap_gmail.test_login, creds_address, creds_password, app_config.fetch_timeout
        )
    except Exception as exc:  # noqa: BLE001 - shown to the user
        return templates.TemplateResponse(
            request,
            "_gmail_test.html",
            {"message": imap_gmail.describe_error(exc), "error": True},
        )
    return templates.TemplateResponse(
        request,
        "_gmail_test.html",
        {"message": f"Connected to {creds_address}.", "error": False},
    )
