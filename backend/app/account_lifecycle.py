"""Self-service data export and account deletion (privacy audit step 6).

Export: `build_account_export` returns everything this app stores about
the account, as JSON-ready data. Secrets are never included (password
hash, API key hashes, invite tokens), and neither are other people's
words about this user: comments others left on this user's recipes, and
notes clinicians wrote about this user. Whether clients may see those
notes is still undecided (audit step 7); until it is, a clinician's own
export carries the notes they wrote and a client's does not.

Deletion: `delete_account` removes the account and every row that
depends on it, reusing the demo purge's delete code
(`demo_purge.delete_users_and_dependent_rows`) so both stay complete
together. One step comes first. Another person can have logged one of
this user's recipes (it was shared with them) in their own diary, meal
plan or templates. Those rows can't point at a recipe that no longer
exists, and must not be lost: each is replaced by the recipe's
ingredients, scaled to the servings logged, so that person's nutrient
totals are unchanged. Only the recipe's name is lost to them.

Backups are not touched here; how long they keep deleted accounts
depends on the retention decision in audit step 8.
"""

import logging
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from . import demo_purge
from .models import (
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
    SavedFilterPreset,
    User,
    WeightLog,
)

_logger = logging.getLogger("app.account")

EXPORT_FORMAT_VERSION = 1

# Never exported, whichever table they appear in.
_SECRET_COLUMNS = frozenset({"password_hash", "key_hash", "invite_token"})

EXPORT_NOTES = [
    "This file contains the data Nutri-Matic stores about your account.",
    "Passwords, API key secrets and invitation tokens are never included.",
    "Comments other people left on your recipes are not included.",
    "Notes a clinician wrote about you are not included yet.",
    "Foods are listed by id and name; nutrient values come from the shared food database.",
]


class AccountNotDeletable(Exception):
    """The account can't be deleted through this path (system account)."""


def _json_value(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def _row(obj: Any, *, exclude: frozenset[str] = frozenset()) -> dict[str, Any]:
    skip = _SECRET_COLUMNS | exclude
    return {
        attr.key: _json_value(getattr(obj, attr.key))
        for attr in inspect(obj).mapper.column_attrs
        if attr.key not in skip
    }


def build_account_export(db: Session, user: User) -> dict[str, Any]:
    uid = user.id
    food_names: dict[int, str] = {}
    recipe_names: dict[int, str] = {}

    def food_name(food_id: int | None) -> str | None:
        if food_id is None:
            return None
        if food_id not in food_names:
            food = db.get(Food, food_id)
            food_names[food_id] = food.name if food is not None else None
        return food_names[food_id]

    def recipe_name(recipe_id: int | None) -> str | None:
        if recipe_id is None:
            return None
        if recipe_id not in recipe_names:
            recipe = db.get(Recipe, recipe_id)
            recipe_names[recipe_id] = recipe.name if recipe is not None else None
        return recipe_names[recipe_id]

    def item(obj: Any, *, exclude: frozenset[str] = frozenset()) -> dict[str, Any]:
        out = _row(obj, exclude=exclude)
        if "food_id" in out:
            out["food_name"] = food_name(out["food_id"])
        if "recipe_id" in out and "recipe_name" not in out:
            out["recipe_name"] = recipe_name(out["recipe_id"])
        return out

    def rows(model, *criteria, order=None) -> list[Any]:
        query = db.query(model).filter(*criteria)
        return query.order_by(order if order is not None else model.id).all()

    profiles = []
    for profile in rows(Profile, Profile.user_id == uid):
        entry = item(profile)
        entry["goals"] = [item(g) for g in rows(ProfileGoal, ProfileGoal.profile_id == profile.id)]
        entry["medical_recommendation_acknowledgements"] = [
            item(a)
            for a in rows(
                MedicalRecommendationAcknowledgement,
                MedicalRecommendationAcknowledgement.profile_id == profile.id,
            )
        ]
        profiles.append(entry)

    recipes = []
    for recipe in rows(Recipe, Recipe.user_id == uid):
        entry = item(recipe)
        ingredients = []
        for ingredient in rows(RecipeIngredient, RecipeIngredient.recipe_id == recipe.id):
            ing = item(ingredient)
            provenance = (
                db.query(RecipeIngredientProvenance)
                .filter(RecipeIngredientProvenance.recipe_ingredient_id == ingredient.id)
                .one_or_none()
            )
            ing["provenance"] = item(provenance) if provenance is not None else None
            ingredients.append(ing)
        entry["ingredients"] = ingredients
        entry["tags"] = [t.tag for t in rows(RecipeTag, RecipeTag.recipe_id == recipe.id)]
        # The addresses this user typed in to share the recipe; the owner
        # already sees them on the recipe page.
        entry["shared_with"] = [
            {"email": email, "created_at": _json_value(created_at)}
            for email, created_at in db.query(User.email, RecipeShare.created_at)
            .join(RecipeShare, RecipeShare.shared_with_user_id == User.id)
            .filter(RecipeShare.recipe_id == recipe.id)
            .order_by(RecipeShare.id)
            .all()
        ]
        recipes.append(entry)

    collections = []
    for collection in rows(Collection, Collection.user_id == uid):
        entry = item(collection)
        entry["recipes"] = [
            {"recipe_id": cr.recipe_id, "recipe_name": recipe_name(cr.recipe_id)}
            for cr in rows(CollectionRecipe, CollectionRecipe.collection_id == collection.id)
        ]
        collections.append(entry)

    meal_plan_templates = []
    for template in rows(MealPlanTemplate, MealPlanTemplate.user_id == uid):
        entry = item(template)
        entry["entries"] = [
            item(e) for e in rows(MealPlanTemplateEntry, MealPlanTemplateEntry.template_id == template.id)
        ]
        meal_plan_templates.append(entry)

    diary_meal_templates = []
    for template in rows(DiaryMealTemplate, DiaryMealTemplate.user_id == uid):
        entry = item(template)
        entry["items"] = [
            item(i) for i in rows(DiaryMealTemplateItem, DiaryMealTemplateItem.template_id == template.id)
        ]
        diary_meal_templates.append(entry)

    shared_with_me = [
        {"recipe_id": share.recipe_id, "recipe_name": recipe_name(share.recipe_id),
         "created_at": _json_value(share.created_at)}
        for share in rows(RecipeShare, RecipeShare.shared_with_user_id == uid)
    ]

    return {
        "format_version": EXPORT_FORMAT_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "notes": EXPORT_NOTES,
        "account": _row(user),
        "profiles": profiles,
        "dietary_constraints": [item(c) for c in rows(DietaryConstraint, DietaryConstraint.user_id == uid)],
        "diary_entries": [item(e) for e in rows(DiaryEntry, DiaryEntry.user_id == uid)],
        "diary_snapshots": [item(s) for s in rows(DiarySnapshot, DiarySnapshot.user_id == uid)],
        "diary_meal_templates": diary_meal_templates,
        "meal_plan_entries": [item(e) for e in rows(MealPlanEntry, MealPlanEntry.user_id == uid)],
        "meal_plan_templates": meal_plan_templates,
        "weight_logs": [item(w) for w in rows(WeightLog, WeightLog.user_id == uid)],
        "food_prices": [item(p) for p in rows(FoodPrice, FoodPrice.user_id == uid)],
        "saved_filter_presets": [item(p) for p in rows(SavedFilterPreset, SavedFilterPreset.user_id == uid)],
        "recipes": recipes,
        "recipes_shared_with_me": shared_with_me,
        "collections": collections,
        "recipe_ratings": [item(r) for r in rows(RecipeRating, RecipeRating.user_id == uid)],
        "recipe_comments": [item(c) for c in rows(RecipeComment, RecipeComment.user_id == uid)],
        "api_keys": [item(k) for k in rows(ApiKey, ApiKey.user_id == uid)],
        "clinician_links_as_clinician": [
            item(link) for link in rows(ClinicianClientLink, ClinicianClientLink.clinician_user_id == uid)
        ],
        # invite_email is the client's own address and invite_message the
        # clinician's words to them, both already shown to the client
        "clinician_links_as_client": [
            item(link) for link in rows(ClinicianClientLink, ClinicianClientLink.client_user_id == uid)
        ],
        "clinician_notes_written": [
            item(n) for n in rows(ClinicianNote, ClinicianNote.clinician_user_id == uid)
        ],
    }


def _convert_rows(db: Session, model, rows: list[Any], recipe_by_id: dict[int, Recipe],
                  ingredients_by_recipe: dict[int, list[RecipeIngredient]]) -> int:
    keep_columns = [
        attr.key
        for attr in inspect(model).column_attrs
        if attr.key not in {"id", "food_id", "quantity_g", "recipe_id", "quantity_servings", "version", "updated_at"}
    ]
    converted = 0
    for row in rows:
        recipe = recipe_by_id[row.recipe_id]
        factor = (row.quantity_servings or 0) / recipe.servings if recipe.servings else 0
        for ingredient in ingredients_by_recipe.get(recipe.id, []):
            db.add(model(
                **{key: getattr(row, key) for key in keep_columns},
                food_id=ingredient.food_id,
                quantity_g=ingredient.quantity_g * factor,
            ))
        db.delete(row)
        converted += 1
    return converted


def _lock_user_query(db: Session, user_id: int):
    return db.query(User).filter(User.id == user_id).with_for_update()


def _lock_owned_recipes_query(db: Session, user_id: int):
    return db.query(Recipe).filter(Recipe.user_id == user_id).order_by(Recipe.id).with_for_update()


def _convert_other_users_recipe_references(db: Session, user_id: int) -> int:
    # Row locks first (PostgreSQL; SQLite ignores FOR UPDATE). Inserting a
    # row that references a user or recipe takes FOR KEY SHARE on it,
    # which conflicts with FOR UPDATE. So a diary/meal-plan/template entry
    # for one of these recipes that is still uncommitted makes us wait
    # here until it commits, and the scan below then sees and converts it;
    # one started after this point waits for the deletion and then fails
    # its foreign-key check, rather than slipping in between the scan and
    # the purge's unconditional deletes and being lost. Locking the user
    # row likewise stops a new recipe being created mid-deletion.
    _lock_user_query(db, user_id).one()
    recipes = _lock_owned_recipes_query(db, user_id).all()
    if not recipes:
        return 0
    recipe_by_id = {r.id: r for r in recipes}
    recipe_ids = list(recipe_by_id)
    ingredients_by_recipe: dict[int, list[RecipeIngredient]] = {}
    for ingredient in (
        db.query(RecipeIngredient).filter(RecipeIngredient.recipe_id.in_(recipe_ids)).order_by(RecipeIngredient.id)
    ):
        ingredients_by_recipe.setdefault(ingredient.recipe_id, []).append(ingredient)

    converted = 0
    for model in (DiaryEntry, MealPlanEntry):
        rows = db.query(model).filter(model.recipe_id.in_(recipe_ids), model.user_id != user_id).all()
        converted += _convert_rows(db, model, rows, recipe_by_id, ingredients_by_recipe)
    for model, template_model in (
        (MealPlanTemplateEntry, MealPlanTemplate),
        (DiaryMealTemplateItem, DiaryMealTemplate),
    ):
        rows = (
            db.query(model)
            .join(template_model, model.template_id == template_model.id)
            .filter(model.recipe_id.in_(recipe_ids), template_model.user_id != user_id)
            .all()
        )
        converted += _convert_rows(db, model, rows, recipe_by_id, ingredients_by_recipe)
    db.flush()
    return converted


def delete_account(db: Session, user: User) -> dict[str, int]:
    """Deletes the account and everything that depends on it, in one
    transaction. Returns per-table row counts (plus
    "converted_recipe_references") for the caller's log line."""
    if user.is_system:
        raise AccountNotDeletable("system accounts can't be deleted")
    user_id = user.id
    try:
        converted = _convert_other_users_recipe_references(db, user_id)
        counts = demo_purge.delete_users_and_dependent_rows(db, [user_id])
        db.commit()
    except Exception:
        db.rollback()
        raise
    if converted:
        counts["converted_recipe_references"] = converted
    # counts only: no address or id of the deleted account
    _logger.info("account_deleted", extra={"row_counts": counts})
    return counts
