from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, IdMixin, TimestampMixin


class CannedReply(IdMixin, TimestampMixin, Base):
    """A ready-made answer that staff can put into the reply box."""

    __tablename__ = "canned_replies"

    title: Mapped[str] = mapped_column(String(100), unique=True)
    body: Mapped[str] = mapped_column(Text)
