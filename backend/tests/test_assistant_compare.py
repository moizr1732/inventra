"""Regression tests: comparing inventory items in the assistant. Data is synthetic."""
from tests.helpers import count_rows, make_item


def _chat(client, message, conversation_id=None):
    body = {"message": message}
    if conversation_id:
        body["conversation_id"] = conversation_id
    response = client.post("/assistant/chat", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def _two_items(client):
    make_item(client, code="FAB-001", name="Cotton Fabric", unit="m")
    make_item(client, code="BLT-002", name="Steel Bolts", unit="pcs")

def _steel_first_cotton_second(client):
    make_item(client, code="BLT-002", name="Steel Bolts", unit="pcs")
    make_item(client, code="FAB-001", name="Cotton Fabric", unit="m")

    listing = _chat(client, "List all inventory items")
    return listing["conversation_id"]

def test_compare_named_item_with_first_item_from_the_last_list(client):
    _two_items(client)
    first = _chat(client, "List all inventory items")
    cid = first["conversation_id"]

    reply = _chat(client, "Compare Steel Bolts with the first item", cid)

    assert reply["answer"].startswith("Comparison of")
    assert "BLT-002" in reply["answer"]
    assert "FAB-001" in reply["answer"]
    assert reply["intent"] == "inventory"


def test_compare_two_named_items(client):
    _two_items(client)

    reply = _chat(client, "Compare Cotton Fabric and Steel Bolts")

    assert reply["answer"].startswith("Comparison of")
    assert "FAB-001" in reply["answer"]
    assert "BLT-002" in reply["answer"]


def test_compare_with_ordinal_but_no_list_asks_for_a_list(client):
    _two_items(client)

    reply = _chat(client, "Compare Steel Bolts with the first item")

    assert reply["intent"] == "clarification"
    assert "list" in reply["answer"].lower()
    assert not reply["answer"].startswith("Comparison of")


def test_compare_with_one_item_asks_which_two(client):
    _two_items(client)

    reply = _chat(client, "Compare Cotton Fabric")

    assert reply["intent"] == "clarification"
    assert "two items" in reply["answer"].lower()


def test_forecast_versus_actual_is_still_unsupported(client):
    _two_items(client)

    reply = _chat(client, "Compare the forecast with actual consumption for Cotton Fabric")

    assert reply["intent"] == "unsupported"


def test_comparison_is_read_only(client):
    _two_items(client)
    before = count_rows("inventory_items")

    _chat(client, "Compare Cotton Fabric and Steel Bolts")

    assert count_rows("inventory_items") == before



def test_single_item_risk_followup_preserves_previous_list(client):
    cid = _steel_first_cotton_second(client)

    second = _chat(client, "What about the second item?", cid)
    assert "FAB-001" in second["answer"]

    risk = _chat(client, "Is Cotton Fabric at risk?", cid)
    assert "FAB-001" in risk["answer"]

    reply = _chat(
        client,
        "Compare Cotton Fabric with the first item",
        cid,
    )

    assert reply["answer"].startswith("Comparison of")
    assert "FAB-001" in reply["answer"]
    assert "BLT-002" in reply["answer"]


def test_single_item_analytic_followup_preserves_previous_list(client):
    cid = _steel_first_cotton_second(client)

    review = _chat(
        client,
        "Analyze the data quality of Cotton Fabric",
        cid,
    )
    assert "FAB-001" in review["answer"]

    reply = _chat(
        client,
        "Compare Cotton Fabric with the first item",
        cid,
    )

    assert reply["answer"].startswith("Comparison of")
    assert "FAB-001" in reply["answer"]
    assert "BLT-002" in reply["answer"]