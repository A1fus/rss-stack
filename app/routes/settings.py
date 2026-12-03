from typing import Literal

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlmodel import Session

from app.db import get_session
from app.services.app_settings import (
    DEFAULT_VIEW,
    NEW_FEEDS_START_READ,
    get_bool,
    get_default_view,
    set_bool,
    set_str,
)
from app.web import templates

router = APIRouter()


@router.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request, saved: bool = False, session: Session = Depends(get_session)):
    ctx = {
        "saved": saved,
        "new_feeds_start_read": get_bool(session, NEW_FEEDS_START_READ),
        "default_view": get_default_view(session),
    }
    return templates.TemplateResponse(request, "settings.html", ctx)


@router.post("/settings")
def save_settings(
    new_feeds_start_read: bool = Form(False),
    default_view: Literal["unread", "all"] = Form("unread"),
    session: Session = Depends(get_session),
):
    set_bool(session, NEW_FEEDS_START_READ, new_feeds_start_read)
    set_str(session, DEFAULT_VIEW, default_view)
    return RedirectResponse("/settings?saved=1", status_code=303)
