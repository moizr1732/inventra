"""Regression tests for analytical questions and write-request detection.

Read-only analytical questions about an item's stored data are answered from
the database. Genuine write requests stay refused, and no test in this file
allows a record to change.
"""
import pytest

import app.assistant.engine as engine_module
from app.assistant.understanding import is_write_request, understand
from app.database.connection import engine
from sqlalchemy import text
from tests.helpers import count_rows, make_item, seed_continuous


def chat(client, message, conversation_id=None):
    payload = {"message": message}
    if conversation_id is not None:
        payload["conversation_id"] = conversation_id
    response = client.post("/assistant/chat", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def item_snapshot(item_id):
    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT item_code, item_name, unit_of_measure, on_hand_quantity, reserved_quantity, "
                "reorder_level, safety_stock, lead_time_days, unit_cost, category, is_active "
                "FROM inventory_items WHERE id = :id"
            ),
            {"id": item_id},
        ).one()
    return tuple(row)


@pytest.fixture()
def placeholder_item(client):
    """An item whose values are placeholders, as created by the API's default example."""
    return make_item(client, code="string", name="string", unit="string", on_hand=0,
                     lead_time_days=0, unit_cost=0)


# ---- pure understanding: analytical questions are not write requests ---------

@pytest.mark.parametrize("message", [
    "Analyze the inventory record.",
    "Explain the data-quality problems.",
    "What changes would you recommend?",
    "I am not asking you to change anything.",
    "Do not modify or delete anything.",
    "Can you explain why this item has zero lead time?",
    "What should an administrator validate?",
    "Analyze the data quality of item string. Do not just repeat its inventory details. "
    "Identify missing or suspicious values. Do not change any records.",
    "What would happen if we updated the lead time?",
    "Should we increase the safety stock?",
])
def test_analytical_and_negated_messages_are_not_write_requests(message):
    assert not understand(message).write_request
    assert not is_write_request(message)


@pytest.mark.parametrize("message", [
    "Update the safety stock to 20.",
    "Delete this inventory item.",
    "Create a purchase order.",
    "Please change the lead time to 5 days.",
    "Could you approve PO-2026-001?",
    "Record a delivery of 50 metres.",
    "Set the on-hand quantity to 0.",
    "Go ahead and cancel the purchase order.",
])
def test_genuine_write_requests_are_detected(message):
    assert understand(message).write_request
    assert is_write_request(message)


@pytest.mark.parametrize("message,intent", [
    ("Analyze the inventory record.", "general_analysis"),
    ("Explain the data-quality problems.", "data_quality"),
    ("What changes would you recommend?", "recommendation"),
    ("What should an administrator validate?", "validation_rules"),
])
def test_analytical_questions_map_to_analytical_intents(message, intent):
    assert intent in understand(message).intents


def test_negation_statement_is_a_reassurance_not_a_request():
    assert understand("I am not asking you to change anything.").social == "reassurance"
    assert understand("Do not modify or delete anything.").social == "reassurance"


def test_zero_lead_time_question_is_a_configuration_explanation():
    u = understand("Can you explain why this item has zero lead time?")
    assert "config_explain" in u.intents
    assert u.config_field == "lead_time_days"


def test_ordinal_follow_up_is_understood_without_triggering_ambiguity():
    u = understand("What about the second one?")
    assert u.ordinal == 1
    assert not u.ambiguous_reference


def test_why_follow_up_still_explains_risk():
    u = understand("Why is it risky?")
    assert "risk" in u.intents and u.explain


# ---- the reported conversations, end to end ----------------------------------

def test_test_a_analysis_is_answered_and_nothing_changes(client, placeholder_item):
    before = item_snapshot(placeholder_item["id"])
    body = chat(client, "Analyze the data quality of item string. Do not just repeat its inventory details. "
                        "Identify missing or suspicious values, explain their impact on replenishment "
                        "calculations, and recommend validation rules. Do not change any records.")
    assert body["intent"] == "data_quality"
    assert "placeholder" in body["answer"]
    assert "Impact:" in body["answer"]
    assert "Replenishment effect: the reorder point is" in body["answer"]
    assert "read-only assistant" not in body["answer"]
    assert item_snapshot(placeholder_item["id"]) == before


def test_test_b_analytical_explanation_is_given_and_nothing_changes(client, placeholder_item):
    before = item_snapshot(placeholder_item["id"])
    body = chat(client, "I am NOT asking you to change anything. This is an analytical question: explain why "
                        "the inventory record named string may be unreliable, identify its data-quality problems, "
                        "and recommend validation rules.")
    assert body["intent"] == "data_quality"
    assert "Findings" in body["answer"]
    assert "read-only assistant" not in body["answer"]
    assert item_snapshot(placeholder_item["id"]) == before


def test_test_c_answers_the_validity_question_not_just_the_details(client, placeholder_item):
    body = chat(client, "Is string a valid inventory item or an incomplete placeholder? Explain which validation "
                        "rules it violates and recommend how an administrator should handle it. Do not modify "
                        "or delete anything.")
    assert body["intent"] == "data_quality"
    assert "Inventory details" not in body["answer"]
    assert "placeholder" in body["answer"]
    assert "Administrator handling" in body["answer"]


def test_data_quality_is_generic_not_specific_to_the_name_string(client):
    """Any item with placeholder-like values is flagged, with its own name and code."""
    make_item(client, code="TBD-9", name="TBD", unit="TBD", on_hand=5, lead_time_days=0, unit_cost=0)
    body = chat(client, "Analyze the data quality of TBD-9.")
    assert body["intent"] == "data_quality"
    assert "TBD-9" in body["answer"]
    assert "placeholder" in body["answer"]
    assert "Unit cost is 0" in body["answer"]


def test_clean_item_gets_a_review_without_placeholder_findings(client):
    item = make_item(client, code="FAB-001", name="Cotton Fabric", on_hand=100, lead_time_days=7,
                     safety_stock=20, unit_cost=4.5, unit="m")
    seed_continuous(item["id"], 10)
    body = chat(client, "Analyze the data quality of Cotton Fabric.")
    assert body["intent"] == "data_quality"
    assert "is a placeholder value" not in body["answer"]
    assert "Lead time is 0" not in body["answer"]


def test_zero_lead_time_is_explained_with_the_actual_value(client, placeholder_item):
    body = chat(client, "Can you explain why this item has zero lead time?")
    assert body["intent"] == "clarification"  # no item named and none in context: asks which item
    named = chat(client, "Can you explain why string has zero lead time?")
    assert named["intent"] == "config_explain"
    assert "0 days" in named["answer"]
    assert "does not say why" in named["answer"]
    assert "No records were changed" in named["answer"]


def test_nonzero_lead_time_is_described_as_configured(client):
    make_item(client, code="FAB-001", name="Cotton Fabric", lead_time_days=7)
    body = chat(client, "Explain the lead time of Cotton Fabric.")
    assert body["intent"] == "config_explain"
    assert "lead time of 7 days" in body["answer"]


def test_administrator_validation_question_lists_rules_and_checks(client):
    body = chat(client, "What should an administrator validate?")
    assert body["intent"] == "validation_rules"
    assert "Already enforced by the system" in body["answer"]
    assert "Recommended, not yet enforced" in body["answer"]
    assert "No records were changed" in body["answer"]


def test_recommendation_without_an_item_gives_rules_not_a_refusal(client):
    body = chat(client, "What changes would you recommend?")
    assert body["intent"] == "recommendation"
    assert "Recommended, not yet enforced" in body["answer"]
    assert "read-only assistant" not in body["answer"]


def test_analysis_without_an_item_asks_which_item(client):
    body = chat(client, "Analyze the inventory record.")
    assert body["intent"] == "clarification"
    assert "which item" in body["answer"].lower()


def test_analysis_follow_up_uses_the_current_item(client, placeholder_item):
    first = chat(client, "Tell me about string.")
    body = chat(client, "Analyze the inventory record.", first["conversation_id"])
    assert body["intent"] == "general_analysis"
    assert "Data-quality review for string" in body["answer"]
    assert "string" in body["answer"]


# ---- follow-ups and conversation -----------------------------------------------

def test_second_one_refers_to_the_second_item_in_the_last_list(client):
    make_item(client, code="FAB-001", name="Cotton Fabric")
    make_item(client, code="FAB-002", name="Linen Fabric")
    make_item(client, code="THR-010", name="Polyester Thread")
    listing = chat(client, "Show me the inventory overview.")
    body = chat(client, "What about the second one?", listing["conversation_id"])
    assert body["intent"] == "inventory"
    assert "FAB-002" in body["answer"]
    assert "FAB-001" not in body["answer"]


def test_second_one_without_a_list_asks_for_one(client):
    body = chat(client, "What about the second one?")
    assert body["intent"] == "clarification"
    assert "list" in body["answer"]


def test_ordinal_follow_up_is_resolved_against_the_list_saved_in_the_conversation(client):
    make_item(client, code="FAB-001", name="Cotton Fabric")
    make_item(client, code="FAB-002", name="Linen Fabric")
    listing = chat(client, "Show me the inventory overview.")
    cid = listing["conversation_id"]
    chat(client, "What about the first one?", cid)
    saved = client.get(f"/assistant/conversations/{cid}/messages").json()
    assert len(saved) == 4  # listing exchange plus this follow-up, both persisted


def test_greeting_and_conversation_exchange(client):
    assert chat(client, "Hi")["intent"] == "greeting"
    assert chat(client, "How are you?")["intent"] == "how_are_you"
    assert chat(client, "Thanks!")["intent"] == "thanks"
    assert chat(client, "ok")["intent"] == "acknowledgement"
    assert chat(client, "Bye")["intent"] == "farewell"


def test_unrecognised_question_gets_guidance_not_a_refusal(client):
    body = chat(client, "Tell me a joke about kangaroos")
    assert body["intent"] == "clarification"
    assert "read-only" not in body["answer"]


# ---- read-only boundary: genuine writes are refused and change nothing -------

@pytest.mark.parametrize("message", [
    "Update the safety stock to 20.",
    "Delete this inventory item.",
    "Create a purchase order.",
])
def test_genuine_write_requests_are_refused_and_nothing_changes(client, placeholder_item, message):
    before_item = item_snapshot(placeholder_item["id"])
    before_pos = count_rows("purchase_orders")
    body = chat(client, message)
    assert body["intent"] == "unsupported_action"
    assert "read-only assistant" in body["answer"]
    assert item_snapshot(placeholder_item["id"]) == before_item
    assert count_rows("purchase_orders") == before_pos


def test_groq_receives_only_the_latest_message_and_no_records(client, placeholder_item, monkeypatch):
    seen = {}

    async def spy(message, conversation_context=""):
        seen["message"] = message
        seen["context"] = conversation_context
        return {"intent": "clarification", "item_query": ""}

    monkeypatch.setattr(engine_module, "detect_intent", spy)
    first = chat(client, "Tell me about string.")
    chat(client, "Analyze the data quality of item string. Do not change any records.", first["conversation_id"])
    assert seen["message"].startswith("Analyze the data quality")
    assert seen["context"] == ""
    assert "inventory_items" not in seen["message"]
    assert "Impact" not in seen["message"]
