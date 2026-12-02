
from datetime import date
from decimal import Decimal

import pytest

from app.database.session import SessionLocal
from app.models.inventory_transaction import InventoryTransaction


@pytest.fixture()
def transaction_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture()
def sample_transactions(transaction_db):
    records = [
        InventoryTransaction(
            source_file="test_transactions.xlsx",
            source_sheet="Transactions",
            source_row_number=1,
            item_code="ITM-001",
            description="Cotton Fabric",
            transaction_type="Issue",
            transaction_date=date(2025, 1, 10),
            transaction_quantity=Decimal("-10"),
            uom="KG",
            po_number="PO-1001",
            valuation=Decimal("-100"),
        ),
        InventoryTransaction(
            source_file="test_transactions.xlsx",
            source_sheet="Transactions",
            source_row_number=2,
            item_code="ITM-001",
            description="Cotton Fabric",
            transaction_type="Issue",
            transaction_date=date(2025, 1, 20),
            transaction_quantity=Decimal("-5"),
            uom="KG",
            po_number="PO-1001",
            valuation=Decimal("-50"),
        ),
        InventoryTransaction(
            source_file="test_transactions.xlsx",
            source_sheet="Transactions",
            source_row_number=3,
            item_code="ITM-002",
            description="Denim Fabric",
            transaction_type="Receipt",
            transaction_date=date(2025, 2, 5),
            transaction_quantity=Decimal("20"),
            uom="M",
            po_number="PO-2001",
            valuation=Decimal("200"),
        ),
    ]

    transaction_db.add_all(records)
    transaction_db.commit()


def test_list_transactions(client, sample_transactions):
    response = client.get("/transactions")

    assert response.status_code == 200, response.text
    records = response.json()

    assert len(records) == 3
    assert records[0]["item_code"] == "ITM-002"
    assert records[0]["transaction_quantity"] == "20.000"


def test_filter_transactions_by_item_code(client, sample_transactions):
    response = client.get("/transactions", params={"item_code": "itm-001"})

    assert response.status_code == 200
    records = response.json()

    assert len(records) == 2
    assert all(record["item_code"] == "ITM-001" for record in records)


def test_filter_transactions_by_purchase_order(client, sample_transactions):
    response = client.get("/transactions", params={"po_number": "PO-1001"})

    assert response.status_code == 200
    records = response.json()

    assert len(records) == 2
    assert all(record["po_number"] == "PO-1001" for record in records)


def test_filter_transactions_by_type(client, sample_transactions):
    response = client.get(
        "/transactions",
        params={"transaction_type": "issue"},
    )

    assert response.status_code == 200
    records = response.json()

    assert len(records) == 2
    assert all(record["transaction_type"] == "Issue" for record in records)


def test_filter_transactions_by_date_range(client, sample_transactions):
    response = client.get(
        "/transactions",
        params={
            "start_date": "2025-01-01",
            "end_date": "2025-01-31",
        },
    )

    assert response.status_code == 200
    records = response.json()

    assert len(records) == 2
    assert all(record["item_code"] == "ITM-001" for record in records)


def test_transaction_pagination(client, sample_transactions):
    response = client.get(
        "/transactions",
        params={"skip": 1, "limit": 1},
    )

    assert response.status_code == 200
    records = response.json()

    assert len(records) == 1
    assert records[0]["item_code"] == "ITM-001"


def test_invalid_date_range_is_rejected(client, sample_transactions):
    response = client.get(
        "/transactions",
        params={
            "start_date": "2025-02-01",
            "end_date": "2025-01-01",
        },
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "Start date cannot be after end date."


def test_transaction_endpoint_is_read_only(client, sample_transactions):
    before = client.get("/transactions").json()

    assert client.post("/transactions", json={}).status_code == 405
    assert client.patch("/transactions", json={}).status_code == 405
    assert client.delete("/transactions").status_code == 405

    after = client.get("/transactions").json()

    assert after == before
