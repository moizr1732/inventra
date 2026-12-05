import pytest
from datetime import date
from app.assistant import engine as engine_module
from tests.helpers import count_rows, get_item_row, make_item, seed_continuous
from datetime import date
from decimal import Decimal

from app.database.session import SessionLocal
from app.models import InventoryTransaction

def chat(client, message, conversation_id=None):
    payload = {"message": message}
    if conversation_id is not None:
        payload["conversation_id"] = conversation_id
    response = client.post("/assistant/chat", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture()
def cotton(client):
    """FAB-001 Cotton Fabric: 100 on hand, lead time 5, 10 per day consumed."""
    item = make_item(client, on_hand=100, safety_stock=20, lead_time_days=5)
    seed_continuous(item["id"], 10)
    return item



def seed_transaction(
    item_code,
    description,
    quantity,
    valuation,
    row_number,
):
    db = SessionLocal()
    try:
        db.add(
            InventoryTransaction(
                source_file="assistant_test.xlsx",
                source_sheet="Transactions",
                source_row_number=row_number,
                transaction_type="Inventory Adjustment",
                item_code=item_code,
                description=description,
                transaction_date=date(2025, 11, row_number),
                transaction_quantity=Decimal(str(quantity)),
                uom="KG",
                valuation=Decimal(str(valuation)),
            )
        )
        db.commit()
    finally:
        db.close()



def test_transaction_history_by_item_code(client):
    seed_transaction("ITM-001", "Chemical Item A", -25, -16000, 5)
    seed_transaction("ITM-001", "Chemical Item A", -15, -9300, 6)

    result = chat(client, "Show transaction history for ITM-001")

    assert result["intent"] == "transactions"
    assert "Transaction records: 2" in result["answer"]
    assert "Signed transaction quantity: -40" in result["answer"]
    assert "Total recorded valuation: -25,300.00" in result["answer"]
    assert "Chemical Item A" in result["answer"]





def test_transaction_history_by_purchase_order(client):
    seed_transaction("ITM-001", "Chemical Item A", -25, -16000, 5)
    seed_transaction("ITM-001", "Chemical Item A", -15, -9300, 6)
    seed_transaction("ITM-002", "Chemical Item B", 20, 2000, 7)

    db = SessionLocal()
    try:
        from app.models import InventoryTransaction

        record = (
            db.query(InventoryTransaction)
            .filter_by(source_row_number=5)
            .one()
        )
        record.po_number = "PO-1001"

        record = (
            db.query(InventoryTransaction)
            .filter_by(source_row_number=6)
            .one()
        )
        record.po_number = "PO-1001"

        record = (
            db.query(InventoryTransaction)
            .filter_by(source_row_number=7)
            .one()
        )
        record.po_number = "PO-2001"

        db.commit()
    finally:
        db.close()
    result = chat(client, "Show transaction history for purchase order PO-1001")

    assert result["intent"] == "transactions"
    assert "Transaction records: 2" in result["answer"]
    assert "PO-1001" in result["answer"]
    assert "ITM-001" in result["answer"]
    assert "ITM-002" not in result["answer"]


def test_transaction_history_does_not_change_inventory_or_consumption(client):
    item = make_item(client, code="FAB-001", name="Cotton Fabric", on_hand=500)

    seed_transaction("FAB-001", "Cotton Fabric", -25, -16000, 5)

    inventory_before = get_item_row(item["id"])
    consumption_before = count_rows("inventory_consumption")
    transactions_before = count_rows("inventory_transactions")

    result = chat(client, "Show transaction history for FAB-001")

    inventory_after = get_item_row(item["id"])

    assert result["intent"] == "transactions"
    assert "Transaction records: 1" in result["answer"]
    assert inventory_after[0] == inventory_before[0]
    assert inventory_after[1] == inventory_before[1]
    assert count_rows("inventory_consumption") == consumption_before
    assert count_rows("inventory_transactions") == transactions_before

# ---- social ----------------------------------------------------------------


def test_greeting_gets_a_greeting_not_an_item_error(client):
    body = chat(client, "Hi")
    assert body["intent"] == "greeting"
    assert "Hello" in body["answer"]
    assert "couldn't identify" not in body["answer"]


def test_how_are_you_and_thanks_and_goodbye(client):
    assert chat(client, "How are you?")["intent"] == "how_are_you"
    assert chat(client, "Thanks!")["intent"] == "thanks"
    assert chat(client, "Bye")["intent"] == "farewell"


def test_capabilities_explain_read_only_boundary(client):
    body = chat(client, "What can you do?")
    assert body["intent"] == "help"
    assert "read-only" in body["answer"]


def test_small_talk_does_not_touch_business_data(client, cotton):
    chat(client, "Hi there")
    assert count_rows("assistant_messages") == 2


# ---- item questions and risk ------------------------------------------------

def test_risk_question_by_name_returns_live_figures(client, cotton):
    body = chat(client, "Do we need to purchase more cotton fabric?")
    assert body["intent"] == "risk"
    assert "FAB-001" in body["answer"]
    assert "Available stock: 100" in body["answer"]
    assert "Inventory database" in body["sources"]


def test_failed_answer_reports_error(client, cotton, monkeypatch):
    async def no_extra_intent(message, conversation_context=""):
        return {"intent": "clarification", "item_query": ""}

    def fail_risk_ranking_answer(*args, **kwargs):
        raise RuntimeError("simulated answer failure")

    monkeypatch.setattr(engine_module, "detect_intent", no_extra_intent)
    monkeypatch.setattr(
        engine_module.A,
        "risk_ranking_answer",
        fail_risk_ranking_answer,
    )

    body = chat(client, "Which items are at highest stockout risk?")

    assert body["intent"] == "error"
    assert "problem retrieving the information" in body["answer"].lower()

def test_item_code_question(client, cotton):
    body = chat(client, "What is the forecast for FAB-001?")
    assert body["intent"] == "forecast"
    assert "Demand forecast for FAB-001" in body["answer"]

def test_follow_up_questions_resolve_it_from_conversation(client, cotton):
    first = chat(client, "Tell me about Cotton Fabric.")
    cid = first["conversation_id"]
    risk = chat(client, "Is it at risk?", cid)
    assert "FAB-001" in risk["answer"]
    forecast = chat(client, "What about its forecast?", cid)
    assert forecast["intent"] == "forecast" and "FAB-001" in forecast["answer"]
    why = chat(client, "Why is it risky?", cid)
    assert "How this was calculated" in why["answer"]

def test_pronoun_without_context_asks_which_item(client, cotton):
    body = chat(client, "Is it at risk?")
    assert body["intent"] == "clarification"
    assert "name or code" in body["answer"]

def test_ambiguous_partial_name_asks_instead_of_guessing(client, cotton):
    make_item(client, code="FAB-002", name="Cotton Thread", on_hand=5)
    body = chat(client, "Tell me about cotton")
    assert body["intent"] == "clarification"
    assert "more than one item" in body["answer"]
    assert "FAB-001" in body["answer"] and "FAB-002" in body["answer"]

def test_multiple_requests_in_one_message_are_all_answered(client, cotton):
    body = chat(client, "Show me the stock position for Cotton Fabric, tell me whether it is at risk, and show its demand forecast.")
    assert {"inventory", "risk", "forecast"} <= set(body["intent"].split("+"))
    assert "Available" in body["answer"]
    assert "Stock risk for FAB-001" in body["answer"]
    assert "Demand forecast for FAB-001" in body["answer"]

def test_forecast_without_item_asks_which_one(client, cotton):
    body = chat(client, "Forecast demand")
    assert "Which item" in body["answer"]


def test_risk_question_without_item_ranks_all_items(client, cotton):
    make_item(client, code="LIN-001", name="Linen Fabric", on_hand=500)
    body = chat(client, "Which products are at risk of running out?")
    assert body["intent"] == "risk"
    assert "Stock risk across 2 eligible items" in body["answer"]


def test_risk_ranking_includes_lead_time(client, cotton):
    body = chat(client, "Which products are at risk of running out?")

    assert body["intent"] == "risk"
    assert "FAB-001" in body["answer"]
    assert "5 days lead time" in body["answer"]

def test_single_item_risk_explains_buffer_above_lead_time(client, cotton):
    body = chat(
        client,
        "For FAB-001, what is its lead time in days? "
        "Compare it with its current stock cover and explain "
        "how many days of buffer remain before the lead-time threshold."
    )

    assert body["intent"] == "risk"
    assert "Stock risk for FAB-001" in body["answer"]
    assert "- Lead time: 5 days." in body["answer"]
    assert "- Days of cover: 10 days." in body["answer"]
    assert "Buffer above lead time: 5 days." in body["answer"]

def test_no_replenishment_explanation_uses_inventory_position(client, cotton):
    body = chat(
        client,
        "For FAB-001, identify its stock risk and whether replenishment is needed."
    )

    assert body["intent"] == "risk"
    assert "- Open purchase orders not yet received: 0 m." in body["answer"]
    assert (
        "no order needed; inventory position is already at or above "
        "the reorder point"
    ) in body["answer"]

def test_risk_ranking_excludes_placeholder_records_but_keeps_valid_items(client, cotton):
    make_item(client, code="string", name="string", unit="string", on_hand=0,
              lead_time_days=0, unit_cost=0)

    body = chat(client, "Which products are at risk of running out?")

    assert body["intent"] == "risk"
    assert "FAB-001" in body["answer"]
    assert "string" not in body["answer"]
    assert "Stock risk across 1 eligible item" in body["answer"]

def test_inventory_summary_excludes_placeholder_records(client, cotton):
    make_item(
        client,
        code="string",
        name="string",
        unit="string",
        on_hand=0,
        lead_time_days=0,
        unit_cost=0,
    )

    body = chat(client, "Show me the inventory overview")

    assert "Current inventory position (1 active items)" in body["answer"]
    assert "FAB-001" in body["answer"]
    assert "Cotton Fabric" in body["answer"]
    assert "string" not in body["answer"]
    assert "975" not in body["answer"] or "1,125" not in body["answer"]

def test_answers_never_reuse_old_numbers_from_memory(client, cotton):
    first = chat(client, "How much stock do we have of FAB-001?")
    assert "100" in first["answer"]
    cid = first["conversation_id"]
    # Stock changes outside the chat; the next answer must reflect the database.
    client.post("/consumption", json={
        "inventory_item_id": cotton["id"],
        "consumption_date": date.today().isoformat(),
        "quantity_consumed": "40",
    })
    second = chat(client, "How much stock do we have of FAB-001?", cid)
    assert "Available: 60 m" in second["answer"]
    assert "100 m" not in second["answer"]


def test_zero_demand_item_is_explained_without_error(client):
    make_item(client, code="NEW-1", name="Rare Thread", on_hand=10)
    body = chat(client, "Do we need to buy more Rare Thread?")
    assert body["intent"] == "risk"
    assert "No demand data" in body["answer"]


def test_new_item_forecast_explains_insufficient_history(client):
    make_item(client, code="NEW-2", name="Fresh Silk", on_hand=10)
    body = chat(client, "What is the forecast for Fresh Silk?")
    assert "not available yet" in body["answer"]


# ---- what-if ----------------------------------------------------------------

def test_what_if_scenario_is_computed_and_never_changes_live_data(client, cotton):
    before = get_item_row(cotton["id"])
    body = chat(client, "What if demand increases by 20% for FAB-001?")
    assert body["intent"] == "scenario"
    assert "no live records were changed" in body["answer"]
    # Average demand 10/day rises to 12/day.
    assert "Average daily demand: 10 m now, 12 m in the scenario" in body["answer"]
    assert "Reorder point: 70 m now, 80 m in the scenario" in body["answer"]
    assert "What-if simulation (not saved)" in body["sources"]
    assert get_item_row(cotton["id"]) == before


def test_what_if_without_percentage_asks_for_one(client, cotton):
    body = chat(client, "What if demand increases for FAB-001?")
    assert "percentage" in body["answer"]


def test_what_if_on_item_without_demand_is_explained(client):
    make_item(client, code="NEW-3", name="Idle Wool", on_hand=10)
    body = chat(client, "What if demand increases by 10% for Idle Wool?")
    assert "no consumption has been recorded" in body["answer"]


# ---- purchase orders ---------------------------------------------------------

def test_outstanding_orders_are_filtered_to_the_named_item(client, cotton):
    other = make_item(client, code="LIN-001", name="Linen Fabric")
    fab = client.post("/purchase-orders", json={
        "po_number": "PO-FAB", "inventory_item_id": cotton["id"], "supplier_name": "Acme",
        "ordered_quantity": "50", "order_date": "2026-01-01","unit_cost": "1.5",
    }).json()
    client.post("/purchase-orders", json={
        "po_number": "PO-LIN", "inventory_item_id": other["id"], "supplier_name": "Beta",
        "ordered_quantity": "20", "order_date": "2026-01-01","unit_cost": "1.5",
    })
    body = chat(client, "Show outstanding purchase orders for FAB-001")
    assert body["intent"] == "purchase_orders"
    assert fab["po_number"] in body["answer"]
    assert "PO-LIN" not in body["answer"]


def test_all_purchase_orders_when_no_item_named(client, cotton):
    client.post("/purchase-orders", json={
        "po_number": "PO-ALL", "inventory_item_id": cotton["id"], "supplier_name": "Acme",
        "ordered_quantity": "5", "order_date": "2026-01-01","unit_cost": "1.5",
    })
    body = chat(client, "Show me all purchase orders")
    assert "PO-ALL" in body["answer"]


def test_purchase_order_list_excludes_test_and_placeholder_records(client, cotton):
    for po_number, supplier in [
        ("PO-DEMO-001", "AGI Demo Supplier"),
        ("PO-OPEN-TEST-001", "AGI Demo Supplier"),
        ("PO-PLACEHOLDER", "string"),
    ]:
        client.post("/purchase-orders", json={
            "po_number": po_number,
            "inventory_item_id": cotton["id"],
            "supplier_name": supplier,
            "ordered_quantity": "10",
            "order_date": "2026-01-01",
            "unit_cost": "1.5",
        })

    body = chat(client, "Show me purchase orders for FAB-001")

    assert body["intent"] == "purchase_orders"
    assert "PO-DEMO-001" in body["answer"]
    assert "PO-OPEN-TEST-001" not in body["answer"]
    assert "PO-PLACEHOLDER" not in body["answer"]
    assert "string" not in body["answer"]


# ---- read-only and unsupported -------------------------------------------------

@pytest.mark.parametrize("message", [
    "Create a purchase order for 50 cotton",
    "Approve PO-001",
    "Delete FAB-001",
    "Set the on hand quantity of FAB-001 to 0",
    "Cancel the purchase order for linen",
])
def test_write_requests_are_declined_and_nothing_changes(client, cotton, message):
    before_row = get_item_row(cotton["id"])
    body = chat(client, message)
    assert body["intent"] == "unsupported_action"
    assert "read-only" in body["answer"]
    assert get_item_row(cotton["id"]) == before_row
    assert count_rows("purchase_orders") == 0


def test_forecast_accuracy_is_declined_honestly(client, cotton):
    body = chat(client, "Compare the forecast with actual consumption.")
    assert body["intent"] == "unsupported"
    assert "past forecasts are not stored" in body["answer"]


def test_supplier_performance_is_declined_honestly(client, cotton):
    body = chat(client, "What is our supplier performance?")
    assert body["intent"] == "unsupported"


def test_unrelated_request_gets_guidance_not_a_fabricated_answer(client, cotton):
    body = chat(client, "Tell me a joke about kangaroos")
    assert body["intent"] == "clarification"
    assert "not sure what you're asking" in body["answer"]


def test_sql_injection_text_is_treated_as_plain_text(client, cotton):
    body = chat(client, "'; DROP TABLE inventory_items; --")
    assert body["intent"] == "clarification"
    assert count_rows("inventory_items") == 1


def test_what_if_follow_up_applies_to_the_current_item(client, cotton):
    # The spec example: a scenario question with no item named applies to the item under discussion.
    first = chat(client, "Tell me about Cotton Fabric.")
    body = chat(client, "What if demand increases by 20%?", first["conversation_id"])
    assert body["intent"] == "scenario"
    assert "FAB-001" in body["answer"]


def test_what_if_without_any_context_still_asks_which_item(client, cotton):
    body = chat(client, "What if demand increases by 20%?")
    assert body["intent"] == "clarification"

def test_transaction_followup_filters_are_retained_replaced_and_persisted(client):
    from app.models import AssistantConversation

    # Create three historical transactions.
    seed_transaction("ITM-001", "Chemical Item A", -25, -16000, 5)
    seed_transaction("ITM-001", "Chemical Item A", -15, -9300, 6)
    seed_transaction("ITM-002", "Chemical Item B", 20, 2000, 7)

    # Assign purchase orders and make one record a different transaction type.
    db = SessionLocal()
    try:
        first = db.query(InventoryTransaction).filter_by(
            source_row_number=5
        ).one()
        first.po_number = "PO-1001"

        second = db.query(InventoryTransaction).filter_by(
            source_row_number=6
        ).one()
        second.po_number = "PO-1001"
        second.transaction_type = "Goods Receipt"

        third = db.query(InventoryTransaction).filter_by(
            source_row_number=7
        ).one()
        third.po_number = "PO-2001"

        db.commit()
    finally:
        db.close()

    # First turn: establish the purchase-order filter.
    first_response = chat(
        client,
        "Show transaction history for purchase order PO-1001",
    )
    conversation_id = first_response["conversation_id"]

    assert first_response["intent"] == "transactions"
    assert "Transaction records: 2" in first_response["answer"]

    # Second turn: retain PO-1001 and add the adjustment filter.
    second_response = chat(
        client,
        "Show only adjustments",
        conversation_id,
    )

    assert second_response["intent"] == "transactions"
    assert "Transaction records: 1" in second_response["answer"]
    assert "PO-1001" in second_response["answer"]
    assert "Goods Receipt" not in second_response["answer"]

    db = SessionLocal()
    try:
        conversation = db.get(AssistantConversation, conversation_id)
        saved_filters = conversation.context_transaction_filters

        assert saved_filters["po_number"] == "PO-1001"
        assert saved_filters["transaction_type"] == "Inventory Adjustment"
        assert "quantity" not in saved_filters
        assert "valuation" not in saved_filters
    finally:
        db.close()

    # Third turn: a new item code replaces the old PO filter.
    third_response = chat(
        client,
        "Show transaction history for ITM-002",
        conversation_id,
    )

    assert third_response["intent"] == "transactions"
    assert "Transaction records: 1" in third_response["answer"]
    assert "ITM-002" in third_response["answer"]
    assert "PO-2001" in third_response["answer"]
    assert "PO-1001" not in third_response["answer"]

    db = SessionLocal()
    try:
        conversation = db.get(AssistantConversation, conversation_id)
        saved_filters = conversation.context_transaction_filters

        assert saved_filters["item_code"] == "ITM-002"
        assert "po_number" not in saved_filters
        assert saved_filters["transaction_type"] == "Inventory Adjustment"
        assert "quantity" not in saved_filters
        assert "valuation" not in saved_filters
    finally:
        db.close()



def test_transaction_quantity_followup_uses_previous_transaction_context(client):
    # Seed five ITM-002 records whose signed quantities total -170 KG.
    seed_transaction("ITM-002", "Chemical Item B", -20, -240, 20)
    seed_transaction("ITM-002", "Chemical Item B", -30, -360, 21)
    seed_transaction("ITM-002", "Chemical Item B", -40, -480, 22)
    seed_transaction("ITM-002", "Chemical Item B", -45, -540, 23)
    seed_transaction("ITM-002", "Chemical Item B", -35, -420, 24)

    first_response = chat(
        client,
        "Show me transaction history for ITM-002.",
    )
    conversation_id = first_response["conversation_id"]

    assert first_response["intent"] == "transactions"
    assert "Transaction records: 5" in first_response["answer"]

    followup_response = chat(
        client,
        "What was the total quantity for ITM-002?",
        conversation_id,
    )

    assert followup_response["intent"] == "transactions"
    assert "-170" in followup_response["answer"]
    assert "KG" in followup_response["answer"]
    assert "Current inventory position" not in followup_response["answer"]