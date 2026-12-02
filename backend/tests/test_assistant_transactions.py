from datetime import date
from decimal import Decimal

import pytest

from app.assistant.answers import inventory_transactions_answer
from app.database.session import SessionLocal
from app.models.inventory_transaction import InventoryTransaction


@pytest.fixture()
def transaction_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def add_transaction(
    db,
    row_number,
    item_code,
    transaction_type,
    transaction_date,
    quantity,
    uom,
    po_number,
    valuation,
):
    db.add(InventoryTransaction(
        source_file="test_transactions.xlsx",
        source_sheet="Transactions",
        source_row_number=row_number,
        item_code=item_code,
        description=f"Test item {item_code}",
        transaction_type=transaction_type,
        transaction_date=transaction_date,
        transaction_quantity=Decimal(str(quantity)),
        uom=uom,
        po_number=po_number,
        valuation=Decimal(str(valuation)),
    ))
    db.commit()


@pytest.fixture()
def sample_transactions(transaction_db):
    add_transaction(
        transaction_db, 1, "ITM-001", "Issue",
        date(2025, 1, 10), "-10", "KG", "PO-1001", "-100",
    )
    add_transaction(
        transaction_db, 2, "ITM-001", "Issue",
        date(2025, 1, 20), "-5", "KG", "PO-1001", "-50",
    )
    add_transaction(
        transaction_db, 3, "ITM-002", "Receipt",
        date(2025, 2, 5), "20", "M", "PO-2001", "200",
    )


def test_filters_transactions_by_purchase_order(
    transaction_db, sample_transactions
):
    answer, _ = inventory_transactions_answer(
        transaction_db, "Show transaction history for purchase order PO-1001"
    )

    assert "2" in answer
    assert "ITM-001" in answer
    assert "PO-1001" in answer
    assert "PO-2001" not in answer


def test_filters_transactions_by_date_range(
    transaction_db, sample_transactions
):
    answer, _ = inventory_transactions_answer(
        transaction_db,
        "Show transactions from 2025-01-01 to 2025-01-31",
    )

    assert "2" in answer
    assert "ITM-001" in answer
    assert "ITM-002" not in answer


def test_filters_transactions_by_transaction_type(
    transaction_db, sample_transactions
):
    answer, _ = inventory_transactions_answer(
        transaction_db, "Show Issue transactions"
    )

    assert "2" in answer
    assert "ITM-001" in answer
    assert "ITM-002" not in answer


def test_transaction_quantities_are_grouped_by_uom(
    transaction_db, sample_transactions
):
    answer, _ = inventory_transactions_answer(
        transaction_db,
        "Summarize transaction quantities by unit of measure",
    )

    assert "KG" in answer
    assert "M" in answer
    assert "-15" in answer
    assert "20" in answer


def test_transactions_can_be_summarized_by_item(
    transaction_db, sample_transactions
):
    answer, _ = inventory_transactions_answer(
        transaction_db, "Summarize transaction history by item"
    )

    assert "ITM-001" in answer
    assert "ITM-002" in answer
    assert "-15" in answer
    assert "20" in answer
