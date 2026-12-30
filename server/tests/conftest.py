"""Test harness: isolated temp database, seeded app, helper factories."""

from __future__ import annotations

import os
import tempfile
import uuid
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="tlw-tests-"))
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_TMP / 'test.db'}")
os.environ.setdefault("JWT_SECRET", "test-secret-not-for-production-0123456789abcdef")
os.environ.setdefault("RATE_LIMIT_AUTH", "1000/minute")
os.environ.setdefault("RATE_LIMIT_WRITE", "1000/minute")
os.environ.setdefault("RATE_LIMIT_PUBLIC", "1000/minute")
os.environ.setdefault("TAX_RATE_BPS", "800")
os.environ.setdefault("ADMIN_EMAIL", "ops@thelongway.co")
os.environ.setdefault("ADMIN_PASSWORD", "ChangeMe2027!")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

API = "/api/v1"


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as test_client:
        yield test_client


def unique_email(prefix: str = "traveller") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"


def register(
    client: TestClient,
    *,
    email: str | None = None,
    password: str = "Traveller2027!",
    name: str = "Test Traveller",
) -> dict:
    payload = {"email": email or unique_email(), "password": password, "full_name": name}
    response = client.post(f"{API}/auth/register", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture()
def customer(client) -> dict:
    tokens = register(client)
    return {
        "tokens": tokens,
        "headers": {"Authorization": f"Bearer {tokens['access_token']}"},
        "email": tokens["user"]["email"],
    }


def admin_headers(client: TestClient) -> dict:
    response = client.post(
        f"{API}/auth/login", json={"email": "ops@thelongway.co", "password": "ChangeMe2027!"}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture(scope="session")
def admin(client) -> dict:
    return {"headers": admin_headers(client)}


def first_bookable_trip(client: TestClient, *, travellers: int = 2) -> tuple[dict, dict]:
    """Return (trip detail, departure with enough seats)."""
    trips = client.get(f"{API}/trips?per_page=50").json()["items"]
    for summary in trips:
        detail = client.get(f"{API}/trips/{summary['slug']}").json()
        for departure in detail["departures"]:
            if departure["seats_left"] >= travellers:
                return detail, departure
    raise AssertionError("No departure with enough seats in the seed data")
