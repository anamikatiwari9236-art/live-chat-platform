"""One-shot start-up job: create secrets, migrate, then seed the first admin and demo inbox.

It is safe to run on every start.
"""
import secrets

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.config import SECRETS_DIR, Settings, get_settings


def create_missing_secrets() -> None:
    configured = Settings()
    for name in ("jwt_secret", "visitor_token_secret"):
        path = SECRETS_DIR / name
        if not getattr(configured, name) and not path.exists():
            path.write_text(secrets.token_urlsafe(48))
            path.chmod(0o600)


def seed() -> None:
    from app.core.security import hash_password
    from app.models import Inbox, PrechatField, User

    s = get_settings()
    with Session(create_engine(s.database_url)) as db:
        if not db.scalar(select(User.id).where(User.role == "admin").limit(1)):
            db.add(User(
                email=s.admin_email.lower(), name=s.admin_name, role="admin", all_inboxes=True,
                password_hash=hash_password(s.admin_password), max_open_chats=s.default_max_open_chats,
            ))
        if not db.scalar(select(Inbox.id).limit(1)):
            origins = [o.strip() for o in s.demo_origins.split(",") if o.strip()]
            db.add(Inbox(
                name="Demo website", website_url=origins[0], allowed_origins=origins,
                greeting="Hi! How can we help?", theme_color="#1f6feb",
                widget_key=s.demo_widget_key, prechat_enabled=True,
                fields=[
                    PrechatField(position=0, label="Name", type="text", required=True, options=[]),
                    PrechatField(position=1, label="Email", type="email", required=True, options=[]),
                ],
            ))
        db.commit()


if __name__ == "__main__":
    create_missing_secrets()
    command.upgrade(Config("alembic.ini"), "head")
    seed()
    print("bootstrap finished")
