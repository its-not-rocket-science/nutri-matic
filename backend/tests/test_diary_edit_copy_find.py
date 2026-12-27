"""Editing a diary entry in place, copying a single meal, and "Find in
diary"."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import Food, Recipe, RecipeIngredient, User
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
    for food_id, name in ((1, "Oats, rolled"), (2, "Milk, whole"), (3, "Banana, raw"), (4, "100%_juice")):
        db.add(Food(id=food_id, name=name, protein_g_per_100g=5, amino_acids=dict.fromkeys(AMINO_ACIDS, 20)))
    db.commit()
    db.close()
    client = TestClient(app)
    client.session_factory = TestSession
    yield client
    app.dependency_overrides.clear()


def register(client, email="me@example.com"):
    res = client.post("/api/auth/register", json={"email": email, "password": "password123"})
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def log_food(client, h, food_id, grams, day="2026-12-01", meal="breakfast"):
    res = client.post(
        "/api/diary", json={"entry_date": day, "meal": meal, "food_id": food_id, "quantity_g": grams}, headers=h
    )
    assert res.status_code == 201
    return res.json()


def add_recipe(client, email, name="Overnight oats", servings=2):
    db = client.session_factory()
    user = db.query(User).filter(User.email == email).one()
    recipe = Recipe(user_id=user.id, name=name, servings=servings)
    db.add(recipe)
    db.flush()
    db.add(RecipeIngredient(recipe_id=recipe.id, food_id=1, quantity_g=80))
    db.commit()
    recipe_id = recipe.id
    db.close()
    return recipe_id


def day(client, h, d="2026-12-01"):
    return client.get(f"/api/diary?entry_date={d}", headers=h).json()["entries"]


# --- edit ---

def test_edit_changes_amount_and_meal_in_place(client):
    h = register(client)
    entry = log_food(client, h, 1, 50)
    res = client.patch(
        f"/api/diary/{entry['id']}",
        json={"expected_version": entry["version"], "quantity_g": 75, "meal": "lunch"},
        headers=h,
    )
    assert res.status_code == 200
    body = res.json()
    assert (body["id"], body["quantity_g"], body["meal"], body["food_name"]) == (entry["id"], 75, "lunch", "Oats, rolled")
    assert body["version"] == entry["version"] + 1
    assert [(e["id"], e["quantity_g"], e["meal"]) for e in day(client, h)] == [(entry["id"], 75, "lunch")]


def test_edit_recipe_entry_servings(client):
    h = register(client)
    recipe_id = add_recipe(client, "me@example.com")
    entry = client.post(
        "/api/diary",
        json={"entry_date": "2026-12-01", "meal": "breakfast", "recipe_id": recipe_id, "quantity_servings": 1},
        headers=h,
    ).json()
    res = client.patch(
        f"/api/diary/{entry['id']}", json={"expected_version": entry["version"], "quantity_servings": 1.5}, headers=h
    )
    assert res.status_code == 200
    assert res.json()["quantity_servings"] == 1.5
    wrong_kind = client.patch(
        f"/api/diary/{entry['id']}", json={"expected_version": res.json()["version"], "quantity_g": 10}, headers=h
    )
    assert wrong_kind.status_code == 422


def test_edit_rejects_wrong_kind_bad_amounts_and_empty_changes(client):
    h = register(client)
    entry = log_food(client, h, 1, 50)
    v = entry["version"]
    url = f"/api/diary/{entry['id']}"
    assert client.patch(url, json={"expected_version": v, "quantity_servings": 2}, headers=h).status_code == 422
    assert client.patch(url, json={"expected_version": v, "quantity_g": 0}, headers=h).status_code == 422
    assert client.patch(url, json={"expected_version": v, "quantity_g": -5}, headers=h).status_code == 422
    assert client.patch(url, json={"expected_version": v, "meal": "brunch"}, headers=h).status_code == 422
    assert client.patch(url, json={"expected_version": v}, headers=h).status_code == 422
    assert day(client, h)[0]["quantity_g"] == 50


def test_stale_edit_is_a_conflict(client):
    h = register(client)
    entry = log_food(client, h, 1, 50)
    url = f"/api/diary/{entry['id']}"
    assert client.patch(url, json={"expected_version": entry["version"], "quantity_g": 60}, headers=h).status_code == 200
    stale = client.patch(url, json={"expected_version": entry["version"], "quantity_g": 70}, headers=h)
    assert stale.status_code == 409
    assert day(client, h)[0]["quantity_g"] == 60


def test_cannot_edit_another_accounts_entry(client):
    mine = register(client)
    theirs = register(client, "them@example.com")
    entry = log_food(client, mine, 1, 50)
    res = client.patch(
        f"/api/diary/{entry['id']}", json={"expected_version": entry["version"], "quantity_g": 1}, headers=theirs
    )
    assert res.status_code == 404
    assert day(client, mine)[0]["quantity_g"] == 50


# --- copy a meal ---

def test_copy_one_meal_leaves_other_meals_behind(client):
    h = register(client)
    log_food(client, h, 1, 50, meal="breakfast")
    log_food(client, h, 2, 200, meal="breakfast")
    log_food(client, h, 3, 120, meal="lunch")
    res = client.post(
        "/api/diary/copy-day?source_date=2026-12-01&target_date=2026-12-02&meal=breakfast", headers=h
    )
    assert res.status_code == 201
    copied = day(client, h, "2026-12-02")
    assert sorted((e["food_id"], e["quantity_g"], e["meal"]) for e in copied) == [
        (1, 50, "breakfast"), (2, 200, "breakfast"),
    ]


def test_copy_a_meal_into_a_different_meal(client):
    h = register(client)
    log_food(client, h, 3, 120, meal="dinner")
    log_food(client, h, 1, 40, day="2026-12-02", meal="lunch")
    res = client.post(
        "/api/diary/copy-day?source_date=2026-12-01&target_date=2026-12-02&meal=dinner&target_meal=lunch",
        headers=h,
    )
    assert res.status_code == 201
    # additive: the lunch already there stays
    assert sorted((e["food_id"], e["meal"]) for e in day(client, h, "2026-12-02")) == [(1, "lunch"), (3, "lunch")]


def test_target_meal_needs_a_source_meal(client):
    h = register(client)
    log_food(client, h, 1, 50)
    res = client.post("/api/diary/copy-day?source_date=2026-12-01&target_date=2026-12-02&target_meal=lunch", headers=h)
    assert res.status_code == 422
    assert day(client, h, "2026-12-02") == []


def test_copy_whole_day_unchanged_without_meal(client):
    h = register(client)
    log_food(client, h, 1, 50, meal="breakfast")
    log_food(client, h, 3, 120, meal="lunch")
    client.post("/api/diary/copy-day?source_date=2026-12-01&target_date=2026-12-02", headers=h)
    assert sorted(e["meal"] for e in day(client, h, "2026-12-02")) == ["breakfast", "lunch"]


# --- find ---

def test_find_lists_matches_most_recent_first_with_last_date(client):
    h = register(client)
    log_food(client, h, 1, 50, day="2026-11-01")
    log_food(client, h, 1, 50, day="2026-11-20")
    log_food(client, h, 2, 200, day="2026-11-25")
    log_food(client, h, 3, 100, day="2026-11-30")
    recipe_id = add_recipe(client, "me@example.com", name="Overnight oats")
    client.post(
        "/api/diary",
        json={"entry_date": "2026-11-10", "meal": "breakfast", "recipe_id": recipe_id, "quantity_servings": 1},
        headers=h,
    )
    res = client.get("/api/diary/find?q=OATS", headers=h)
    assert res.status_code == 200
    assert [(r["kind"], r["name"], r["last_logged"], r["times_logged"]) for r in res.json()] == [
        ("food", "Oats, rolled", "2026-11-20", 2),
        ("recipe", "Overnight oats", "2026-11-10", 1),
    ]


def test_find_only_searches_this_profiles_diary(client):
    mine = register(client)
    theirs = register(client, "them@example.com")
    log_food(client, theirs, 3, 100)
    assert client.get("/api/diary/find?q=banana", headers=mine).json() == []
    log_food(client, mine, 2, 100)
    # milk is in the catalogue but never logged by this account... until now
    assert [r["name"] for r in client.get("/api/diary/find?q=milk", headers=mine).json()] == ["Milk, whole"]


def test_find_treats_wildcards_literally_and_needs_two_characters(client):
    h = register(client)
    log_food(client, h, 1, 50)
    log_food(client, h, 4, 50)
    assert [r["name"] for r in client.get("/api/diary/find?q=%25_", headers=h).json()] == ["100%_juice"]
    assert client.get("/api/diary/find?q=%25", headers=h).status_code == 422
    assert client.get("/api/diary/find?q=%20o%20", headers=h).status_code == 422
