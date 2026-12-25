"""Application settings. Every value can be set through an environment variable."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings

SECRETS_DIR = Path("/run/app-secrets")


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://livechat:livechat@postgres:5432/livechat"
    redis_url: str = "redis://redis:6379/0"
    event_channel: str = "livechat:events"
    celery_broker_url: str = "redis://redis:6379/1"
    # Per process. PostgreSQL allows 200: 2 instances x 2 processes x 15 = 60.
    db_pool_size: int = 15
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
    sessions_per_minute_per_ip: int = 3000
    messages_per_10s_per_visitor: int = 20

    smtp_host: str = "mailpit"
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "support@example.com"
    transcript_max_attempts: int = 6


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
