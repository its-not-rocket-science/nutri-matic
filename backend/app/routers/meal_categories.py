"""Meal categories: the built-in meals plus the account's custom ones,
shared by all its profiles. Rules and storage: app/meal_categories.py."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from .. import meal_categories, schemas
from ..auth import get_current_user
from ..database import get_db
from ..models import User

router = APIRouter(prefix="/api/meal-categories", tags=["meal-categories"])


def _out(c: meal_categories.MealCategory) -> schemas.MealCategoryOut:
    return schemas.MealCategoryOut(key=c.key, name=c.name, base_meal=c.base_meal, builtin=c.builtin, id=c.id)


@router.get("", response_model=list[schemas.MealCategoryOut])
def list_meal_categories(current_user: User = Depends(get_current_user)):
    return [_out(c) for c in meal_categories.list_categories(current_user)]


@router.post("", response_model=schemas.MealCategoryOut, status_code=201)
def create_meal_category(
    body: schemas.MealCategoryCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _out(meal_categories.create_custom(db, current_user.id, body.name, body.base_meal))


@router.patch("/{custom_id}", response_model=schemas.MealCategoryOut)
def update_meal_category(
    custom_id: int,
    body: schemas.MealCategoryUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _out(
        meal_categories.update_custom(db, current_user.id, custom_id, name=body.name, base_meal=body.base_meal)
    )


@router.put("/order", response_model=list[schemas.MealCategoryOut])
def reorder_meal_categories(
    body: schemas.MealOrderUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return [_out(c) for c in meal_categories.reorder(db, current_user.id, body.keys)]


@router.delete("/{custom_id}", response_model=schemas.MealCategoryDeleteOut)
def delete_meal_category(
    custom_id: int,
    move_to: schemas.Meal = Query(description="The meal that this meal's entries move to"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    moved = meal_categories.delete_custom(db, current_user.id, custom_id, move_to)
    return schemas.MealCategoryDeleteOut(moved_entries=moved)
