"""Read and write app preferences stored in the AppSetting table."""

from sqlmodel import Session

from app.models import AppSetting

# When True, the items a feed has on its first successful fetch are stored as read.
NEW_FEEDS_START_READ = "new_feeds_start_read"


def get_bool(session: Session, key: str, default: bool = False) -> bool:
    row = session.get(AppSetting, key)
    if row is None:
        return default
    return row.value == "1"


def set_bool(session: Session, key: str, value: bool) -> None:
    row = session.get(AppSetting, key) or AppSetting(key=key)
    row.value = "1" if value else "0"
    session.add(row)
    session.commit()
