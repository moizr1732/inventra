
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    JSON,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class AssistantConversation(Base):
    __tablename__ = "assistant_conversations"

    __table_args__ = (
        Index(
            "ix_assistant_conversations_updated_at",
            "updated_at",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    title: Mapped[str] = mapped_column(
        String(200),
        default="New conversation",
        nullable=False,
    )

    # Inventory item the conversation is currently about. Stores only the ID;
    # all facts about the item are re-read from PostgreSQL on every turn.
    context_item_id: Mapped[int | None] = mapped_column(
        ForeignKey("inventory_items.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Comma-separated IDs of the items listed in the last answer, in order, so that
    # follow-ups such as "the second one" can refer to them. IDs only; never facts.
    context_item_ids: Mapped[str | None] = mapped_column(Text, nullable=True)


    # Transaction filters for follow-ups. Stores filter criteria only,
    # never historical quantities, valuations, or answer results.
    context_transaction_filters: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
    )


    # Watermark: the last user message folded into `summary`.
    summarized_through_id: Mapped[int | None] = mapped_column(
        nullable=True,
    )

    # Rolling summary for long conversations.
    # This stores conversational context, not current business facts.
    summary: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    messages: Mapped[list["AssistantMessage"]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by=lambda: (
            AssistantMessage.created_at,
            AssistantMessage.id,
        ),
        passive_deletes=True,
    )


class AssistantMessage(Base):
    __tablename__ = "assistant_messages"

    __table_args__ = (
        CheckConstraint(
            "role IN ('user', 'assistant')",
            name="ck_assistant_message_role",
        ),
        CheckConstraint(
            "length(trim(content)) > 0",
            name="ck_assistant_message_content_not_empty",
        ),
        Index(
            "ix_assistant_messages_conversation_created",
            "conversation_id",
            "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    conversation_id: Mapped[int] = mapped_column(
        ForeignKey(
            "assistant_conversations.id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    role: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    content: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    intent: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    conversation: Mapped["AssistantConversation"] = relationship(
        back_populates="messages",
    )

