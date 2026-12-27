import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import Food, FoodNutrient
from app.reference_patterns import AMINO_ACIDS
from app.routers.diary import _rank_foods_by_nutrient


@pytest.fixture
def client():
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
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
    beef = Food(id=1, name="Beef, ground, cooked", protein_g_per_100g=26, amino_acids=dict.fromkeys(AMINO_ACIDS, 20))
    oj = Food(id=2, name="Orange juice, raw", protein_g_per_100g=0.7, amino_acids=dict.fromkeys(AMINO_ACIDS, None))
    db.add_all([beef, oj])
    db.flush()
    db.add_all(
        [
            FoodNutrient(food_id=1, nutrient_key="iron", amount_per_100g=2.0),
            FoodNutrient(food_id=1, nutrient_key="calcium", amount_per_100g=10.0),
            FoodNutrient(food_id=1, nutrient_key="phosphorus", amount_per_100g=200.0),
            FoodNutrient(food_id=1, nutrient_key="sodium", amount_per_100g=70.0),
            FoodNutrient(food_id=1, nutrient_key="potassium", amount_per_100g=318.0),
            FoodNutrient(food_id=2, nutrient_key="iron", amount_per_100g=0.2),
            FoodNutrient(food_id=2, nutrient_key="vitamin_c", amount_per_100g=50.0),
            FoodNutrient(food_id=2, nutrient_key="calcium", amount_per_100g=11.0),
            FoodNutrient(food_id=2, nutrient_key="phosphorus", amount_per_100g=17.0),
            FoodNutrient(food_id=2, nutrient_key="potassium", amount_per_100g=200.0),
        ]
    )
    db.commit()
    db.close()

    yield TestClient(app)
    app.dependency_overrides.clear()


def register_and_token(client, email, password="password123"):
    res = client.post("/api/auth/register", json={"email": email, "password": password})
    return res.json()["access_token"]


def auth_headers(token):
    return {"Authorization": f"Bearer {token}"}


def set_owner_bio(client, token, **fields):
    """Sets bio fields on the caller's owner profile — bio/dietary fields
    moved from the account (/api/profile) to per-individual profiles
    (/api/profiles/{id}) with the household-profiles feature."""
    profiles = client.get("/api/profiles", headers=auth_headers(token)).json()
    owner = next(p for p in profiles if p["is_account_owner"])
    payload = {
        "name": owner["name"], "sex": None, "birth_year": None, "activity_level": None,
        "is_pregnant": False, "is_lactating": False, "weight_kg": None, "height_cm": None,
        **fields,
    }
    return client.put(f"/api/profiles/{owner['id']}", json=payload, headers=auth_headers(token))


def test_day_summary_includes_iron_bioavailability_and_calcium_phosphorus(client):
    token = register_and_token(client, "a@example.com")
    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-20", "meal": "breakfast", "food_id": 1, "quantity_g": 100},
        headers=auth_headers(token),
    )
    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-20", "meal": "breakfast", "food_id": 2, "quantity_g": 200},
        headers=auth_headers(token),
    )

    res = client.get("/api/diary?entry_date=2026-07-20", headers=auth_headers(token))
    assert res.status_code == 200
    body = res.json()

    assert len(body["iron_bioavailability"]) == 1
    breakfast = body["iron_bioavailability"][0]
    assert breakfast["meal"] == "breakfast"
    # 100g beef @ 2mg/100g = 2mg total, 40% heme -> 0.8mg heme, 1.2mg non-heme (estimated)
    # 200g OJ @ 0.2mg/100g = 0.4mg, all non-heme (plant, not estimated)
    assert breakfast["heme_iron_mg"] == pytest.approx(0.8)
    assert breakfast["non_heme_iron_mg"] == pytest.approx(1.6)
    assert breakfast["vitamin_c_mg"] == pytest.approx(100.0)  # 200g @ 50mg/100g
    assert breakfast["non_heme_absorption_tier"] == "enhanced"
    assert breakfast["iron_split_source"] == "estimated"
    assert breakfast["absorbed_heme_mg"] == pytest.approx(0.2)  # 25% of 0.8

    cp = body["calcium_phosphorus"]
    assert cp is not None
    # calcium: 100g beef @10 + 200g OJ @11*2=22 -> 10+22=32; phosphorus: 200 + 34 = 234
    assert cp["calcium_mg"] == pytest.approx(32.0)
    assert cp["phosphorus_mg"] == pytest.approx(234.0)


def test_day_summary_includes_absorbed_protein_total(client):
    token = register_and_token(client, "a@example.com")
    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-20", "meal": "breakfast", "food_id": 1, "quantity_g": 100},
        headers=auth_headers(token),
    )

    res = client.get("/api/diary?entry_date=2026-07-20", headers=auth_headers(token))
    absorbed = res.json()["absorbed_protein"]
    assert absorbed is not None
    assert absorbed["total_protein_g"] == pytest.approx(26.0)  # 100g beef @ 26g/100g
    # fixture's beef has no digestibility_diaas/pdcaas set
    assert absorbed["diaas_absorbed_g"] is None
    assert absorbed["pdcaas_absorbed_g"] is None
    # profile incomplete (no weight/birth_year/activity_level set)
    assert absorbed["target_g"] is None
    assert absorbed["diaas_percent_drv"] is None
    assert absorbed["pdcaas_percent_drv"] is None


def test_absorbed_protein_none_when_nothing_logged(client):
    token = register_and_token(client, "a@example.com")
    res = client.get("/api/diary?entry_date=2026-07-20", headers=auth_headers(token))
    assert res.json()["absorbed_protein"] is None


def test_absorbed_protein_percent_drv_with_complete_profile(client):
    token = register_and_token(client, "a@example.com")
    set_owner_bio(
        client, token,
        sex="male", birth_year=1990, activity_level="sedentary", weight_kg=70, height_cm=175,
    )

    db = next(app.dependency_overrides[get_db]())
    chicken = Food(
        id=3, name="Chicken, cooked", protein_g_per_100g=25,
        amino_acids=dict.fromkeys(AMINO_ACIDS, 20),
        digestibility_diaas=dict.fromkeys(AMINO_ACIDS, 0.9),
        digestibility_pdcaas=0.92,
    )
    db.add(chicken)
    db.commit()
    db.close()

    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-20", "meal": "lunch", "food_id": 3, "quantity_g": 100},
        headers=auth_headers(token),
    )

    res = client.get("/api/diary?entry_date=2026-07-20", headers=auth_headers(token))
    absorbed = res.json()["absorbed_protein"]
    assert absorbed["total_protein_g"] == pytest.approx(25.0)
    assert absorbed["diaas_absorbed_g"] == pytest.approx(25.0 * 0.9)
    assert absorbed["pdcaas_absorbed_g"] == pytest.approx(25.0 * 0.92)
    assert absorbed["target_g"] == pytest.approx(56.0)  # sedentary, 70kg: 0.8 * 70
    assert absorbed["diaas_percent_drv"] == pytest.approx(25.0 * 0.9 / 56.0 * 100)
    assert absorbed["pdcaas_percent_drv"] == pytest.approx(25.0 * 0.92 / 56.0 * 100)


def test_day_summary_nutrients_includes_personalized_protein_target(client):
    token = register_and_token(client, "a@example.com")
    set_owner_bio(
        client, token,
        sex="male", birth_year=1990, activity_level="sedentary", weight_kg=70, height_cm=175,
    )

    db = next(app.dependency_overrides[get_db]())
    db.add(FoodNutrient(food_id=1, nutrient_key="protein", amount_per_100g=26.0))  # matches beef's protein_g_per_100g
    db.commit()
    db.close()

    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-20", "meal": "breakfast", "food_id": 1, "quantity_g": 100},
        headers=auth_headers(token),
    )

    res = client.get("/api/diary?entry_date=2026-07-20", headers=auth_headers(token))
    protein = next(n for n in res.json()["nutrients"] if n["key"] == "protein")
    assert protein["amount"] == pytest.approx(26.0)
    assert protein["adult_drv"] == pytest.approx(56.0)  # sedentary, 70kg: 0.8 * 70
    assert protein["percent_drv"] == pytest.approx(26.0 / 56.0 * 100)
    assert protein["drv_confidence"] == "personalized_calculation"


def test_day_summary_omits_iron_bioavailability_for_meals_with_no_iron(client):
    token = register_and_token(client, "a@example.com")
    no_iron_food_id = client.post(
        "/api/foods",
        json={
            "name": "Water, plain",
            "protein_g_per_100g": 0,
            "amino_acids": dict.fromkeys(AMINO_ACIDS),
        },
    ).json()["id"]

    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-21", "meal": "snack", "food_id": no_iron_food_id, "quantity_g": 250},
        headers=auth_headers(token),
    )

    res = client.get("/api/diary?entry_date=2026-07-21", headers=auth_headers(token))
    assert res.status_code == 200
    assert res.json()["iron_bioavailability"] == []


def test_trends_averages_over_logged_days_grouped_by_week(client):
    token = register_and_token(client, "a@example.com")
    # 2026-07-13 (Mon) and 2026-07-14 (Tue) are the same week; 2026-07-20 is the next week
    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-13", "meal": "breakfast", "food_id": 1, "quantity_g": 100},
        headers=auth_headers(token),
    )
    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-14", "meal": "breakfast", "food_id": 1, "quantity_g": 300},
        headers=auth_headers(token),
    )
    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-20", "meal": "breakfast", "food_id": 1, "quantity_g": 100},
        headers=auth_headers(token),
    )

    res = client.get(
        "/api/diary/trends?start_date=2026-07-13&end_date=2026-07-20&group_by=week", headers=auth_headers(token)
    )
    assert res.status_code == 200
    body = res.json()
    assert body["group_by"] == "week"
    assert len(body["buckets"]) == 2

    week1 = body["buckets"][0]
    assert week1["bucket_start"] == "2026-07-13"
    assert week1["bucket_end"] == "2026-07-19"
    assert week1["logged_days"] == 2
    iron = next(n for n in week1["nutrients"] if n["key"] == "iron")
    # (100g@2mg/100g=2mg) + (300g@2mg/100g=6mg) averaged over 2 logged days = 4mg
    assert iron["avg_amount"] == pytest.approx(4.0)

    week2 = body["buckets"][1]
    assert week2["logged_days"] == 1
    iron2 = next(n for n in week2["nutrients"] if n["key"] == "iron")
    assert iron2["avg_amount"] == pytest.approx(2.0)


def test_trends_scoped_to_date_range_and_user(client):
    token = register_and_token(client, "a@example.com")
    other_token = register_and_token(client, "b@example.com")
    client.post(
        "/api/diary",
        json={"entry_date": "2026-01-01", "meal": "breakfast", "food_id": 1, "quantity_g": 100},
        headers=auth_headers(token),
    )
    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-13", "meal": "breakfast", "food_id": 1, "quantity_g": 100},
        headers=auth_headers(other_token),
    )

    res = client.get(
        "/api/diary/trends?start_date=2026-07-01&end_date=2026-07-31&group_by=month", headers=auth_headers(token)
    )
    assert res.status_code == 200
    assert res.json()["buckets"] == []


def test_gap_suggestions_picks_worst_percent_drv_and_ranks_foods(client):
    token = register_and_token(client, "a@example.com")
    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-13", "meal": "breakfast", "food_id": 1, "quantity_g": 100},
        headers=auth_headers(token),
    )
    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-13", "meal": "lunch", "food_id": 2, "quantity_g": 100},
        headers=auth_headers(token),
    )

    # totals: calcium 21mg/700 = 3%, phosphorus 217mg/550 = 39.5%, iron 2.2mg/14.8 = 14.9%,
    # vitamin_c 50mg/40 = 125% — calcium is the worst (lowest %DRV) gap
    res = client.get("/api/diary/gap-suggestions?entry_date=2026-07-13", headers=auth_headers(token))
    assert res.status_code == 200
    body = res.json()
    assert body["nutrient_key"] == "calcium"
    assert len(body["foods"]) == 2
    # oj's 11mg/100g calcium beats beef's 10mg/100g
    assert body["foods"][0]["food_name"] == "Orange juice, raw"
    assert body["foods"][0]["amount_per_100g"] == 11.0
    assert body["foods"][1]["food_name"] == "Beef, ground, cooked"


def test_gap_suggestions_none_when_nothing_logged(client):
    token = register_and_token(client, "a@example.com")
    res = client.get("/api/diary/gap-suggestions?entry_date=2026-07-13", headers=auth_headers(token))
    assert res.status_code == 200
    assert res.json() is None


def test_gap_suggestions_scoped_to_user(client):
    token = register_and_token(client, "a@example.com")
    other_token = register_and_token(client, "b@example.com")
    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-13", "meal": "breakfast", "food_id": 1, "quantity_g": 100},
        headers=auth_headers(token),
    )

    res = client.get("/api/diary/gap-suggestions?entry_date=2026-07-13", headers=auth_headers(other_token))
    assert res.json() is None


def test_rank_foods_by_nutrient_excludes_implausible_outlier():
    """Regression test for the Wal-Mart pie crust case: a food reporting an
    implausible amount (thousands of times its DRV — almost certainly a
    source data error) must never win a gap-suggestion/optimizer candidate
    slot just because sorting by raw amount_per_100g put it first."""
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine)()

    normal = Food(id=1, name="normal", protein_g_per_100g=1, amino_acids=dict.fromkeys(AMINO_ACIDS, None))
    outlier = Food(
        id=2, name="Wal-Mart Stores, Inc. GRAHAM PIE CRUST, GRAHAM",
        protein_g_per_100g=1, amino_acids=dict.fromkeys(AMINO_ACIDS, None),
    )
    db.add_all([normal, outlier])
    db.flush()
    db.add_all(
        [
            FoodNutrient(food_id=1, nutrient_key="biotin", amount_per_100g=5.0),
            FoodNutrient(food_id=2, nutrient_key="biotin", amount_per_100g=576923.0),
        ]
    )
    db.commit()

    ranked = _rank_foods_by_nutrient(db, "biotin", limit=5)

    assert [f.id for f, _ in ranked] == [1]


def test_quick_add_recent_orders_by_last_logged(client):
    token = register_and_token(client, "a@example.com")
    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-01", "meal": "breakfast", "food_id": 1, "quantity_g": 100},
        headers=auth_headers(token),
    )
    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-13", "meal": "lunch", "food_id": 2, "quantity_g": 250},
        headers=auth_headers(token),
    )

    res = client.get("/api/diary/quick-add", headers=auth_headers(token))
    assert res.status_code == 200
    recent = res.json()["recent"]
    assert [i["food_name"] for i in recent] == ["Orange juice, raw", "Beef, ground, cooked"]
    assert recent[0]["quantity_g"] == 250
    assert recent[0]["last_logged"] == "2026-07-13"


def test_quick_add_frequent_orders_by_log_count(client):
    token = register_and_token(client, "a@example.com")
    for d in ["2026-07-01", "2026-07-02", "2026-07-03"]:
        client.post(
            "/api/diary",
            json={"entry_date": d, "meal": "breakfast", "food_id": 1, "quantity_g": 100},
            headers=auth_headers(token),
        )
    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-13", "meal": "lunch", "food_id": 2, "quantity_g": 250},
        headers=auth_headers(token),
    )

    res = client.get("/api/diary/quick-add", headers=auth_headers(token))
    frequent = res.json()["frequent"]
    assert frequent[0]["food_name"] == "Beef, ground, cooked"
    assert frequent[0]["log_count"] == 3
    assert frequent[1]["log_count"] == 1


def test_quick_add_uses_most_recent_quantity_as_representative(client):
    token = register_and_token(client, "a@example.com")
    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-01", "meal": "breakfast", "food_id": 1, "quantity_g": 100},
        headers=auth_headers(token),
    )
    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-05", "meal": "breakfast", "food_id": 1, "quantity_g": 175},
        headers=auth_headers(token),
    )

    res = client.get("/api/diary/quick-add", headers=auth_headers(token))
    item = res.json()["recent"][0]
    assert item["quantity_g"] == 175
    assert item["log_count"] == 2


def test_quick_add_scoped_to_user(client):
    token = register_and_token(client, "a@example.com")
    other_token = register_and_token(client, "b@example.com")
    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-01", "meal": "breakfast", "food_id": 1, "quantity_g": 100},
        headers=auth_headers(token),
    )

    res = client.get("/api/diary/quick-add", headers=auth_headers(other_token))
    assert res.json() == {"recent": [], "frequent": []}


def test_quick_add_after_recipe_deleted_offers_its_ingredients(client):
    """Deleting a recipe turns the entries that logged it into its
    ingredients (recipe_references.py), so quick-add offers those foods
    rather than a recipe that no longer exists."""
    token = register_and_token(client, "a@example.com")
    recipe = client.post(
        "/api/recipes",
        json={"name": "temp recipe", "servings": 1, "ingredients": [{"food_id": 1, "quantity_g": 100}]},
        headers=auth_headers(token),
    ).json()
    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-01", "meal": "breakfast", "recipe_id": recipe["id"], "quantity_servings": 1},
        headers=auth_headers(token),
    )
    assert client.delete(f"/api/recipes/{recipe['id']}", headers=auth_headers(token)).status_code == 204

    res = client.get("/api/diary/quick-add", headers=auth_headers(token)).json()
    assert [(i["food_id"], i["recipe_id"]) for i in res["recent"]] == [(1, None)]
    assert [(i["food_id"], i["recipe_id"]) for i in res["frequent"]] == [(1, None)]


def test_quick_add_leaves_out_a_recipe_that_was_unshared(client):
    """A shared recipe that was later unshared stays in old diary entries,
    but quick-add must not offer it: logging it again would be refused."""
    owner = register_and_token(client, "owner@example.com")
    friend = register_and_token(client, "friend@example.com")
    recipe = client.post(
        "/api/recipes",
        json={"name": "shared recipe", "servings": 1, "ingredients": [{"food_id": 1, "quantity_g": 100}]},
        headers=auth_headers(owner),
    ).json()
    share = client.post(
        f"/api/recipes/{recipe['id']}/shares", json={"email": "friend@example.com"}, headers=auth_headers(owner)
    ).json()
    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-01", "meal": "lunch", "recipe_id": recipe["id"], "quantity_servings": 1},
        headers=auth_headers(friend),
    )
    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-01", "meal": "lunch", "food_id": 2, "quantity_g": 150},
        headers=auth_headers(friend),
    )
    shared = client.get("/api/diary/quick-add", headers=auth_headers(friend)).json()
    assert {i["recipe_id"] for i in shared["recent"]} == {recipe["id"], None}

    assert client.delete(
        f"/api/recipes/{recipe['id']}/shares/{share['id']}", headers=auth_headers(owner)
    ).status_code == 204
    after = client.get("/api/diary/quick-add", headers=auth_headers(friend)).json()
    assert [(i["food_id"], i["recipe_id"]) for i in after["recent"]] == [(2, None)]
    assert [(i["food_id"], i["recipe_id"]) for i in after["frequent"]] == [(2, None)]
    # and that is right: logging it again is refused
    refused = client.post(
        "/api/diary",
        json={"entry_date": "2026-07-02", "meal": "lunch", "recipe_id": recipe["id"], "quantity_servings": 1},
        headers=auth_headers(friend),
    )
    assert refused.status_code == 422


def test_copy_day_duplicates_all_meals(client):
    token = register_and_token(client, "a@example.com")
    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-13", "meal": "breakfast", "food_id": 1, "quantity_g": 100},
        headers=auth_headers(token),
    )
    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-13", "meal": "lunch", "food_id": 2, "quantity_g": 200},
        headers=auth_headers(token),
    )

    res = client.post(
        "/api/diary/copy-day?source_date=2026-07-13&target_date=2026-07-14", headers=auth_headers(token)
    )
    assert res.status_code == 201
    created = res.json()
    assert len(created) == 2
    assert all(e["entry_date"] == "2026-07-14" for e in created)

    target_day = client.get("/api/diary?entry_date=2026-07-14", headers=auth_headers(token)).json()
    assert len(target_day["entries"]) == 2
    # source day untouched
    source_day = client.get("/api/diary?entry_date=2026-07-13", headers=auth_headers(token)).json()
    assert len(source_day["entries"]) == 2


def test_copy_day_is_additive_not_overwriting(client):
    token = register_and_token(client, "a@example.com")
    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-13", "meal": "breakfast", "food_id": 1, "quantity_g": 100},
        headers=auth_headers(token),
    )
    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-14", "meal": "dinner", "food_id": 2, "quantity_g": 50},
        headers=auth_headers(token),
    )

    client.post("/api/diary/copy-day?source_date=2026-07-13&target_date=2026-07-14", headers=auth_headers(token))

    target_day = client.get("/api/diary?entry_date=2026-07-14", headers=auth_headers(token)).json()
    meals = {e["meal"] for e in target_day["entries"]}
    assert meals == {"breakfast", "dinner"}  # the pre-existing dinner entry survived


def test_copy_day_after_recipe_deleted_copies_its_ingredients(client):
    token = register_and_token(client, "a@example.com")
    recipe = client.post(
        "/api/recipes",
        json={"name": "temp recipe", "servings": 1, "ingredients": [{"food_id": 1, "quantity_g": 100}]},
        headers=auth_headers(token),
    ).json()
    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-13", "meal": "breakfast", "recipe_id": recipe["id"], "quantity_servings": 1},
        headers=auth_headers(token),
    )
    assert client.delete(f"/api/recipes/{recipe['id']}", headers=auth_headers(token)).status_code == 204

    res = client.post(
        "/api/diary/copy-day?source_date=2026-07-13&target_date=2026-07-14", headers=auth_headers(token)
    )
    assert [(e["food_id"], e["quantity_g"], e["recipe_id"]) for e in res.json()] == [(1, 100, None)]


def test_copy_day_scoped_to_user(client):
    token = register_and_token(client, "a@example.com")
    other_token = register_and_token(client, "b@example.com")
    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-13", "meal": "breakfast", "food_id": 1, "quantity_g": 100},
        headers=auth_headers(token),
    )

    res = client.post(
        "/api/diary/copy-day?source_date=2026-07-13&target_date=2026-07-14", headers=auth_headers(other_token)
    )
    assert res.json() == []


def test_day_summary_includes_sodium_potassium(client):
    token = register_and_token(client, "a@example.com")
    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-13", "meal": "lunch", "food_id": 1, "quantity_g": 100},
        headers=auth_headers(token),
    )
    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-13", "meal": "lunch", "food_id": 2, "quantity_g": 100},
        headers=auth_headers(token),
    )

    res = client.get("/api/diary?entry_date=2026-07-13", headers=auth_headers(token))
    assert res.status_code == 200
    nak = res.json()["sodium_potassium"]
    assert nak is not None
    assert nak["sodium_mg"] == pytest.approx(70.0)
    assert nak["potassium_mg"] == pytest.approx(518.0)
    assert nak["ratio"] == pytest.approx(70.0 / 518.0)


def test_day_summary_includes_protein_distribution(client):
    token = register_and_token(client, "a@example.com")
    # beef: 26g protein/100g, leucine 20mg/g protein. 500g -> 130g protein, 2.6g leucine (>=2.5g threshold)
    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-13", "meal": "dinner", "food_id": 1, "quantity_g": 500},
        headers=auth_headers(token),
    )
    # a small amount at lunch stays under threshold
    client.post(
        "/api/diary",
        json={"entry_date": "2026-07-13", "meal": "lunch", "food_id": 1, "quantity_g": 50},
        headers=auth_headers(token),
    )

    res = client.get("/api/diary?entry_date=2026-07-13", headers=auth_headers(token))
    assert res.status_code == 200
    by_meal = {d["meal"]: d for d in res.json()["protein_distribution"]}

    assert by_meal["dinner"]["protein_g"] == pytest.approx(130.0)
    assert by_meal["dinner"]["leucine_g"] == pytest.approx(2.6)
    assert by_meal["dinner"]["meets_leucine_threshold"] is True

    assert by_meal["lunch"]["protein_g"] == pytest.approx(13.0)
    assert by_meal["lunch"]["meets_leucine_threshold"] is False
