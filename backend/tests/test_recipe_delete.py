"""Deleting a recipe, or one of its ingredients, with foreign keys enforced
(PRAGMA foreign_keys=ON) as PostgreSQL enforces them in production.

These requests used to fail with an integrity error in production as soon
as the recipe was shared, rated, tagged, in a collection or logged
anywhere, or the ingredient had import provenance."""

from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import (
    Collection,
    CollectionRecipe,
    DiaryEntry,
    DiaryMealTemplate,
    DiaryMealTemplateItem,
    Food,
    MealPlanEntry,
    MealPlanTemplate,
    MealPlanTemplateEntry,
    Profile,
    Recipe,
    RecipeComment,
    RecipeIngredient,
    RecipeIngredientProvenance,
    RecipeRating,
    RecipeShare,
    RecipeTag,
    RobustnessResult,
    User,
)
from app.recipe_references import RECIPE_DEPENDENT_TABLES
from app.reference_patterns import AMINO_ACIDS

DAY = date(2026, 12, 1)


@pytest.fixture
def env():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_connection, _record):
        dbapi_connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)

    def override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    db = Session()
    for food_id, name in ((1, "Oats"), (2, "Milk")):
        db.add(Food(id=food_id, name=name, protein_g_per_100g=5, amino_acids=dict.fromkeys(AMINO_ACIDS, 20)))
    db.commit()
    db.close()
    yield TestClient(app), Session
    app.dependency_overrides.clear()


def register(client, email):
    res = client.post("/api/auth/register", json={"email": email, "password": "password123"})
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def ids(db, email):
    user = db.query(User).filter(User.email == email).one()
    profile_id = db.query(Profile.id).filter(Profile.user_id == user.id).scalar()
    return user.id, profile_id


def make_recipe(db, owner_id, servings=4):
    recipe = Recipe(user_id=owner_id, name="Porridge", servings=servings)
    db.add(recipe)
    db.flush()
    oats = RecipeIngredient(recipe_id=recipe.id, food_id=1, quantity_g=200)
    db.add_all([oats, RecipeIngredient(recipe_id=recipe.id, food_id=2, quantity_g=600)])
    db.flush()
    db.add(RecipeIngredientProvenance(recipe_ingredient_id=oats.id, raw_text="200g oats"))
    return recipe


def test_deleting_a_shared_logged_recipe_keeps_everyones_nutrition(env):
    client, Session = env
    owner_h = register(client, "owner@example.com")
    register(client, "friend@example.com")
    db = Session()
    owner_id, owner_pid = ids(db, "owner@example.com")
    friend_id, friend_pid = ids(db, "friend@example.com")
    recipe = make_recipe(db, owner_id)
    rid = recipe.id
    db.add_all([
        RecipeShare(recipe_id=rid, shared_with_user_id=friend_id),
        RecipeTag(recipe_id=rid, tag="breakfast"),
        RecipeRating(recipe_id=rid, user_id=friend_id, rating=5),
        RecipeComment(recipe_id=rid, user_id=friend_id, body="lovely"),
        RobustnessResult(recipe_id=rid, model_version="v1", simulation_count=10, random_seed=1,
                         metrics={}, overall_explanation="ok"),
        DiaryEntry(user_id=owner_id, profile_id=owner_pid, entry_date=DAY, meal="breakfast",
                   recipe_id=rid, quantity_servings=1),
        DiaryEntry(user_id=friend_id, profile_id=friend_pid, entry_date=DAY, meal="lunch",
                   recipe_id=rid, quantity_servings=2),
        MealPlanEntry(user_id=friend_id, profile_id=friend_pid, plan_date=DAY, meal="dinner",
                      recipe_id=rid, quantity_servings=0.5),
    ])
    friend_collection = Collection(user_id=friend_id, name="Favourites")
    owner_template = MealPlanTemplate(user_id=owner_id, name="Week")
    friend_template = DiaryMealTemplate(user_id=friend_id, name="Usual")
    db.add_all([friend_collection, owner_template, friend_template])
    db.flush()
    db.add_all([
        CollectionRecipe(collection_id=friend_collection.id, recipe_id=rid),
        MealPlanTemplateEntry(template_id=owner_template.id, day_offset=1, meal="breakfast",
                              recipe_id=rid, quantity_servings=1),
        DiaryMealTemplateItem(template_id=friend_template.id, recipe_id=rid, quantity_servings=4),
    ])
    db.commit()
    owner_template_id, friend_template_id = owner_template.id, friend_template.id
    friend_collection_id = friend_collection.id
    db.close()

    assert client.delete(f"/api/recipes/{rid}", headers=owner_h).status_code == 204

    db = Session()
    assert db.get(Recipe, rid) is None
    for model in (RecipeIngredient, RecipeTag, RecipeRating, RecipeComment, RecipeShare,
                  CollectionRecipe, RobustnessResult, DiaryEntry, MealPlanEntry):
        assert db.query(model).filter(model.recipe_id == rid).count() == 0, model.__name__
    assert db.query(RecipeIngredientProvenance).count() == 0
    # the collection itself survives, just without the recipe
    assert db.get(Collection, friend_collection_id) is not None

    def amounts(rows):
        return sorted((r.food_id, r.quantity_g) for r in rows)

    # 200 g oats + 600 g milk over 4 servings = 50 g + 150 g per serving
    owner_diary = db.query(DiaryEntry).filter(DiaryEntry.user_id == owner_id).all()
    assert amounts(owner_diary) == [(1, 50.0), (2, 150.0)]
    assert {(e.meal, e.entry_date) for e in owner_diary} == {("breakfast", DAY)}
    assert amounts(db.query(DiaryEntry).filter(DiaryEntry.user_id == friend_id)) == [(1, 100.0), (2, 300.0)]
    assert amounts(db.query(MealPlanEntry).filter(MealPlanEntry.user_id == friend_id)) == [(1, 25.0), (2, 75.0)]
    assert amounts(
        db.query(MealPlanTemplateEntry).filter(MealPlanTemplateEntry.template_id == owner_template_id)
    ) == [(1, 50.0), (2, 150.0)]
    assert amounts(
        db.query(DiaryMealTemplateItem).filter(DiaryMealTemplateItem.template_id == friend_template_id)
    ) == [(1, 200.0), (2, 600.0)]
    db.close()

    # the converted day still adds up and still loads
    assert client.get(f"/api/diary?entry_date={DAY.isoformat()}", headers=owner_h).status_code == 200


def test_only_the_owner_can_delete(env):
    client, Session = env
    register(client, "owner@example.com")
    friend_h = register(client, "friend@example.com")
    db = Session()
    owner_id, _ = ids(db, "owner@example.com")
    friend_id, _ = ids(db, "friend@example.com")
    recipe = make_recipe(db, owner_id)
    db.add(RecipeShare(recipe_id=recipe.id, shared_with_user_id=friend_id))
    db.commit()
    rid = recipe.id
    db.close()

    assert client.delete(f"/api/recipes/{rid}", headers=friend_h).status_code in (403, 404)
    db = Session()
    assert db.get(Recipe, rid) is not None
    db.close()


def test_removing_an_ingredient_with_import_provenance(env):
    client, Session = env
    owner_h = register(client, "owner@example.com")
    db = Session()
    owner_id, _ = ids(db, "owner@example.com")
    recipe = make_recipe(db, owner_id)
    db.commit()
    rid = recipe.id
    oats_id = db.query(RecipeIngredient.id).filter(
        RecipeIngredient.recipe_id == rid, RecipeIngredient.food_id == 1
    ).scalar()
    db.close()

    res = client.delete(f"/api/recipes/{rid}/ingredients/{oats_id}", headers=owner_h)
    assert res.status_code == 200
    db = Session()
    assert db.get(RecipeIngredient, oats_id) is None
    assert db.query(RecipeIngredientProvenance).count() == 0
    assert db.query(RecipeIngredient).filter(RecipeIngredient.recipe_id == rid).count() == 1
    db.close()


def test_every_table_that_references_recipes_is_handled():
    """A new table with a foreign key to recipes must be handled in
    recipe_references.delete_recipe (and converted, if it logs servings
    of a recipe); then add it to RECIPE_DEPENDENT_TABLES."""
    referencing = {
        table.name
        for table in Base.metadata.sorted_tables
        if any(fk.column.table.name == "recipes" for fk in table.foreign_keys)
    }
    assert referencing == RECIPE_DEPENDENT_TABLES
