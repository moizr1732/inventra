
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class InventoryTransactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int

    transaction_type: str
    sale_order: str | None
    po_number: str | None

    item_code: str
    description: str | None

    job: str | None
    lot_number: str | None
    locator: str | None
    to_locator: str | None

    transaction_date: date
    transaction_quantity: Decimal
    uom: str

    org_from: str | None
    sub_inventory_from: str | None
    org_to: str | None
    sub_inventory: str | None
    request_no: str | None

    rate: Decimal | None
    valuation: Decimal | None

    requested_by: str | None
    created_by: str | None
    issued_by: str | None
    created_on: date | None

    department: str | None
    gate_pass: str | None
    item_category: str | None
    machine_new_tag_number: str | None
    comments: str | None

    imported_at: datetime
