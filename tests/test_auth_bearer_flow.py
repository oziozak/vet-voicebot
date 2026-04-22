from fastapi.testclient import TestClient

from main import app


def test_bearer_login_returns_token_and_allows_users_me(db_session):
    client = TestClient(app)

    register_response = client.post(
        "/auth/register",
        json={
            "email": "bearer-login@example.com",
            "password": "secret123",
            "full_name": "Bearer User",
            "phone_number": "+905551112233",
            "kvkk_accepted": True,
        },
    )
    assert register_response.status_code == 201

    login_response = client.post(
        "/auth/bearer/login",
        data={
            "username": "bearer-login@example.com",
            "password": "secret123",
        },
    )
    assert login_response.status_code == 200

    payload = login_response.json()
    assert payload["token_type"] == "bearer"
    assert payload["access_token"]

    me_response = client.get(
        "/users/me",
        headers={"Authorization": f"Bearer {payload['access_token']}"},
    )
    assert me_response.status_code == 200
    assert me_response.json()["email"] == "bearer-login@example.com"
