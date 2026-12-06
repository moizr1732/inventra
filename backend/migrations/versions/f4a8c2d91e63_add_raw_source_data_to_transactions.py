"""add raw source data to inventory transactions

Revision ID: f4a8c2d91e63
Revises: 86c7807ca777
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "f4a8c2d91e63"
down_revision = "86c7807ca777"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "inventory_transactions",
        sa.Column(
            "raw_source_data",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column(
        "inventory_transactions",
        "raw_source_data",
    )
