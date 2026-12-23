from sqlalchemy import BigInteger, CheckConstraint, Sequence, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, IdMixin, TimestampMixin

# Hands out ever-increasing round-robin positions.
assignment_seq = Sequence("assignment_seq", metadata=Base.metadata)


class User(IdMixin, TimestampMixin, Base):
    """A staff member: an admin or an agent."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('admin', 'agent')", name="role"),
        CheckConstraint("availability IN ('online', 'busy', 'offline')", name="availability"),
        CheckConstraint("max_open_chats > 0", name="max_open_chats"),
    )

    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(10))
    is_active: Mapped[bool] = mapped_column(default=True)
    all_inboxes: Mapped[bool] = mapped_column(default=False)
    availability: Mapped[str] = mapped_column(String(10), default="offline")
    max_open_chats: Mapped[int]
    # Raised to invalidate every token issued earlier (password change, deactivation).
    token_version: Mapped[int] = mapped_column(default=0)
    # Position in the round robin: the lowest number was assigned longest ago.
    last_assigned_no: Mapped[int] = mapped_column(BigInteger, default=0)

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"
