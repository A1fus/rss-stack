"""Gmail credentials. The App Password lives in the OS keychain; the address in AppSetting.

Each value falls back to a READER_GMAIL_* environment variable (or .env) when it is not set in the app.
"""

from dataclasses import dataclass

import keyring
from keyring.errors import KeyringError
from sqlmodel import Session

from app.config import settings
from app.models import AppSetting

KEYRING_SERVICE = "rss-stack"
KEYRING_USERNAME = "gmail-app-password"
GMAIL_ADDRESS_KEY = "gmail_address"


@dataclass
class GmailCredentials:
    address: str
    password: str


def stored_address(session: Session) -> str | None:
    row = session.get(AppSetting, GMAIL_ADDRESS_KEY)
    if row and row.value:
        return row.value
    return settings.gmail_address


def address_source(session: Session) -> str | None:
    """Where the address comes from, for display: 'app' or 'env', or None if unset."""
    row = session.get(AppSetting, GMAIL_ADDRESS_KEY)
    if row and row.value:
        return "app"
    return "env" if settings.gmail_address else None


def stored_password() -> str | None:
    try:
        value = keyring.get_password(KEYRING_SERVICE, KEYRING_USERNAME)
    except KeyringError:
        value = None
    if value:
        return value
    return settings.gmail_app_password.get_secret_value() if settings.gmail_app_password else None


def password_source() -> str | None:
    """'keychain' or 'env' if a password is available, otherwise None."""
    try:
        if keyring.get_password(KEYRING_SERVICE, KEYRING_USERNAME):
            return "keychain"
    except KeyringError:
        pass
    return "env" if settings.gmail_app_password else None


def gmail_credentials(session: Session) -> GmailCredentials | None:
    address = stored_address(session)
    password = stored_password()
    if not address or not password:
        return None
    return GmailCredentials(address=address, password=password)


def save_gmail(session: Session, address: str, password: str) -> None:
    """Save the address in the database. Save the password in the keychain if one was given.

    An empty password keeps the one already stored. Raises KeyringError if the keychain is unavailable.
    """
    # Keychain first: if it fails, nothing is saved and the user can retry cleanly.
    if password:
        keyring.set_password(KEYRING_SERVICE, KEYRING_USERNAME, password)
    row = session.get(AppSetting, GMAIL_ADDRESS_KEY) or AppSetting(key=GMAIL_ADDRESS_KEY)
    row.value = address
    session.add(row)
    session.commit()
