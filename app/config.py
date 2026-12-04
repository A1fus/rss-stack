from datetime import date, timedelta
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """App settings. Override with READER_* env vars or a .env file."""

    model_config = SettingsConfigDict(env_file=".env", env_prefix="READER_", extra="ignore")

    data_dir: Path = Path("data")
    database_url: str | None = None
    fetch_concurrency: int = 8
    fetch_timeout: float = 20.0
    user_agent: str = "rss-stack/0.1 (personal feed reader)"
    page_size: int = 50
    # Gmail intake. The App Password normally lives in the macOS Keychain; these are a fallback.
    gmail_address: str | None = None
    gmail_app_password: SecretStr | None = None
    # How far back the first sync of a mailbox looks. Later syncs only fetch new messages.
    mail_backfill_days: int = 30

    @property
    def mail_backfill_since(self) -> date:
        return date.today() - timedelta(days=self.mail_backfill_days)

    @property
    def db_url(self) -> str:
        return self.database_url or f"sqlite:///{self.data_dir / 'reader.db'}"


settings = Settings()
