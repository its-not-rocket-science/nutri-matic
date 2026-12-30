"""Meal categories: the four built-in meals plus an account's own.

Every diary, meal-plan and meal-plan-template entry stores its meal as a
key. Built-in keys are "breakfast", "lunch", "dinner" and "snack"; a
custom meal's key is "custom-<id>". An account's custom meals and the
order all meals are shown in live in `users.meal_settings`, shared by all
the account's profiles:

    {"next_id": 3,
     "custom": [{"id": 1, "name": "Pre-workout", "base_meal": "snack"}, ...],
     "order": ["breakfast", "custom-1", "lunch", ...]}

Null means no custom meals and the usual order. Built-in meals cannot be
renamed or deleted, but every meal can be moved. A custom meal's
`base_meal` is the built-in meal it behaves like for suggestions ("good
for breakfast").

Every write path checks a meal key with `require_meal`, which takes a
shared lock on the account row. Paths that copy keys already stored on
other rows (copy a day, plan templates, mark eaten) take the same shared
lock with `lock_meal_keys` before reading those rows. Deleting a custom
meal takes an exclusive lock on the same row before moving its entries,
so an entry cannot be written with a key whose meal is being deleted.
"""

from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .models import DiaryEntry, MealPlanEntry, MealPlanTemplate, MealPlanTemplateEntry, User

BUILTIN_MEALS: tuple[str, ...] = ("breakfast", "lunch", "dinner", "snack")
BUILTIN_NAMES: dict[str, str] = {"breakfast": "Breakfast", "lunch": "Lunch", "dinner": "Dinner", "snack": "Snack"}
# Any key a client may send; whether a custom key exists is checked per account.
MEAL_KEY_PATTERN = r"^(breakfast|lunch|dinner|snack|custom-[1-9][0-9]{0,8})$"
MAX_CUSTOM_MEALS = 12
MAX_NAME_LENGTH = 40


@dataclass(frozen=True)
class MealCategory:
    key: str
    name: str
    base_meal: str
    builtin: bool
    id: int | None = None


def custom_key(custom_id: int) -> str:
    return f"custom-{custom_id}"


def _settings(user: User) -> dict:
    raw = user.meal_settings or {}
    return {
        "next_id": int(raw.get("next_id", 1)),
        "custom": [dict(c) for c in raw.get("custom", [])],
        "order": list(raw.get("order", [])),
    }


def _save(user: User, settings: dict) -> None:
    # A new dict, so SQLAlchemy sees the JSON column change.
    user.meal_settings = {"next_id": settings["next_id"], "custom": settings["custom"], "order": settings["order"]}


def list_categories(user: User) -> list[MealCategory]:
    """Every meal for this account, in display order. Keys in the stored
    order come first; any meal missing from it (all of them when nothing
    is stored, or a custom meal added since) follows, built-ins first."""
    settings = _settings(user)
    by_key: dict[str, MealCategory] = {
        key: MealCategory(key=key, name=BUILTIN_NAMES[key], base_meal=key, builtin=True) for key in BUILTIN_MEALS
    }
    for c in settings["custom"]:
        key = custom_key(c["id"])
        by_key[key] = MealCategory(key=key, name=c["name"], base_meal=c["base_meal"], builtin=False, id=c["id"])
    ordered = [k for k in dict.fromkeys(settings["order"]) if k in by_key]
    ordered += [k for k in by_key if k not in ordered]
    return [by_key[k] for k in ordered]


def ordered_meal_keys(user: User, present: set[str] | None = None) -> list[str]:
    """Display order for a day's meals. Keys found on entries but no longer
    defined (should not happen: deleting a meal moves its entries) are
    appended, so their entries are never silently left out."""
    keys = [c.key for c in list_categories(user)]
    extra = sorted((present or set()) - set(keys))
    return keys + extra


def lock_account(db: Session, user_id: int, *, exclusive: bool) -> User:
    # The request has usually loaded this User already (signing in); the
    # copy returned must hold meal_settings as read under the lock.
    # SQLAlchemy refreshes loaded objects for FOR UPDATE queries anyway;
    # populate_existing says so explicitly.
    user = (
        db.query(User)
        .filter(User.id == user_id)
        .with_for_update(read=not exclusive)
        .populate_existing()
        .one_or_none()
    )
    if user is None:
        raise HTTPException(status_code=404, detail="Account not found")
    return user


def lock_meal_keys(db: Session, user_id: int) -> None:
    """For a write that copies meal keys from rows already stored (copying
    a day, saving or applying a plan template, marking a planned entry
    eaten): takes the shared account lock, so call it before reading those
    rows. A custom meal being deleted then either finishes first, and the
    rows read already carry the meal its entries moved to, or waits until
    the copies are committed and moves them too."""
    lock_account(db, user_id, exclusive=False)


def require_meal(db: Session, user_id: int, key: str) -> str:
    """Checks that `key` is a meal on this account and returns the built-in
    meal it behaves like. Built-in keys need no lookup. A custom key locks
    the account row (shared) for the rest of the transaction; see the
    module docstring."""
    if key in BUILTIN_MEALS:
        return key
    user = lock_account(db, user_id, exclusive=False)
    for c in list_categories(user):
        if c.key == key:
            return c.base_meal
    raise HTTPException(status_code=422, detail="Unknown meal")


def _check_name(settings: dict, name: str, *, except_id: int | None = None) -> str:
    cleaned = " ".join(name.split())
    if not cleaned:
        raise HTTPException(status_code=422, detail="A meal needs a name")
    if len(cleaned) > MAX_NAME_LENGTH:
        raise HTTPException(status_code=422, detail=f"Meal names can be at most {MAX_NAME_LENGTH} characters")
    taken = {n.casefold() for n in BUILTIN_NAMES.values()} | {
        c["name"].casefold() for c in settings["custom"] if c["id"] != except_id
    }
    if cleaned.casefold() in taken:
        raise HTTPException(status_code=409, detail="You already have a meal with that name")
    return cleaned


def create_custom(db: Session, user_id: int, name: str, base_meal: str) -> MealCategory:
    user = lock_account(db, user_id, exclusive=True)
    settings = _settings(user)
    if len(settings["custom"]) >= MAX_CUSTOM_MEALS:
        raise HTTPException(status_code=409, detail=f"You can have at most {MAX_CUSTOM_MEALS} custom meals")
    cleaned = _check_name(settings, name)
    new_id = settings["next_id"]
    settings["next_id"] = new_id + 1
    settings["custom"].append({"id": new_id, "name": cleaned, "base_meal": base_meal})
    _save(user, settings)
    db.commit()
    return MealCategory(key=custom_key(new_id), name=cleaned, base_meal=base_meal, builtin=False, id=new_id)


def _find_custom(settings: dict, custom_id: int) -> dict:
    for c in settings["custom"]:
        if c["id"] == custom_id:
            return c
    raise HTTPException(status_code=404, detail="Meal not found")


def update_custom(db: Session, user_id: int, custom_id: int, *, name: str | None, base_meal: str | None) -> MealCategory:
    user = lock_account(db, user_id, exclusive=True)
    settings = _settings(user)
    custom = _find_custom(settings, custom_id)
    if name is not None:
        custom["name"] = _check_name(settings, name, except_id=custom_id)
    if base_meal is not None:
        custom["base_meal"] = base_meal
    _save(user, settings)
    db.commit()
    return MealCategory(
        key=custom_key(custom_id), name=custom["name"], base_meal=custom["base_meal"], builtin=False, id=custom_id
    )


def reorder(db: Session, user_id: int, keys: list[str]) -> list[MealCategory]:
    user = lock_account(db, user_id, exclusive=True)
    current = [c.key for c in list_categories(user)]
    if len(keys) != len(current) or set(keys) != set(current):
        raise HTTPException(status_code=422, detail="The new order must list every meal exactly once")
    settings = _settings(user)
    settings["order"] = list(keys)
    _save(user, settings)
    db.commit()
    return list_categories(user)


def delete_custom(db: Session, user_id: int, custom_id: int, move_to: str) -> int:
    """Deletes a custom meal after moving every diary, meal-plan and
    meal-plan-template entry in it, across all the account's profiles, to
    `move_to`. Returns how many entries moved."""
    user = lock_account(db, user_id, exclusive=True)
    settings = _settings(user)
    _find_custom(settings, custom_id)
    key = custom_key(custom_id)
    keys = {c.key for c in list_categories(user)}
    if move_to == key or move_to not in keys:
        raise HTTPException(status_code=422, detail="Choose another meal for this meal's entries")

    now = datetime.now(timezone.utc)
    # Entries always carry the owning account's user_id, including ones for
    # household profiles and old ones with no profile.
    # Each moved entry gets a new version, so an edit made from a stale copy
    # is refused as a conflict instead of moving it back.
    moved = (
        db.query(DiaryEntry)
        .filter(DiaryEntry.user_id == user_id, DiaryEntry.meal == key)
        .update(
            {DiaryEntry.meal: move_to, DiaryEntry.version: DiaryEntry.version + 1, DiaryEntry.updated_at: now},
            synchronize_session=False,
        )
    )
    moved += (
        db.query(MealPlanEntry)
        .filter(MealPlanEntry.user_id == user_id, MealPlanEntry.meal == key)
        .update(
            {MealPlanEntry.meal: move_to, MealPlanEntry.version: MealPlanEntry.version + 1, MealPlanEntry.updated_at: now},
            synchronize_session=False,
        )
    )
    template_ids = db.query(MealPlanTemplate.id).filter(MealPlanTemplate.user_id == user_id)
    moved += (
        db.query(MealPlanTemplateEntry)
        .filter(MealPlanTemplateEntry.template_id.in_(template_ids), MealPlanTemplateEntry.meal == key)
        .update({MealPlanTemplateEntry.meal: move_to}, synchronize_session=False)
    )

    settings["custom"] = [c for c in settings["custom"] if c["id"] != custom_id]
    settings["order"] = [k for k in settings["order"] if k != key]
    _save(user, settings)
    db.commit()
    return moved
