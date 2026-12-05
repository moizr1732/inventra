import pytest
from app.core.config import settings


TEST_TOKEN = "inventra-test-only-token"


def enable_production_security(monkeypatch):
    monkeypatch.setattr(settings, "APP_ENV", "production")
    monkeypatch.setattr(settings, "DEMO_API_TOKEN", TEST_TOKEN)
    return {"Authorization": f"Bearer {TEST_TOKEN}"}


def test_production_rejects_requests_without_token(client, monkeypatch):
    enable_production_security(monkeypatch)

    response = client.get("/inventory")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_production_rejects_invalid_token(client, monkeypatch):
    enable_production_security(monkeypatch)

    response = client.get(
        "/inventory",
        headers={"Authorization": "Bearer incorrect-token"},
    )

    assert response.status_code == 401


def test_valid_token_allows_inventory_reads(client, monkeypatch):
    headers = enable_production_security(monkeypatch)

    response = client.get("/inventory", headers=headers)

    assert response.status_code == 200


def test_valid_token_cannot_create_inventory(client, monkeypatch):
    headers = enable_production_security(monkeypatch)

    response = client.post(
        "/inventory",
        headers=headers,
        json={},
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "This demo API is read-only."


def test_valid_token_allows_assistant_chat(client, monkeypatch):
    headers = enable_production_security(monkeypatch)

    response = client.post(
        "/assistant/chat",
        headers=headers,
        json={"message": "Hello"},
    )

    assert response.status_code == 200
    assert response.json()["conversation_id"] > 0


def test_health_check_remains_public(client, monkeypatch):
    enable_production_security(monkeypatch)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["database"] == "connected"



@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/consumption"),
        ("POST", "/forecasting/1/overrides"),
        ("DELETE", "/forecasting/1/overrides/1"),
        ("POST", "/inventory"),
        ("PATCH", "/inventory/1"),
        ("POST", "/purchase-orders"),
        ("POST", "/purchase-orders/1/receive"),
        ("PATCH", "/purchase-orders/1/status"),
    ],
)
def test_valid_token_cannot_perform_operational_writes(
    client, monkeypatch, method, path
):
    headers = enable_production_security(monkeypatch)

    response = client.request(
        method,
        path,
        headers=headers,
        json={},
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "This demo API is read-only."




def test_production_fails_closed_without_configured_token(
    client, monkeypatch
):
    monkeypatch.setattr(settings, "APP_ENV", "production")
    monkeypatch.setattr(settings, "DEMO_API_TOKEN", None)

    response = client.get("/inventory")

    assert response.status_code == 503
    assert response.json()["detail"] == "API security is not configured."
