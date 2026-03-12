import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from main import app
from schemas import RegisterUserCreate


def test_register_user_create_requires_kvkk_consent():
    with pytest.raises(ValidationError):
        RegisterUserCreate(
            email="no-consent@example.com",
            password="secret123",
            kvkk_accepted=False,
        )


def test_register_endpoint_persists_kvkk_timestamp(db_session):
    client = TestClient(app)

    response = client.post(
        "/auth/register",
        json={
            "email": "kvkk-register@example.com",
            "password": "secret123",
            "full_name": "Test User",
            "phone_number": "+905551112233",
            "kvkk_accepted": True,
        },
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["email"] == "kvkk-register@example.com"
    assert payload["kvkk_accepted_at"] is not None


def test_register_endpoint_rejects_missing_kvkk_consent(db_session):
    client = TestClient(app)

    response = client.post(
        "/auth/register",
        json={
            "email": "missing-kvkk@example.com",
            "password": "secret123",
        },
    )

    assert response.status_code == 422


def test_register_endpoint_ignores_client_role_and_creates_customer(db_session):
    client = TestClient(app)

    response = client.post(
        "/auth/register",
        json={
            "email": "role-escalation@example.com",
            "password": "secret123",
            "role": "admin",
            "kvkk_accepted": True,
        },
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["role"] == "customer"
