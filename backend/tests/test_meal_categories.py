"""Custom meal categories: an account's own meals beside the four built-in
ones, shared by all its profiles, in an order the user chooses."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.meal_categories import MAX_CUSTOM_MEALS
from app.models import DiaryEntry, Food, MealPlanEntry, MealPlanTemplateEntry
from app.reference_patterns import AMINO_ACIDS

BUILTINS = ["breakfast", "lunch", "dinner", "snack"]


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
    for food_id, name in ((1, "Oats, rolled"), (2, "Milk, whole")):
        db.add(Food(id=food_id, name=name, protein_g_per_100g=12, amino_acids=dict.fromkeys(AMINO_ACIDS, 20)))
    db.commit()
    db.close()
    client = TestClient(app)
    client.session_factory = TestSession
    yield client
    app.dependency_overrides.clear()


def register(client, email="me@example.com"):
    res = client.post("/api/auth/register", json={"email": email, "password": "password123"})
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def categories(client, h):
    res = client.get("/api/meal-categories", headers=h)
    assert res.status_code == 200
    return res.json()


def add_meal(client, h, name, base_meal="snack"):
    res = client.post("/api/meal-categories", json={"name": name, "base_meal": base_meal}, headers=h)
    assert res.status_code == 201, res.text
    return res.json()


def log(client, h, meal, day="2026-12-01", profile_id=None, food_id=1):
    url = "/api/diary" + (f"?profile_id={profile_id}" if profile_id else "")
    return client.post(url, json={"entry_date": day, "meal": meal, "food_id": food_id, "quantity_g": 100}, headers=h)


def test_new_accounts_have_the_four_builtin_meals_in_order(client):
    h = register(client)
    cats = categories(client, h)
    assert [c["key"] for c in cats] == BUILTINS
    assert [c["name"] for c in cats] == ["Breakfast", "Lunch", "Dinner", "Snack"]
    assert all(c["builtin"] and c["base_meal"] == c["key"] for c in cats)


def test_a_custom_meal_can_be_created_and_logged_to(client):
    h = register(client)
    meal = add_meal(client, h, "  Pre-workout  ", base_meal="snack")
    assert meal["name"] == "Pre-workout"
    assert meal["key"] == f"custom-{meal['id']}"
    assert meal["builtin"] is False
    assert [c["key"] for c in categories(client, h)] == BUILTINS + [meal["key"]]

    res = log(client, h, meal["key"])
    assert res.status_code == 201
    assert res.json()["meal"] == meal["key"]


def test_unknown_or_other_accounts_custom_meals_are_refused(client):
    mine = register(client)
    theirs = register(client, "them@example.com")
    their_meal = add_meal(client, theirs, "Supper")

    assert log(client, mine, their_meal["key"]).status_code == 422
    assert log(client, mine, "custom-999").status_code == 422
    assert log(client, mine, "elevenses").status_code == 422  # not even a valid key


def test_names_must_be_unique_including_builtin_names(client):
    h = register(client)
    add_meal(client, h, "Supper")
    for name in ("supper", "SUPPER ", "Breakfast", "snack"):
        res = client.post("/api/meal-categories", json={"name": name, "base_meal": "dinner"}, headers=h)
        assert res.status_code == 409, name
    other = register(client, "them@example.com")
    assert client.post(
        "/api/meal-categories", json={"name": "Supper", "base_meal": "dinner"}, headers=other
    ).status_code == 201


def test_custom_meals_are_capped(client):
    h = register(client)
    for i in range(MAX_CUSTOM_MEALS):
        add_meal(client, h, f"Meal {i}")
    res = client.post("/api/meal-categories", json={"name": "One too many", "base_meal": "snack"}, headers=h)
    assert res.status_code == 409


def test_a_custom_meal_can_be_renamed_and_its_base_meal_changed(client):
    h = register(client)
    meal = add_meal(client, h, "Supper", base_meal="dinner")
    res = client.patch(f"/api/meal-categories/{meal['id']}", json={"name": "Late supper", "base_meal": "snack"}, headers=h)
    assert res.status_code == 200
    assert res.json() == {**meal, "name": "Late supper", "base_meal": "snack"}
    assert client.patch("/api/meal-categories/999", json={"name": "x"}, headers=h).status_code == 404


def test_every_meal_can_be_reordered(client):
    h = register(client)
    meal = add_meal(client, h, "Pre-workout")
    order = ["snack", meal["key"], "breakfast", "lunch", "dinner"]
    res = client.put("/api/meal-categories/order", json={"keys": order}, headers=h)
    assert res.status_code == 200
    assert [c["key"] for c in res.json()] == order
    assert [c["key"] for c in categories(client, h)] == order

    # a meal added later goes at the end
    later = add_meal(client, h, "Supper")
    assert [c["key"] for c in categories(client, h)] == order + [later["key"]]


@pytest.mark.parametrize(
    "keys",
    [
        ["breakfast", "lunch", "dinner"],  # one missing
        ["breakfast", "lunch", "dinner", "snack", "snack"],  # duplicate
        ["breakfast", "lunch", "dinner", "snack", "custom-42"],  # not on this account
    ],
)
def test_a_reorder_must_list_every_meal_once(client, keys):
    h = register(client)
    assert client.put("/api/meal-categories/order", json={"keys": keys}, headers=h).status_code == 422
    assert [c["key"] for c in categories(client, h)] == BUILTINS


def test_builtin_meals_cannot_be_renamed_or_deleted(client):
    h = register(client)
    # built-ins have no id, so there is no route that addresses one
    assert client.patch("/api/meal-categories/breakfast", json={"name": "x"}, headers=h).status_code == 422
    assert client.delete("/api/meal-categories/breakfast?move_to=lunch", headers=h).status_code == 422


def test_household_profiles_share_the_accounts_meals(client):
    h = register(client)
    meal = add_meal(client, h, "Pre-workout")
    child = client.post("/api/profiles", json={"name": "Sam"}, headers=h).json()
    assert log(client, h, meal["key"], profile_id=child["id"]).status_code == 201


def test_deleting_a_meal_moves_its_entries_everywhere_to_the_chosen_meal(client):
    h = register(client)
    meal = add_meal(client, h, "Pre-workout")
    child = client.post("/api/profiles", json={"name": "Sam"}, headers=h).json()
    own_entry = log(client, h, meal["key"]).json()
    child_entry = log(client, h, meal["key"], profile_id=child["id"]).json()
    untouched = log(client, h, "lunch").json()
    plan = client.post(
        "/api/meal-plan",
        json={"plan_date": "2026-12-07", "meal": meal["key"], "food_id": 2, "quantity_g": 50},
        headers=h,
    ).json()
    template = client.post(
        "/api/meal-plan-templates",
        json={"name": "Week", "start_date": "2026-12-07", "end_date": "2026-12-13"},
        headers=h,
    )
    assert template.status_code == 201

    res = client.delete(f"/api/meal-categories/{meal['id']}?move_to=snack", headers=h)
    assert res.status_code == 200
    assert res.json() == {"moved_entries": 4}
    assert [c["key"] for c in categories(client, h)] == BUILTINS

    db = client.session_factory()
    try:
        assert db.get(DiaryEntry, own_entry["id"]).meal == "snack"
        assert db.get(DiaryEntry, child_entry["id"]).meal == "snack"
        assert db.get(DiaryEntry, untouched["id"]).meal == "lunch"
        assert db.get(MealPlanEntry, plan["id"]).meal == "snack"
        assert {e.meal for e in db.query(MealPlanTemplateEntry).all()} == {"snack"}
        # moved entries get a new version, so a stale edit is refused
        assert db.get(DiaryEntry, own_entry["id"]).version == own_entry["version"] + 1
        assert db.get(DiaryEntry, untouched["id"]).version == untouched["version"]
    finally:
        db.close()
    stale = client.patch(
        f"/api/diary/{own_entry['id']}", json={"expected_version": own_entry["version"], "quantity_g": 80}, headers=h
    )
    assert stale.status_code == 409
    # and the deleted key can no longer be used
    assert log(client, h, meal["key"]).status_code == 422


def test_deleting_a_meal_needs_another_valid_meal_to_move_to(client):
    h = register(client)
    meal = add_meal(client, h, "Pre-workout")
    for move_to in (meal["key"], "custom-999"):
        assert client.delete(f"/api/meal-categories/{meal['id']}?move_to={move_to}", headers=h).status_code == 422
    assert client.delete(f"/api/meal-categories/{meal['id']}", headers=h).status_code == 422  # move_to missing
    assert client.delete("/api/meal-categories/999?move_to=snack", headers=h).status_code == 404
    assert meal["key"] in [c["key"] for c in categories(client, h)]


def test_deleting_one_accounts_meal_leaves_another_accounts_entries_alone(client):
    mine = register(client)
    theirs = register(client, "them@example.com")
    my_meal = add_meal(client, mine, "Supper")
    their_meal = add_meal(client, theirs, "Supper")
    assert my_meal["key"] == their_meal["key"]  # ids are per account
    their_entry = log(client, theirs, their_meal["key"]).json()

    client.delete(f"/api/meal-categories/{my_meal['id']}?move_to=dinner", headers=mine)
    db = client.session_factory()
    try:
        assert db.get(DiaryEntry, their_entry["id"]).meal == their_meal["key"]
    finally:
        db.close()


def test_editing_an_entry_and_copying_into_a_custom_meal_are_checked(client):
    h = register(client)
    meal = add_meal(client, h, "Pre-workout")
    entry = log(client, h, "breakfast").json()
    moved = client.patch(
        f"/api/diary/{entry['id']}", json={"expected_version": entry["version"], "meal": meal["key"]}, headers=h
    )
    assert moved.status_code == 200
    assert moved.json()["meal"] == meal["key"]
    bad = client.patch(
        f"/api/diary/{entry['id']}", json={"expected_version": moved.json()["version"], "meal": "custom-999"}, headers=h
    )
    assert bad.status_code == 422

    copied = client.post(
        f"/api/diary/copy-day?source_date=2026-12-01&target_date=2026-12-02&meal={meal['key']}&target_meal=lunch",
        headers=h,
    )
    assert copied.status_code == 201
    assert [e["meal"] for e in copied.json()] == ["lunch"]
    refused = client.post(
        "/api/diary/copy-day?source_date=2026-12-01&target_date=2026-12-02&meal=breakfast&target_meal=custom-999",
        headers=h,
    )
    assert refused.status_code == 422


def test_day_summary_lists_meals_in_the_accounts_order(client):
    h = register(client)
    meal = add_meal(client, h, "Pre-workout")
    client.put(
        "/api/meal-categories/order", json={"keys": [meal["key"], "dinner", "breakfast", "lunch", "snack"]}, headers=h
    )
    for m in ("breakfast", "dinner", meal["key"]):
        assert log(client, h, m).status_code == 201
    summary = client.get("/api/diary?entry_date=2026-12-01", headers=h).json()
    assert [d["meal"] for d in summary["protein_distribution"]] == [meal["key"], "dinner", "breakfast"]


def test_suggestions_accept_a_custom_meal(client):
    h = register(client)
    meal = add_meal(client, h, "Pre-workout", base_meal="breakfast")
    log(client, h, meal["key"])
    ok = client.get(f"/api/recommendations/ingredients?entry_date=2026-12-01&meal={meal['key']}", headers=h)
    assert ok.status_code == 200
    refused = client.get("/api/recommendations/ingredients?entry_date=2026-12-01&meal=custom-999", headers=h)
    assert refused.status_code == 422


def test_custom_meals_are_in_the_data_export(client):
    h = register(client)
    meal = add_meal(client, h, "Pre-workout")
    export = client.get("/api/account/export", headers=h).json()
    settings = export["account"]["meal_settings"]
    assert settings["custom"] == [{"id": meal["id"], "name": "Pre-workout", "base_meal": "snack"}]


def test_the_account_lock_reads_meal_settings_afresh(tmp_path):
    """A request has usually loaded its User already (signing in). Taking
    the lock must return the row as read under the lock, or a meal
    deleted while the request waited would still look present."""
    from app.meal_categories import lock_account
    from app.models import User

    engine = create_engine(f"sqlite:///{tmp_path / 'lock.db'}")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    with Session() as setup:
        setup.add(User(id=1, email="me@example.com", password_hash="x", meal_settings={"custom": [{"id": 1}]}))
        setup.commit()

    request = Session()
    try:
        # loaded at sign-in; kept referenced, as get_current_user's result is
        # (the identity map is weak, so an unreferenced copy would be dropped)
        signed_in = request.get(User, 1)
        assert signed_in.meal_settings == {"custom": [{"id": 1}]}
        with Session() as other:  # a delete commits meanwhile
            other.get(User, 1).meal_settings = {"custom": []}
            other.commit()
        locked = lock_account(request, 1, exclusive=False)
        assert locked is signed_in
        assert locked.meal_settings == {"custom": []}
    finally:
        request.close()
        engine.dispose()


@pytest.fixture
def lock_order(client, monkeypatch):
    """Records, in order, each account lock taken for copied meal keys and
    each read of a table whose rows carry meal keys."""
    from sqlalchemy import event

    import app.meal_categories as meal_categories_module

    events: list[str] = []
    real_lock = meal_categories_module.lock_account

    def spy(db, user_id, *, exclusive):
        events.append("lock")
        return real_lock(db, user_id, exclusive=exclusive)

    monkeypatch.setattr(meal_categories_module, "lock_account", spy)
    engine = client.session_factory.kw["bind"]

    def on_execute(conn, cursor, statement, params, context, executemany):
        lowered = statement.lower()
        if lowered.startswith("select"):
            for table in ("meal_plan_template_entries", "meal_plan_entries", "diary_entries"):
                if f"from {table}" in lowered:
                    events.append(f"read {table}")
                    break

    event.listen(engine, "before_cursor_execute", on_execute)
    yield events
    event.remove(engine, "before_cursor_execute", on_execute)


def _locked_before_reading(events, table):
    reads = [i for i, e in enumerate(events) if e == f"read {table}"]
    return bool(reads) and "lock" in events[: reads[0]]


def test_copying_stored_meal_keys_locks_the_account_first(client, lock_order):
    h = register(client)
    meal = add_meal(client, h, "Pre-workout")
    log(client, h, meal["key"])
    plan = client.post(
        "/api/meal-plan",
        json={"plan_date": "2026-12-07", "meal": meal["key"], "food_id": 2, "quantity_g": 50},
        headers=h,
    ).json()

    lock_order.clear()
    assert client.post("/api/diary/copy-day?source_date=2026-12-01&target_date=2026-12-02", headers=h).status_code == 201
    assert _locked_before_reading(lock_order, "diary_entries")

    lock_order.clear()
    template = client.post(
        "/api/meal-plan-templates", json={"name": "Week", "start_date": "2026-12-07", "end_date": "2026-12-13"}, headers=h
    ).json()
    assert _locked_before_reading(lock_order, "meal_plan_entries")

    lock_order.clear()
    applied = client.post(f"/api/meal-plan-templates/{template['id']}/apply?start_date=2026-12-14", headers=h)
    assert applied.status_code == 201
    assert _locked_before_reading(lock_order, "meal_plan_template_entries")

    lock_order.clear()
    assert client.post(f"/api/meal-plan/{plan['id']}/mark-eaten", headers=h).status_code == 201
    assert _locked_before_reading(lock_order, "meal_plan_entries")
