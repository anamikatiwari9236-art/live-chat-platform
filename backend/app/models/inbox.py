import uuid

from sqlalchemy import CheckConstraint, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, IdMixin, TimestampMixin


class Inbox(IdMixin, TimestampMixin, Base):
    """One website, with its widget settings and pre-chat form."""

    __tablename__ = "inboxes"

    name: Mapped[str] = mapped_column(String(100))
    website_url: Mapped[str] = mapped_column(String(500))
    allowed_origins: Mapped[list[str]] = mapped_column(ARRAY(String(300)))
    greeting: Mapped[str] = mapped_column(String(500))
    theme_color: Mapped[str] = mapped_column(String(7))
    auto_assign: Mapped[bool] = mapped_column(default=True)
    is_enabled: Mapped[bool] = mapped_column(default=True)
    widget_key: Mapped[str] = mapped_column(String(64), unique=True)
    prechat_enabled: Mapped[bool] = mapped_column(default=False)

    fields: Mapped[list["PrechatField"]] = relationship(
        order_by="PrechatField.position", cascade="all, delete-orphan"
    )


class InboxAgent(Base):
    """Grants one agent access to one inbox."""

    __tablename__ = "inbox_agents"

    inbox_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("inboxes.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class PrechatField(IdMixin, Base):
    __tablename__ = "prechat_fields"
    __table_args__ = (
        CheckConstraint("type IN ('text', 'email', 'phone', 'dropdown', 'textarea')", name="type"),
    )

    inbox_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("inboxes.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int]
    label: Mapped[str] = mapped_column(String(100))
    type: Mapped[str] = mapped_column(String(10))
    required: Mapped[bool] = mapped_column(default=False)
    options: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
