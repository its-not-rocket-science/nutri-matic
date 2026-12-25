"""Throttles on the requests that still reveal whether an address has an
account: sharing a recipe and registering with a taken address."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.enumeration_protection as protection
from app.database import Base, get_db
from app.main import app
from app.models import Food
from app.rate_limit import SlidingWindowRateLimiter
from app.reference_patterns import AMINO_ACIDS


@pytest.fixture
def client():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    TestSession = sessionmaker(bind=engine)

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    db = TestSession()
    db.add(Food(id=1, name="test food", protein_g_per_100g=10, amino_acids=dict.fromkeys(AMINO_ACIDS, 20)))
    db.commit()
    db.close()
    yield TestClient(app)
    app.dependency_overrides.clear()


def register(client, email):
    return client.post("/api/auth/register", json={"email": email, "password": "password123"})


def headers(res):
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


# --- registration ---

def test_successful_sign_ups_use_no_budget(client, monkeypatch):
    monkeypatch.setattr(protection, "REGISTER_CONFLICT_PER_IP_LIMIT", 2)
    for i in range(5):
        assert register(client, f"user{i}@example.com").status_code == 201


def test_taken_address_attempts_are_throttled_then_block_all_sign_ups_from_that_ip(client, monkeypatch):
    monkeypatch.setattr(protection, "REGISTER_CONFLICT_PER_IP_LIMIT", 2)
    assert register(client, "taken@example.com").status_code == 201
    assert register(client, "taken@example.com").status_code == 409
    assert register(client, "taken@example.com").status_code == 409
    # budget used: the next attempt is refused before the address is looked
    # up, whether or not it is taken, so the answer reveals nothing
    for email in ("taken@example.com", "fresh@example.com"):
        res = register(client, email)
        assert res.status_code == 429
        assert "Retry-After" in res.headers


# --- sharing ---

@pytest.fixture
def owner_with_recipe(client):
    owner = headers(register(client, "owner@example.com"))
    res = client.post(
        "/api/recipes",
        json={"name": "dish", "servings": 1, "ingredients": [{"food_id": 1, "quantity_g": 100}]},
        headers=owner,
    )
    return owner, res.json()["id"]


def test_share_errors_do_not_echo_the_address(client, owner_with_recipe):
    owner, recipe_id = owner_with_recipe
    register(client, "friend@example.com")
    res = client.post(f"/api/recipes/{recipe_id}/shares", json={"email": "nobody@example.com"}, headers=owner)
    assert res.status_code == 404
    assert "nobody@example.com" not in res.text
    assert client.post(f"/api/recipes/{recipe_id}/shares", json={"email": "friend@example.com"}, headers=owner).status_code == 201
    res = client.post(f"/api/recipes/{recipe_id}/shares", json={"email": "friend@example.com"}, headers=owner)
    assert res.status_code == 409
    assert "friend@example.com" not in res.text


def test_every_share_attempt_counts_against_the_account(client, owner_with_recipe, monkeypatch):
    monkeypatch.setattr(protection, "SHARE_PER_ACCOUNT_LIMIT", 3)
    owner, recipe_id = owner_with_recipe
    for i in range(3):
        res = client.post(f"/api/recipes/{recipe_id}/shares", json={"email": f"probe{i}@example.com"}, headers=owner)
        assert res.status_code == 404
    res = client.post(f"/api/recipes/{recipe_id}/shares", json={"email": "probe9@example.com"}, headers=owner)
    assert res.status_code == 429
    # another account has its own budget
    other = headers(register(client, "other@example.com"))
    res = client.post(
        "/api/recipes",
        json={"name": "dish", "servings": 1, "ingredients": [{"food_id": 1, "quantity_g": 100}]},
        headers=other,
    )
    res = client.post(f"/api/recipes/{res.json()['id']}/shares", json={"email": "probe0@example.com"}, headers=other)
    assert res.status_code == 404


def test_non_owner_cannot_spend_someone_elses_share_budget(client, owner_with_recipe, monkeypatch):
    monkeypatch.setattr(protection, "SHARE_PER_ACCOUNT_LIMIT", 1)
    owner, recipe_id = owner_with_recipe
    stranger = headers(register(client, "stranger@example.com"))
    for _ in range(3):
        res = client.post(f"/api/recipes/{recipe_id}/shares", json={"email": "x@example.com"}, headers=stranger)
        assert res.status_code == 404
    res = client.post(f"/api/recipes/{recipe_id}/shares", json={"email": "x@example.com"}, headers=owner)
    assert res.status_code == 404  # not 429


# --- in-process limiter peek ---

def test_peek_reports_without_recording(monkeypatch):
    limiter = SlidingWindowRateLimiter()
    assert limiter.peek("k", 1, 60) is True
    assert limiter.peek("k", 1, 60) is True  # still nothing recorded
    assert limiter.hit("k", 1, 60) == (True, 0)
    assert limiter.peek("k", 1, 60) is False
    clock = [1000.0]
    monkeypatch.setattr("app.rate_limit.time.monotonic", lambda: clock[0])
    limiter = SlidingWindowRateLimiter()
    limiter.hit("k", 1, 60)
    clock[0] += 61
    assert limiter.peek("k", 1, 60) is True
