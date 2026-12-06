
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Date,
    DateTime,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class InventoryTransaction(Base):
    __tablename__ = "inventory_transactions"

    __table_args__ = (
        UniqueConstraint(
            "source_file",
            "source_sheet",
            "source_row_number",
            name="uq_inventory_transaction_source_row",
        ),
        Index(
            "ix_inventory_transaction_item_date",
            "item_code",
            "transaction_date",
        ),
        Index(
            "ix_inventory_transaction_po",
            "po_number",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    # Import tracking: prevents duplicate imports of the same Excel rows.
    source_file: Mapped[str] = mapped_column(String(255), nullable=False)
    source_sheet: Mapped[str] = mapped_column(String(100), nullable=False)
    source_row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    
    # Original Excel row preserved for auditing and traceability.
    raw_source_data: Mapped[dict | None] = mapped_column(
        JSONB,
        nullable=True,
    )
    # Original Excel transaction fields.
    org_from: Mapped[str | None] = mapped_column(String(100))
    sub_inventory_from: Mapped[str | None] = mapped_column(String(150))
    transaction_type: Mapped[str] = mapped_column(String(100), nullable=False)
    sale_order: Mapped[str | None] = mapped_column(String(100))
    po_number: Mapped[str | None] = mapped_column(String(100))
    item_code: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(String(255))
    job: Mapped[str | None] = mapped_column(String(100))
    lot_number: Mapped[str | None] = mapped_column(String(100))
    locator: Mapped[str | None] = mapped_column(String(100))
    to_locator: Mapped[str | None] = mapped_column(String(100))

    transaction_date: Mapped[date] = mapped_column(Date, nullable=False)
    transaction_quantity: Mapped[Decimal] = mapped_column(
        Numeric(14, 3),
        nullable=False,
    )
    uom: Mapped[str] = mapped_column(String(30), nullable=False)

    org_to: Mapped[str | None] = mapped_column(String(100))
    sub_inventory: Mapped[str | None] = mapped_column(String(150))
    request_no: Mapped[str | None] = mapped_column(String(100))

    rate: Mapped[Decimal | None] = mapped_column(Numeric(16, 4))
    valuation: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))

    requested_by: Mapped[str | None] = mapped_column(String(150))
    created_by: Mapped[str | None] = mapped_column(String(150))
    issued_by: Mapped[str | None] = mapped_column(String(150))
    created_on: Mapped[date | None] = mapped_column(Date)

    department: Mapped[str | None] = mapped_column(String(150))
    gate_pass: Mapped[str | None] = mapped_column(String(100))
    item_category: Mapped[str | None] = mapped_column(String(150))
    machine_new_tag_number: Mapped[str | None] = mapped_column(String(150))
    comments: Mapped[str | None] = mapped_column(Text)

    imported_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
