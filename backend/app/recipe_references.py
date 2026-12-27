"""Deleting a recipe without losing anyone's diary.

A recipe can be logged in diary entries, meal-plan entries and both kinds
of templates, by its owner or by anyone it was shared with. Those rows
can't point at a recipe that no longer exists (and their check
constraints forbid a row with neither food nor recipe), so before a
recipe goes, each such row is replaced by the recipe's ingredients,
scaled to the servings logged. Nutrient totals are unchanged; only the
recipe's name is lost from them.

Used by recipe deletion (`delete_recipe`, below) and account deletion
(account_lifecycle.py, which converts only other people's rows because
the account's own go with it).

No table here declares ON DELETE CASCADE (see demo_purge.py), so every
row that depends on the recipe is removed explicitly, children first.
"""

from typing import Any

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from .models import (
    CollectionRecipe,
    DiaryEntry,
    DiaryMealTemplate,
    DiaryMealTemplateItem,
    MealPlanEntry,
    MealPlanTemplate,
    MealPlanTemplateEntry,
    Recipe,
    RecipeComment,
    RecipeIngredient,
    RecipeIngredientProvenance,
    RecipeRating,
    RecipeShare,
    RecipeTag,
    RobustnessResult,
)

_NOT_COPIED = {"id", "food_id", "quantity_g", "recipe_id", "quantity_servings", "version", "updated_at"}


def _convert_rows(db: Session, model, rows: list[Any], recipe_by_id: dict[int, Recipe],
                  ingredients_by_recipe: dict[int, list[RecipeIngredient]]) -> int:
    keep_columns = [attr.key for attr in inspect(model).column_attrs if attr.key not in _NOT_COPIED]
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


def convert_recipe_references_to_ingredients(
    db: Session, recipes: list[Recipe], *, except_user_id: int | None = None
) -> int:
    """Replaces every diary, meal-plan and template row that logs one of
    `recipes` with the recipe's ingredients. With `except_user_id`, that
    account's own rows are left alone (they are about to be deleted with
    it). The caller should already hold FOR UPDATE locks on the recipes,
    so no new row can reference them mid-way. Flushes; doesn't commit.
    Returns how many rows were converted."""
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
        query = db.query(model).filter(model.recipe_id.in_(recipe_ids))
        if except_user_id is not None:
            query = query.filter(model.user_id != except_user_id)
        converted += _convert_rows(db, model, query.all(), recipe_by_id, ingredients_by_recipe)
    for model, template_model in (
        (MealPlanTemplateEntry, MealPlanTemplate),
        (DiaryMealTemplateItem, DiaryMealTemplate),
    ):
        query = (
            db.query(model)
            .join(template_model, model.template_id == template_model.id)
            .filter(model.recipe_id.in_(recipe_ids))
        )
        if except_user_id is not None:
            query = query.filter(template_model.user_id != except_user_id)
        converted += _convert_rows(db, model, query.all(), recipe_by_id, ingredients_by_recipe)
    db.flush()
    return converted


def lock_recipe_query(db: Session, recipe_id: int):
    return db.query(Recipe).filter(Recipe.id == recipe_id).with_for_update()


def delete_ingredient(db: Session, ingredient: RecipeIngredient) -> None:
    """Removes one ingredient and its import provenance, if any. Caller
    commits."""
    db.query(RecipeIngredientProvenance).filter(
        RecipeIngredientProvenance.recipe_ingredient_id == ingredient.id
    ).delete(synchronize_session=False)
    db.delete(ingredient)


def delete_recipe(db: Session, recipe_id: int) -> dict[str, int]:
    """Deletes the recipe and everything attached to it: ingredients and
    their provenance, tags, ratings, comments, shares, collection
    memberships and robustness results. Every diary, meal-plan and
    template row that logged it, whoever's, becomes its ingredients
    first. Caller commits. Returns per-table counts."""
    # FOR UPDATE (PostgreSQL; SQLite ignores it): an entry for this recipe
    # still being saved makes us wait and is then converted below; one
    # started after this waits for the deletion and fails its foreign-key
    # check, rather than being lost between the conversion and the delete.
    recipe = lock_recipe_query(db, recipe_id).one()
    counts = {"converted_entries": convert_recipe_references_to_ingredients(db, [recipe])}

    def _delete(query, label: str) -> None:
        counts[label] = query.delete(synchronize_session=False)

    ingredient_ids = [i for (i,) in db.query(RecipeIngredient.id).filter(RecipeIngredient.recipe_id == recipe_id)]
    _delete(
        db.query(RecipeIngredientProvenance).filter(
            RecipeIngredientProvenance.recipe_ingredient_id.in_(ingredient_ids)
        ),
        "recipe_ingredient_provenance",
    )
    _delete(db.query(RecipeIngredient).filter(RecipeIngredient.recipe_id == recipe_id), "recipe_ingredients")
    _delete(db.query(RecipeTag).filter(RecipeTag.recipe_id == recipe_id), "recipe_tags")
    _delete(db.query(RecipeRating).filter(RecipeRating.recipe_id == recipe_id), "recipe_ratings")
    _delete(db.query(RecipeComment).filter(RecipeComment.recipe_id == recipe_id), "recipe_comments")
    _delete(db.query(RecipeShare).filter(RecipeShare.recipe_id == recipe_id), "recipe_shares")
    _delete(db.query(CollectionRecipe).filter(CollectionRecipe.recipe_id == recipe_id), "collection_recipes")
    _delete(db.query(RobustnessResult).filter(RobustnessResult.recipe_id == recipe_id), "robustness_results")
    _delete(db.query(Recipe).filter(Recipe.id == recipe_id), "recipes")
    return {k: v for k, v in counts.items() if v}


# Tables with a foreign key to recipes.id that delete_recipe handles; the
# guard test in test_recipe_delete.py fails if a new one appears.
RECIPE_DEPENDENT_TABLES = frozenset({
    "recipe_ingredients", "recipe_tags", "recipe_ratings", "recipe_comments", "recipe_shares",
    "collection_recipes", "robustness_results", "diary_entries", "meal_plan_entries",
    "meal_plan_template_entries", "diary_meal_template_items",
})
