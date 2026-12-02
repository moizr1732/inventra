from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import InventoryTransaction
from app.schemas import InventoryTransactionResponse

router = APIRouter(prefix="/transactions", tags=["Transaction History"])


@router.get("", response_model=list[InventoryTransactionResponse])
def get_inventory_transactions(
    item_code: str | None = Query(default=None, max_length=100),
    po_number: str | None = Query(default=None, max_length=100),
    transaction_type: str | None = Query(default=None, max_length=100),
    start_date: date | None = None,
    end_date: date | None = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    if start_date and end_date and start_date > end_date:
        raise HTTPException(
            status_code=422,
            detail="Start date cannot be after end date.",
        )

    statement = select(InventoryTransaction)

    if item_code:
        statement = statement.where(
            func.lower(InventoryTransaction.item_code) == item_code.strip().lower()
        )

    if po_number:
        statement = statement.where(
            func.lower(InventoryTransaction.po_number) == po_number.strip().lower()
        )

    if transaction_type:
        statement = statement.where(
            func.lower(InventoryTransaction.transaction_type)
            == transaction_type.strip().lower()
        )

    if start_date:
        statement = statement.where(
            InventoryTransaction.transaction_date >= start_date
        )

    if end_date:
        statement = statement.where(
            InventoryTransaction.transaction_date <= end_date
        )

    statement = (
        statement
        .order_by(
            InventoryTransaction.transaction_date.desc(),
            InventoryTransaction.id.desc(),
        )
        .offset(skip)
        .limit(limit)
    )

    return db.scalars(statement).all()
