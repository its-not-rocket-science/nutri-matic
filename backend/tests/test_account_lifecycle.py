"""Self-service data export and account deletion (privacy audit step 6).

SQLite enforces foreign keys here (PRAGMA foreign_keys=ON), as Postgres
does in production, so a row the deletion forgets makes the test fail.
"""

import json
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.account_protection as protection
from app.account_lifecycle import AccountNotDeletable, build_account_export, delete_account
from app.auth import hash_password
from app.database import Base, get_db
from app.main import app
from app.models import (
    ApiKey,
    ClinicianClientLink,
    ClinicianNote,
    Collection,
    CollectionRecipe,
    DiaryEntry,
    DiaryMealTemplate,
    DiaryMealTemplateItem,
    DiarySnapshot,
    DietaryConstraint,
    Food,
    FoodPrice,
    MealPlanEntry,
    MealPlanTemplate,
    MealPlanTemplateEntry,
    MedicalRecommendationAcknowledgement,
    Profile,
    ProfileGoal,
    Recipe,
    RecipeComment,
    RecipeIngredient,
    RecipeIngredientProvenance,
    RecipeRating,
    RecipeShare,
    RecipeTag,
    RobustnessResult,
    SavedFilterPreset,
    User,
    WeightLog,
)
from app.reference_patterns import AMINO_ACIDS

PASSWORD = "password123"
TODAY = date(2026, 12, 1)


def _engine():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_connection, _record):
        dbapi_connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(bind=engine)
    return engine


@pytest.fixture
def Session():
    return sessionmaker(bind=_engine())


@pytest.fixture
def db(Session):
    session = Session()
    yield session
    session.close()


@pytest.fixture
def client(Session):
    def override_get_db():
        session = Session()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()


def add_foods(db):
    for food_id, name in ((1, "Oats"), (2, "Milk")):
        db.add(Food(id=food_id, name=name, protein_g_per_100g=10, amino_acids=dict.fromkeys(AMINO_ACIDS, 5)))
    db.flush()


def make_user(db, email, *, is_demo=False) -> User:
    user = User(
        email=email,
        password_hash=hash_password(PASSWORD),
        is_demo=is_demo,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1) if is_demo else None,
    )
    db.add(user)
    db.flush()
    profile = Profile(user_id=user.id, name="Me", is_account_owner=True)
    db.add(profile)
    db.flush()
    return user


def owner_profile_id(db, user) -> int:
    return db.query(Profile.id).filter(Profile.user_id == user.id).scalar()


def populate_every_table(db, user, other):
    """One row in every table that hangs off `user`, plus the ways another
    account can be tied to them."""
    pid = owner_profile_id(db, user)
    db.add(ProfileGoal(profile_id=pid, goal="budget", priority=1))
    db.add(MedicalRecommendationAcknowledgement(profile_id=pid, policy_version=1))

    recipe = Recipe(user_id=user.id, name="Porridge", servings=2)
    other_recipe = Recipe(user_id=other.id, name="Other's recipe", servings=1)
    db.add_all([recipe, other_recipe])
    db.flush()
    ingredient = RecipeIngredient(recipe_id=recipe.id, food_id=1, quantity_g=100)
    db.add(ingredient)
    db.add(RecipeIngredient(recipe_id=recipe.id, food_id=2, quantity_g=300))
    db.flush()
    db.add(RecipeIngredientProvenance(recipe_ingredient_id=ingredient.id, raw_text="100g oats"))
    db.add(RecipeTag(recipe_id=recipe.id, tag="breakfast"))
    db.add(RecipeShare(recipe_id=recipe.id, shared_with_user_id=other.id))
    db.add(RecipeShare(recipe_id=other_recipe.id, shared_with_user_id=user.id))
    db.add(RobustnessResult(
        recipe_id=recipe.id, model_version="v1", simulation_count=100, random_seed=1,
        metrics={}, overall_explanation="ok",
    ))
    db.add(RecipeRating(recipe_id=other_recipe.id, user_id=user.id, rating=5))
    db.add(RecipeComment(recipe_id=other_recipe.id, user_id=user.id, body="my comment"))
    db.add(RecipeRating(recipe_id=recipe.id, user_id=other.id, rating=4))
    db.add(RecipeComment(recipe_id=recipe.id, user_id=other.id, body="other person's comment"))

    collection = Collection(user_id=user.id, name="Mine")
    other_collection = Collection(user_id=other.id, name="Theirs")
    db.add_all([collection, other_collection])
    db.flush()
    db.add(CollectionRecipe(collection_id=collection.id, recipe_id=other_recipe.id))
    db.add(CollectionRecipe(collection_id=other_collection.id, recipe_id=recipe.id))

    db.add(DiaryEntry(user_id=user.id, profile_id=pid, entry_date=TODAY, meal="lunch", food_id=1, quantity_g=50))
    db.add(DiaryEntry(user_id=user.id, profile_id=pid, entry_date=TODAY, meal="breakfast",
                      recipe_id=recipe.id, quantity_servings=1))
    db.add(DiarySnapshot(user_id=user.id, profile_id=pid, entry_date=TODAY, summary_json={},
                         drv_methodology_version="v1", scoring_methodology_version="v1"))
    db.add(MealPlanEntry(user_id=user.id, profile_id=pid, plan_date=TODAY, meal="lunch", food_id=1, quantity_g=100))
    db.add(WeightLog(user_id=user.id, profile_id=pid, log_date=TODAY, weight_kg=70))
    db.add(FoodPrice(user_id=user.id, food_id=1, package_price=1.0, package_quantity_g=100))
    db.add(SavedFilterPreset(user_id=user.id, name="preset", scope="food", filters=[]))
    db.add(DietaryConstraint(user_id=user.id, category="allergy", tag="peanuts"))
    db.add(ApiKey(user_id=user.id, name="key", key_hash="secret-key-hash", key_prefix="nm_ab"))

    mp_template = MealPlanTemplate(user_id=user.id, name="Week")
    diary_template = DiaryMealTemplate(user_id=user.id, name="Usual breakfast")
    db.add_all([mp_template, diary_template])
    db.flush()
    db.add(MealPlanTemplateEntry(template_id=mp_template.id, day_offset=0, meal="lunch",
                                 recipe_id=recipe.id, quantity_servings=1))
    db.add(DiaryMealTemplateItem(template_id=diary_template.id, food_id=1, quantity_g=40))

    # user as client of `other`, and as clinician of an invitee
    db.add(ClinicianClientLink(clinician_user_id=other.id, client_user_id=user.id, status="active"))
    db.add(ClinicianClientLink(clinician_user_id=user.id, status="pending", invite_email="invitee@example.com",
                               invite_token="secret-invite-token"))
    db.add(ClinicianNote(clinician_user_id=other.id, client_user_id=user.id, note_text="note about the user"))
    db.add(ClinicianNote(clinician_user_id=user.id, client_user_id=other.id, note_text="note by the user"))
    db.flush()
    return recipe


# --- deletion ---

def test_deletion_removes_every_dependent_row_with_foreign_keys_enforced(db):
    add_foods(db)
    user = make_user(db, "leaving@example.com")
    other = make_user(db, "staying@example.com")
    populate_every_table(db, user, other)
    db.add(WeightLog(user_id=other.id, profile_id=owner_profile_id(db, other), log_date=TODAY, weight_kg=80))
    db.commit()
    user_id, other_id = user.id, other.id

    delete_account(db, user)

    assert db.get(User, user_id) is None
    for model in (Profile, Recipe, Collection, DiaryEntry, DiarySnapshot, MealPlanEntry, WeightLog,
                  FoodPrice, SavedFilterPreset, DietaryConstraint, ApiKey, MealPlanTemplate, DiaryMealTemplate,
                  RecipeRating, RecipeComment):
        assert db.query(model).filter(model.user_id == user_id).count() == 0, model.__name__
    assert db.query(RecipeShare).filter(RecipeShare.shared_with_user_id == user_id).count() == 0
    assert db.query(ClinicianClientLink).filter(
        (ClinicianClientLink.client_user_id == user_id) | (ClinicianClientLink.clinician_user_id == user_id)
    ).count() == 0
    assert db.query(ClinicianNote).count() == 0
    # rows left on someone else's things are gone; the things themselves stay
    assert db.query(RecipeRating).count() == 0
    assert db.query(RecipeComment).count() == 0
    assert db.query(CollectionRecipe).count() == 0
    assert db.get(User, other_id) is not None
    assert db.query(Recipe).filter(Recipe.user_id == other_id).count() == 1
    assert db.query(Collection).filter(Collection.user_id == other_id).count() == 1
    assert db.query(WeightLog).filter(WeightLog.user_id == other_id).count() == 1


def test_other_peoples_entries_for_a_deleted_recipe_become_its_ingredients(db):
    add_foods(db)
    user = make_user(db, "leaving@example.com")
    other = make_user(db, "staying@example.com")
    recipe = Recipe(user_id=user.id, name="Porridge", servings=4)
    db.add(recipe)
    db.flush()
    db.add_all([
        RecipeIngredient(recipe_id=recipe.id, food_id=1, quantity_g=200),
        RecipeIngredient(recipe_id=recipe.id, food_id=2, quantity_g=400),
        RecipeShare(recipe_id=recipe.id, shared_with_user_id=other.id),
    ])
    other_pid = owner_profile_id(db, other)
    db.add(DiaryEntry(user_id=other.id, profile_id=other_pid, entry_date=TODAY, meal="breakfast",
                      recipe_id=recipe.id, quantity_servings=2))
    db.add(MealPlanEntry(user_id=other.id, profile_id=other_pid, plan_date=TODAY, meal="dinner",
                         recipe_id=recipe.id, quantity_servings=1))
    mp_template = MealPlanTemplate(user_id=other.id, profile_id=other_pid, name="Theirs")
    diary_template = DiaryMealTemplate(user_id=other.id, profile_id=other_pid, name="Theirs")
    db.add_all([mp_template, diary_template])
    db.flush()
    db.add(MealPlanTemplateEntry(template_id=mp_template.id, day_offset=3, meal="lunch",
                                 recipe_id=recipe.id, quantity_servings=0.5))
    db.add(DiaryMealTemplateItem(template_id=diary_template.id, recipe_id=recipe.id, quantity_servings=4))
    # the deleting user's own entry for their own recipe is simply deleted
    db.add(DiaryEntry(user_id=user.id, profile_id=owner_profile_id(db, user), entry_date=TODAY, meal="lunch",
                      recipe_id=recipe.id, quantity_servings=1))
    db.commit()
    other_id, mp_template_id, diary_template_id = other.id, mp_template.id, diary_template.id

    counts = delete_account(db, user)

    assert counts["converted_recipe_references"] == 4

    def amounts(rows):
        return sorted((r.food_id, r.quantity_g, r.recipe_id, r.quantity_servings) for r in rows)

    diary = db.query(DiaryEntry).filter(DiaryEntry.user_id == other_id).all()
    assert amounts(diary) == [(1, 100.0, None, None), (2, 200.0, None, None)]
    assert {(r.entry_date, r.meal, r.profile_id) for r in diary} == {(TODAY, "breakfast", other_pid)}

    plan = db.query(MealPlanEntry).filter(MealPlanEntry.user_id == other_id).all()
    assert amounts(plan) == [(1, 50.0, None, None), (2, 100.0, None, None)]
    assert {(r.plan_date, r.meal) for r in plan} == {(TODAY, "dinner")}

    mp_entries = db.query(MealPlanTemplateEntry).filter(MealPlanTemplateEntry.template_id == mp_template_id).all()
    assert amounts(mp_entries) == [(1, 25.0, None, None), (2, 50.0, None, None)]
    assert {(r.day_offset, r.meal) for r in mp_entries} == {(3, "lunch")}

    items = db.query(DiaryMealTemplateItem).filter(DiaryMealTemplateItem.template_id == diary_template_id).all()
    assert amounts(items) == [(1, 200.0, None, None), (2, 400.0, None, None)]

    assert db.query(DiaryEntry).filter(DiaryEntry.recipe_id.isnot(None)).count() == 0


def test_deletion_locks_the_user_and_their_recipes_before_scanning(db):
    """SQLite has no row locks, so check the SQL PostgreSQL would get: the
    user and owned-recipe rows are selected FOR UPDATE, so a concurrent
    entry for one of those recipes either commits first (and is converted)
    or fails after the deletion, never lost in between."""
    from sqlalchemy.dialects import postgresql

    from app.account_lifecycle import _lock_owned_recipes_query, _lock_user_query

    for query in (_lock_user_query(db, 1), _lock_owned_recipes_query(db, 1)):
        sql = str(query.statement.compile(dialect=postgresql.dialect()))
        assert sql.rstrip().endswith("FOR UPDATE"), sql


def test_locks_are_taken_before_any_reference_is_read(db, monkeypatch):
    import app.account_lifecycle as lifecycle

    add_foods(db)
    user = make_user(db, "leaving@example.com")
    db.commit()
    order = []
    real_user, real_recipes = lifecycle._lock_user_query, lifecycle._lock_owned_recipes_query
    monkeypatch.setattr(lifecycle, "_lock_user_query", lambda *a: order.append("user") or real_user(*a))
    monkeypatch.setattr(lifecycle, "_lock_owned_recipes_query",
                        lambda *a: order.append("recipes") or real_recipes(*a))
    import app.recipe_references as references

    original_convert = references._convert_rows
    monkeypatch.setattr(references, "_convert_rows", lambda *a: order.append("scan") or original_convert(*a))
    recipe = Recipe(user_id=user.id, name="Porridge", servings=1)
    db.add(recipe)
    db.commit()

    delete_account(db, user)
    assert order[:2] == ["user", "recipes"]
    assert "scan" in order[2:]


def test_system_account_is_not_deletable(db):
    user = make_user(db, "system@example.com")
    user.is_system = True
    db.commit()
    with pytest.raises(AccountNotDeletable):
        delete_account(db, user)
    assert db.get(User, user.id) is not None


def test_every_table_tied_to_a_user_is_known_to_the_deletion():
    """A new table that references users (directly or through another
    user-owned table) must be added to demo_purge._delete_batch and to
    account_lifecycle.build_account_export; then add it here."""
    covered = {
        "users", "profiles", "dietary_constraints", "profile_goals", "medical_recommendation_acknowledgements",
        "recipes", "recipe_ingredients", "recipe_ingredient_provenance", "recipe_shares", "recipe_ratings",
        "recipe_comments", "recipe_tags", "collections", "collection_recipes", "robustness_results",
        "diary_entries", "diary_snapshots", "api_keys", "clinician_client_links", "clinician_notes",
        "meal_plan_entries", "food_prices", "meal_plan_templates", "meal_plan_template_entries",
        "diary_meal_templates", "diary_meal_template_items", "weight_logs", "saved_filter_presets",
    }
    tied = {"users"}
    changed = True
    while changed:
        changed = False
        for table in Base.metadata.sorted_tables:
            if table.name in tied:
                continue
            if any(fk.column.table.name in tied for fk in table.foreign_keys):
                tied.add(table.name)
                changed = True
    assert tied == covered


# --- export ---

def test_export_contains_own_data_and_nothing_secret_or_written_by_others(db):
    add_foods(db)
    user = make_user(db, "me@example.com")
    other = make_user(db, "someone@example.com")
    populate_every_table(db, user, other)
    db.commit()

    data = build_account_export(db, user)
    raw = json.dumps(data)

    assert data["account"]["email"] == "me@example.com"
    assert "password_hash" not in raw
    assert "secret-key-hash" not in raw
    assert "secret-invite-token" not in raw
    assert "other person's comment" not in raw
    assert "note about the user" not in raw
    assert [n["note_text"] for n in data["clinician_notes_written"]] == ["note by the user"]

    recipe = data["recipes"][0]
    assert recipe["name"] == "Porridge"
    assert [(i["food_name"], i["quantity_g"]) for i in recipe["ingredients"]] == [("Oats", 100), ("Milk", 300)]
    assert recipe["ingredients"][0]["provenance"]["raw_text"] == "100g oats"
    assert recipe["tags"] == ["breakfast"]
    # the address the user typed to share it; no other address appears
    assert [s["email"] for s in recipe["shared_with"]] == ["someone@example.com"]
    assert data["recipes_shared_with_me"][0]["recipe_name"] == "Other's recipe"
    assert "owner_email" not in raw

    assert len(data["profiles"]) == 1
    assert data["profiles"][0]["goals"][0]["goal"] == "budget"
    assert len(data["profiles"][0]["medical_recommendation_acknowledgements"]) == 1
    assert {e["meal"] for e in data["diary_entries"]} == {"lunch", "breakfast"}
    assert any(e.get("recipe_name") == "Porridge" for e in data["diary_entries"])
    assert data["diary_entries"][0]["food_name"] == "Oats"
    for key in ("diary_snapshots", "meal_plan_entries", "weight_logs", "food_prices", "saved_filter_presets",
                "dietary_constraints", "api_keys", "recipe_ratings", "recipe_comments", "collections",
                "meal_plan_templates", "diary_meal_templates", "clinician_links_as_client",
                "clinician_links_as_clinician"):
        assert len(data[key]) == 1, key
    assert data["api_keys"][0]["key_prefix"] == "nm_ab"
    assert data["recipe_comments"][0]["body"] == "my comment"
    assert data["meal_plan_templates"][0]["entries"][0]["recipe_name"] == "Porridge"
    assert data["diary_meal_templates"][0]["items"][0]["quantity_g"] == 40
    assert data["collections"][0]["recipes"] == [{"recipe_id": data["recipes_shared_with_me"][0]["recipe_id"],
                                                  "recipe_name": "Other's recipe"}]
    assert data["clinician_links_as_clinician"][0]["invite_email"] == "invitee@example.com"


def test_export_of_another_account_has_none_of_this_ones_data(db):
    add_foods(db)
    user = make_user(db, "me@example.com")
    other = make_user(db, "someone@example.com")
    populate_every_table(db, user, other)
    db.commit()

    data = build_account_export(db, other)
    # they shared their own recipe with this user, so the address they
    # typed appears there, and nowhere else
    assert [s["email"] for s in data["recipes"][0]["shared_with"]] == ["me@example.com"]
    data["recipes"][0]["shared_with"] = []
    raw = json.dumps(data)
    assert "me@example.com" not in raw
    assert "my comment" not in raw
    assert "Porridge" in raw  # shared with them, so they see its name
    assert "note about the user" in raw  # they wrote it
    assert "note by the user" not in raw


# --- API ---

def register(client, email):
    res = client.post("/api/auth/register", json={"email": email, "password": PASSWORD})
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_export_endpoint_is_a_private_download(client):
    headers = register(client, "me@example.com")
    res = client.get("/api/account/export", headers=headers)
    assert res.status_code == 200
    assert res.headers["content-disposition"].startswith('attachment; filename="nutri-matic-export-')
    assert res.headers["cache-control"] == "no-store"
    body = res.json()
    assert body["account"]["email"] == "me@example.com"
    assert body["format_version"] == 1
    assert "password_hash" not in res.text


def test_export_and_delete_need_a_session(client):
    assert client.get("/api/account/export").status_code in (401, 403)
    assert client.post("/api/account/delete", json={"password": PASSWORD}).status_code in (401, 403)


def test_export_is_rate_limited_per_account(client, monkeypatch):
    monkeypatch.setattr(protection, "EXPORT_PER_ACCOUNT_LIMIT", 2)
    mine = register(client, "me@example.com")
    theirs = register(client, "them@example.com")
    assert client.get("/api/account/export", headers=mine).status_code == 200
    assert client.get("/api/account/export", headers=mine).status_code == 200
    limited = client.get("/api/account/export", headers=mine)
    assert limited.status_code == 429
    assert "Retry-After" in limited.headers
    assert client.get("/api/account/export", headers=theirs).status_code == 200


def test_delete_needs_the_right_password_then_ends_the_account(client):
    headers = register(client, "me@example.com")
    wrong = client.post("/api/account/delete", json={"password": "not-it"}, headers=headers)
    assert wrong.status_code == 403
    assert client.get("/api/account", headers=headers).status_code == 200

    assert client.post("/api/account/delete", json={"password": PASSWORD}, headers=headers).status_code == 204
    assert client.get("/api/account", headers=headers).status_code == 401
    login = client.post("/api/auth/login", json={"email": "me@example.com", "password": PASSWORD})
    assert login.status_code == 401
    # the address is free again
    register(client, "me@example.com")


def test_wrong_passwords_are_throttled_per_account(client, monkeypatch):
    monkeypatch.setattr(protection, "DELETE_PASSWORD_FAILURE_LIMIT", 2)
    headers = register(client, "me@example.com")
    for _ in range(2):
        assert client.post("/api/account/delete", json={"password": "nope"}, headers=headers).status_code == 403
    # over budget: refused even with the right password, and nothing deleted
    assert client.post("/api/account/delete", json={"password": PASSWORD}, headers=headers).status_code == 429
    assert client.get("/api/account", headers=headers).status_code == 200


def test_demo_accounts_are_refused(client):
    res = client.post("/api/auth/demo")
    assert res.status_code == 201
    headers = {"Authorization": f"Bearer {res.json()['access_token']}"}
    refused = client.post("/api/account/delete", json={"password": PASSWORD}, headers=headers)
    assert refused.status_code == 403
    assert "automatically" in refused.json()["detail"]
