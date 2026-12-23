import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint, DateTime, ForeignKey, Index, String, Text, UniqueConstraint, func, text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, query_expression, relationship

from app.models.base import Base, IdMixin, TimestampMixin
from app.models.inbox import Inbox
from app.models.user import User


class Visitor(IdMixin, Base):
    """An anonymous website visitor, identified by a signed session token."""

    __tablename__ = "visitors"

    inbox_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("inboxes.id", ondelete="CASCADE"), index=True)
    user_agent: Mapped[str] = mapped_column(String(300), default="")
    page_url: Mapped[str] = mapped_column(String(1000), default="")
    ip: Mapped[str] = mapped_column(String(45), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Conversation(IdMixin, TimestampMixin, Base):
    __tablename__ = "conversations"
    __table_args__ = (
        CheckConstraint("status IN ('open', 'pending', 'resolved')", name="status"),
        # A visitor has at most one conversation that is not resolved.
        Index("uq_conversations_active_visitor", "visitor_id", unique=True,
              postgresql_where=text("status <> 'resolved'")),
        # Open-chat counts per agent.
        Index("ix_conversations_open_by_assignee", "assignee_id",
              postgresql_where=text("status = 'open'")),
        # The waiting queue, oldest first.
        Index("ix_conversations_queue", "created_at",
              postgresql_where=text("status = 'open' AND assignee_id IS NULL")),
        # Conversation lists, newest activity first.
        Index("ix_conversations_inbox_activity", "inbox_id", "last_activity_at"),
        Index("ix_conversations_activity", "last_activity_at"),
        Index("ix_conversations_assignee_activity", "assignee_id", "last_activity_at"),
        Index("ix_conversations_visitor_id", "visitor_id"),
    )

    inbox_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("inboxes.id", ondelete="CASCADE"))
    visitor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("visitors.id", ondelete="CASCADE"))
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(10), default="open")
    # Snapshot of the answers: [{"label", "type", "value"}]. Later form edits do not change it.
    prechat_answers: Mapped[list[dict]] = mapped_column(JSONB, default=list)
    visitor_name: Mapped[str] = mapped_column(String(100), default="Visitor")
    visitor_email: Mapped[str | None] = mapped_column(String(254))

    last_seq: Mapped[int] = mapped_column(default=0)
    last_message_preview: Mapped[str] = mapped_column(String(120), default="")
    last_activity_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    unread_visitor: Mapped[int] = mapped_column(default=0)
    # Who replied last, to record when a different staff member starts replying.
    last_replier_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    # Number of times resolved; each resolution sends at most one transcript.
    resolution_no: Mapped[int] = mapped_column(default=0)

    # Not a column. services/reads.py counts it for the staff member who asks.
    unread_staff: Mapped[int] = query_expression()

    inbox: Mapped[Inbox] = relationship()
    visitor: Mapped[Visitor] = relationship()
    assignee: Mapped[User | None] = relationship(foreign_keys=[assignee_id])


class ConversationRead(Base):
    """How far one staff member has read one conversation. No row means nothing was read."""

    __tablename__ = "conversation_reads"

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    read_seq: Mapped[int]


class Message(IdMixin, Base):
    """One timeline row: a chat message, an internal note or a staff-only event."""

    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint("kind IN ('message', 'note', 'event')", name="kind"),
        CheckConstraint("sender_type IN ('visitor', 'staff', 'system')", name="sender_type"),
        UniqueConstraint("conversation_id", "seq"),
        # Stops a retried send from being stored twice.
        UniqueConstraint("conversation_id", "sender_type", "client_id"),
    )

    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"))
    seq: Mapped[int]
    kind: Mapped[str] = mapped_column(String(10))
    sender_type: Mapped[str] = mapped_column(String(10))
    sender_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    # Copied so the timeline still reads correctly after an agent is deleted.
    sender_name: Mapped[str] = mapped_column(String(100), default="")
    event_type: Mapped[str | None] = mapped_column(String(20))
    body: Mapped[str] = mapped_column(Text)
    client_id: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())

    # Tells SQLAlchemy to insert a new conversation before its first message.
    conversation: Mapped[Conversation] = relationship()


class Transcript(IdMixin, Base):
    """Outbox row for one transcript email."""

    __tablename__ = "transcripts"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'sent', 'failed')", name="status"),
        UniqueConstraint("conversation_id", "resolution_no"),
        Index("ix_transcripts_pending", "queued_at", postgresql_where=text("status = 'pending'")),
    )

    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"))
    resolution_no: Mapped[int]
    up_to_seq: Mapped[int]
    to_email: Mapped[str] = mapped_column(String(254))
    status: Mapped[str] = mapped_column(String(10), default="pending")
    attempts: Mapped[int] = mapped_column(default=0)
    last_error: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # When the job was last handed to Celery; the sweep queues it again if this gets old.
    queued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
