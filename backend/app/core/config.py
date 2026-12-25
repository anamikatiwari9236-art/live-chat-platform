"""Application settings. Every value can be set through an environment variable."""
import re
from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings

SECRETS_DIR = Path("/run/app-secrets")


class Settings(BaseSettings):
    # Neon hands out two addresses. The direct one keeps prepared statements; we have our own pool.
    database_url: str = Field("postgresql+psycopg://livechat:livechat@postgres:5432/livechat",
                              validation_alias=AliasChoices("DATABASE_URL_UNPOOLED", "DATABASE_URL"))
    redis_url: str = "redis://redis:6379/0"
    event_channel: str = "livechat:events"
    celery_broker_url: str = "redis://redis:6379/1"
    celery_task_always_eager: bool = False  # True: no Celery worker, the backend sends transcripts itself
    # Per process. PostgreSQL allows 200: 2 instances x 2 processes x 15 = 60.
    db_pool_size: int = 15
    db_pool_recycle: int = 1800  # seconds; a hosted database may close idle connections earlier
    instance_name: str = "backend"
    log_level: str = "INFO"  # DEBUG also shows the way of every message through the system

    # Left empty, these are generated once by app.bootstrap and kept in a Docker volume.
    jwt_secret: str = ""
    visitor_token_secret: str = ""
    access_token_minutes: int = 480
    visitor_token_days: int = 30

    admin_email: str = "admin@example.com"
    admin_password: str = "ChangeMe-Admin-1"
    admin_name: str = "Admin"

    public_api_url: str = "http://localhost:8088"
    public_widget_url: str = "http://localhost:8088"
    demo_widget_key: str = "demo-widget-key"
    demo_origins: str = "http://localhost:8092,http://127.0.0.1:8092"

    default_max_open_chats: int = 500
    max_message_length: int = 4000
    agent_offline_after_seconds: int = 60

    login_per_minute_per_ip: int = 100
    login_max_failures: int = 5
    login_lock_seconds: int = 300
    password_reset_minutes: int = 30  # how long the link in the email works
    password_emails_per_hour: int = 5  # for one address
    sessions_per_minute_per_ip: int = 1500
    messages_per_10s_per_visitor: int = 20

    smtp_host: str = "mailpit"  # empty: no transcript emails
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "support@example.com"
    transcript_max_attempts: int = 6

    @field_validator("database_url")
    @classmethod
    def _use_psycopg(cls, url: str) -> str:
        """Hosting providers hand out addresses that start with postgres:// or postgresql://."""
        return re.sub(r"^postgres(ql)?://", "postgresql+psycopg://", url)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    for name in ("jwt_secret", "visitor_token_secret"):
        if not getattr(settings, name):
            path = SECRETS_DIR / name
            if not path.exists():
                raise RuntimeError(f"{name.upper()} is not set and {path} does not exist")
            setattr(settings, name, path.read_text().strip())
    return settings
