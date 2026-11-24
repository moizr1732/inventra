"""assistant conversation: items listed in the last answer

Adds assistant_conversations.context_item_ids, a comma-separated list of the
item IDs shown in the most recent answer, in order. It lets follow-ups such as
"the second one" refer to that list. It stores IDs only; facts are always read
live from PostgreSQL.

Idempotent: skipped if the column already exists.

Revision ID: d5a9e3f1b2c4
Revises: c4f1a7e9d2b3
Create Date: 2026-11-24 12:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d5a9e3f1b2c4"
down_revision: Union[str, Sequence[str], None] = "c4f1a7e9d2b3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _columns(table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    if "context_item_ids" not in _columns("assistant_conversations"):
        op.add_column(
            "assistant_conversations",
            sa.Column("context_item_ids", sa.Text(), nullable=True),
        )


def downgrade() -> None:
    if "context_item_ids" in _columns("assistant_conversations"):
        op.drop_column("assistant_conversations", "context_item_ids")
