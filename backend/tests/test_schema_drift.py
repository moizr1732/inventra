"""Regression tests for the 'assistant not working' failure.

The assistant needs the columns added by migration c4f1a7e9d2b3. A database
that has not received that migration makes every conversation INSERT and
SELECT fail with an undefined column. These tests reproduce that state and
check the failure is reported clearly, and that a migrated database works end
to end: conversation creation, persistence, history, and follow-up questions.
"""
from alembic import command
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.exc import OperationalError

from app.core.errors import SCHEMA_OUT_OF_DATE_MESSAGE, is_schema_out_of_date
from tests.helpers import make_item, seed_continuous


class _SqlstateError(Exception):
    def __init__(self, sqlstate):
        super().__init__(sqlstate)
        self.sqlstate = sqlstate


def _chat(client, message, conversation_id=None):
    payload = {"message": message}
    if conversation_id is not None:
        payload["conversation_id"] = conversation_id
    return client.post("/assistant/chat", json=payload)


def test_undefined_column_and_table_are_recognised_as_schema_drift():
    assert is_schema_out_of_date(ProgrammingError("INSERT", {}, _SqlstateError("42703")))
    assert is_schema_out_of_date(ProgrammingError("SELECT", {}, _SqlstateError("42P01")))


def test_other_database_errors_are_not_mistaken_for_schema_drift():
    assert not is_schema_out_of_date(OperationalError("SELECT 1", {}, _SqlstateError("08001")))
    assert not is_schema_out_of_date(ProgrammingError("SELECT", {}, _SqlstateError("42601")))


def test_drifted_database_gives_an_actionable_chat_error(client, alembic_cfg):
    command.downgrade(alembic_cfg, "b983ce5438b1")  # remove the assistant context columns
    try:
        response = _chat(client, "Show outstanding purchase orders.")
        assert response.status_code == 503
        assert response.json()["detail"] == SCHEMA_OUT_OF_DATE_MESSAGE
        assert "context_item_id" not in response.text
        assert "UndefinedColumn" not in response.text
    finally:
        command.upgrade(alembic_cfg, "head")


def test_drifted_database_gives_an_actionable_history_error(client, alembic_cfg):
    command.downgrade(alembic_cfg, "b983ce5438b1")
    try:
        response = client.get("/assistant/conversations")
        assert response.status_code == 503
        assert response.json()["detail"] == SCHEMA_OUT_OF_DATE_MESSAGE
    finally:
        command.upgrade(alembic_cfg, "head")


def test_health_reports_schema_status_for_drifted_and_migrated_databases(client, alembic_cfg):
    assert client.get("/health").json()["schema"] == "up_to_date"
    command.downgrade(alembic_cfg, "b983ce5438b1")
    try:
        body = client.get("/health").json()
        assert body["database"] == "connected"
        assert body["schema"] == "out_of_date"
    finally:
        command.upgrade(alembic_cfg, "head")


def test_migrated_database_runs_the_full_conversation_flow(client):
    item = make_item(client, code="FAB-001", name="Cotton Fabric", on_hand=100, lead_time_days=5, safety_stock=20)
    seed_continuous(item["id"], 10)

    # 1. Creating a conversation and persisting the first exchange.
    first = _chat(client, "Tell me about Cotton Fabric.")
    assert first.status_code == 200, first.text
    cid = first.json()["conversation_id"]

    # 2. Follow-up questions resolve the item from the conversation, not from memory of old figures.
    risk = _chat(client, "Is it at risk?", cid)
    assert risk.status_code == 200
    assert "FAB-001" in risk.json()["answer"]
    forecast = _chat(client, "What about its forecast?", cid)
    assert forecast.json()["intent"] == "forecast"
    assert "FAB-001" in forecast.json()["answer"]

    # 3. Every message is persisted in order.
    messages = client.get(f"/assistant/conversations/{cid}/messages").json()
    assert [m["role"] for m in messages] == ["user", "assistant"] * 3

    # 4. The history lists the conversation with its message count.
    history = client.get("/assistant/conversations").json()
    entry = next(c for c in history if c["id"] == cid)
    assert entry["title"] == "Tell me about Cotton Fabric."
    assert entry["message_count"] == 6

    # 5. A new conversation starts clean and does not inherit the item.
    other = _chat(client, "Is it at risk?").json()
    assert other["intent"] == "clarification"
    assert other["conversation_id"] != cid
