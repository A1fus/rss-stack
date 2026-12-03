"""Read and write app preferences stored in the AppSetting table."""

from sqlmodel import Session

from app.models import AppSetting

# When True, the items a feed has on its first successful fetch are stored as read.
NEW_FEEDS_START_READ = "new_feeds_start_read"
# Which list view opens on app launch and feed launch: "unread" or "all".
DEFAULT_VIEW = "default_view"
VIEWS = ("unread", "all")
BASELINE_VIEW = "unread"


def get_str(session: Session, key: str, default: str) -> str:
    row = session.get(AppSetting, key)
    return default if row is None else row.value


def set_str(session: Session, key: str, value: str) -> None:
    row = session.get(AppSetting, key) or AppSetting(key=key)
    row.value = value
    session.add(row)
    session.commit()


def get_bool(session: Session, key: str, default: bool = False) -> bool:
    return get_str(session, key, "1" if default else "0") == "1"


def set_bool(session: Session, key: str, value: bool) -> None:
    set_str(session, key, "1" if value else "0")


def get_default_view(session: Session) -> str:
    value = get_str(session, DEFAULT_VIEW, BASELINE_VIEW)
    return value if value in VIEWS else BASELINE_VIEW
