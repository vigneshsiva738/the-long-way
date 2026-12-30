"""Catalogue: search, filters, sorting, availability, reviews."""
from __future__ import annotations

from datetime import date

from tests.conftest import API


def test_list_trips_returns_seeded_catalogue(client):
    response = client.get(f"{API}/trips")
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 6
    assert len(body["items"]) == 6
    assert body["facets"]["categories"]["mountains"] >= 2
    first = body["items"][0]
    for field in ("id", "slug", "title", "base_price_cents", "duration_days", "rating_count"):
        assert field in first
    assert first["next_departure"] is not None


def test_filter_by_category_and_season(client):
    mountains = client.get(f"{API}/trips?category=mountains").json()
    assert mountains["total"] >= 2
    assert all(item["category"] == "mountains" for item in mountains["items"])

    winter = client.get(f"{API}/trips?season=winter").json()
    assert winter["total"] >= 1
    assert all("winter" in item["seasons"] for item in winter["items"])


def test_search_matches_destination_and_title(client):
    result = client.get(f"{API}/trips?q=iceland").json()
    assert result["total"] == 1
    assert result["items"][0]["slug"] == "iceland"

    miss = client.get(f"{API}/trips?q=atlantis").json()
    assert miss["total"] == 0


def test_sorting_price_ascending(client):
    body = client.get(f"{API}/trips?sort=price_asc").json()
    prices = [item["base_price_cents"] for item in body["items"]]
    assert prices == sorted(prices)


def test_pagination(client):
    page_one = client.get(f"{API}/trips?per_page=4&page=1").json()
    page_two = client.get(f"{API}/trips?per_page=4&page=2").json()
    assert page_one["pages"] == 2
    assert len(page_one["items"]) == 4
    assert len(page_two["items"]) == 2


def test_invalid_query_is_422(client):
    response = client.get(f"{API}/trips?category=underwater")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_trip_detail_includes_departures_and_content(client):
    detail = client.get(f"{API}/trips/patagonia").json()
    assert detail["title"] == "The Patagonia Traverse"
    assert len(detail["departures"]) >= 1
    assert detail["includes"]
    assert detail["itinerary"] and "title" in detail["itinerary"][0]
    for departure in detail["departures"]:
        assert departure["seats_left"] == departure["capacity"] - departure["seats_taken"]


def test_unknown_trip_404(client):
    response = client.get(f"{API}/trips/atlantis")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_availability_calendar(client):
    departures = client.get(f"{API}/trips/patagonia").json()["departures"]
    month = min(d["start_date"] for d in departures)[:7]
    response = client.get(f"{API}/trips/patagonia/availability?month={month}")
    assert response.status_code == 200
    body = response.json()
    assert body["month"] == month
    assert len(body["days"]) >= 28

    by_date = {day["date"]: day for day in body["days"]}
    in_month = [d for d in body["departures"] if d["start_date"].startswith(month)]
    assert in_month, "the seeded month should contain a departure"
    for departure in in_month:
        day = by_date[departure["start_date"]]
        assert day["departure_id"] == departure["id"]
        assert day["seats_left"] == departure["seats_left"]
        assert day["available"] == (departure["seats_left"] > 0)
        assert day["price_cents"] == departure["price_cents"]
    non_departure_days = [d for d in body["days"] if d["departure_id"] is None]
    assert non_departure_days and all(not d["available"] for d in non_departure_days)


def test_bad_month_is_rejected(client):
    response = client.get(f"{API}/trips/patagonia/availability?month=2027-13")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "bad_request"


def test_public_reviews_are_verified(client):
    reviews = client.get(f"{API}/trips/patagonia/reviews").json()
    assert isinstance(reviews, list)
    assert all(review["verified"] for review in reviews)


def test_review_requires_purchase(client, customer, admin):
    payload = {"booking_reference": "TLW-NOPE00", "rating": 5,
               "title": "Not a real booking", "body": "This should never be accepted by the API."}
    response = client.post(f"{API}/reviews", headers=customer["headers"], json=payload)
    assert response.status_code == 404


def test_newsletter_is_idempotent(client):
    email = "fieldnotes@example.com"
    first = client.post(f"{API}/newsletter", json={"email": email})
    assert first.status_code == 202
    assert first.json()["status"] in {"subscribed", "already_subscribed"}
    second = client.post(f"{API}/newsletter", json={"email": email})
    assert second.json()["status"] == "already_subscribed"


def test_site_config_exposes_policy(client):
    body = client.get(f"{API}/site").json()
    assert body["currency"] == "USD"
    assert body["cancellation_policy"][0]["refund_percent"] == 100
