"""Auth: registration rules, login, token rotation, profile."""
from __future__ import annotations

from tests.conftest import API, register, unique_email


def test_register_returns_token_pair(client):
    tokens = register(client)
    assert tokens["token_type"] == "bearer"
    assert tokens["expires_in"] > 0
    assert tokens["user"]["role"] == "customer"
    assert "password" not in tokens["user"]


def test_register_rejects_duplicate_email(client):
    email = unique_email()
    register(client, email=email)
    response = client.post(f"{API}/auth/register",
                           json={"email": email.upper(), "password": "Traveller2027!", "full_name": "Dup"})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


def test_register_rejects_weak_password(client):
    response = client.post(f"{API}/auth/register",
                           json={"email": unique_email(), "password": "short", "full_name": "Weak"})
    assert response.status_code == 422
    body = response.json()["error"]
    assert body["code"] in {"weak_password", "validation_error"}
    assert body["request_id"]


def test_login_wrong_password_is_generic(client):
    email = unique_email()
    register(client, email=email)
    response = client.post(f"{API}/auth/login", json={"email": email, "password": "WrongPass123!"})
    assert response.status_code == 401
    assert "incorrect" in response.json()["error"]["message"].lower()


def test_refresh_rotation_burns_old_token(client):
    tokens = register(client)
    first = client.post(f"{API}/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert first.status_code == 200
    rotated = first.json()["refresh_token"]
    assert rotated != tokens["refresh_token"]

    replay = client.post(f"{API}/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert replay.status_code == 401

    works = client.post(f"{API}/auth/refresh", json={"refresh_token": rotated})
    assert works.status_code == 200


def test_me_requires_valid_bearer(client, customer):
    assert client.get(f"{API}/auth/me").status_code == 401
    bad = client.get(f"{API}/auth/me", headers={"Authorization": "Bearer nonsense"})
    assert bad.status_code == 401
    ok = client.get(f"{API}/auth/me", headers=customer["headers"])
    assert ok.status_code == 200
    assert ok.json()["email"] == customer["email"]


def test_profile_update(client, customer):
    response = client.patch(f"{API}/auth/me", headers=customer["headers"],
                            json={"full_name": "Renamed Person", "marketing_opt_in": True})
    assert response.status_code == 200
    assert response.json()["full_name"] == "Renamed Person"
    assert response.json()["marketing_opt_in"] is True


def test_logout_revokes_refresh_token(client):
    tokens = register(client)
    assert client.post(f"{API}/auth/logout", json={"refresh_token": tokens["refresh_token"]}).status_code == 204
    assert client.post(f"{API}/auth/refresh",
                       json={"refresh_token": tokens["refresh_token"]}).status_code == 401
