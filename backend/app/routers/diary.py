from dataclasses import dataclass
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from .. import schemas
from ..aggregation import (
    WeightedFood,
    aggregate_nutrients,
    expand_entries_to_weighted_foods,
    scale_recipe_ingredients,
)
from ..auth import get_current_user, get_owned_profile
from ..data_quality import is_implausible
from ..bioavailability import (
    IronSplit,
    estimate_calcium_phosphorus,
    estimate_meal_iron_absorption,
    is_meat_fish_poultry,
    split_food_iron,
)
from ..database import get_db
from ..dietary_filter import filter_excluded_foods, filter_excluded_recipes
from ..energy import calculate_age
from ..energy_goal import calculate_energy_target
from ..entry_mutation import EntryConflict, commit_entry_mutation
from ..entitlements import (
    FREE_TIER_SNAPSHOT_LIMIT,
    PLAN_ENTERPRISE,
    PLAN_PAID,
    PLAN_PROFESSIONAL,
    effective_plan,
)
from ..food_chemistry import compute_meal_protein_distribution, estimate_sodium_potassium, leucine_threshold_for_age
from ..goal_nutrient_priorities import nutrient_priority_multipliers
from ..goals import goal_keys_of
from ..methodology import DRV_METHODOLOGY_VERSION, SCORING_METHODOLOGY_VERSION
from ..meal_categories import lock_meal_keys, ordered_meal_keys, require_meal
from ..models import DiaryEntry, DiarySnapshot, Food, FoodNutrient, Profile, Recipe, RecipeIngredient, RecipeShare, User
from ..recipe_access import is_recipe_visible
from ..nutrients import NUTRIENTS, resolve_drv
from ..nutrient_gap_analysis import coverage_for_nutrient
from ..optimizer import load_prices_by_food_id, suggest_meal_optimizations
from ..protein_absorption import compute_absorbed_protein_with_coverage
from ..protein_requirement import calculate_protein_target_g
from ..recommendation_safety import assess_eligibility, disabled_reason_code_out
from ..trends import GroupBy, bucket_bounds, bucket_day_totals

router = APIRouter(prefix="/api/diary", tags=["diary"])


# energy's target is a personalized BMR+activity calculation, not a
# sex/life-stage table lookup — resolve_drv() correctly returns None for it
# (see nutrients.py), so day-total and trend-bucket nutrient rows both need
# to override the source/confidence text on that one nutrient specifically.
# protein's target is likewise personalized (bodyweight x activity level,
# see protein_requirement.py) rather than a table lookup, same treatment.
_ENERGY_DRV_SOURCE = "Personalized target: Mifflin-St Jeor BMR x activity level (see energy.py)"
_ENERGY_DEFICIT_DRV_SOURCE = (
    "Personalized target: Mifflin-St Jeor BMR x activity level, minus a weight-loss-goal "
    "calorie deficit (see energy_goal.py) — see the note on this page for what that means"
)
_ENERGY_DRV_CONFIDENCE = "personalized_calculation"
_PROTEIN_DRV_SOURCE = "Personalized target: bodyweight x activity-level protein factor (see protein_requirement.py)"
_PROTEIN_DRV_CONFIDENCE = "personalized_calculation"


def _nutrient_amount_out(
    key: str, nutrient_def, amount: float, drv: float | None, *, goal_adjusted: bool = False, coverage: float = 1.0
) -> schemas.NutrientAmountOut:
    # A diary day total is never a per-100g figure — see NutrientAmountOut.
    # build's amount_is_per_100g docstring for why implausibility_reason
    # must not be checked against it directly.
    if key == "energy":
        return schemas.NutrientAmountOut.build(
            key, nutrient_def, amount, drv,
            drv_source=_ENERGY_DEFICIT_DRV_SOURCE if goal_adjusted else _ENERGY_DRV_SOURCE,
            drv_confidence=_ENERGY_DRV_CONFIDENCE,
            goal_adjusted=goal_adjusted, coverage=coverage, amount_is_per_100g=False,
        )
    if key == "protein":
        return schemas.NutrientAmountOut.build(
            key, nutrient_def, amount, drv, drv_source=_PROTEIN_DRV_SOURCE, drv_confidence=_PROTEIN_DRV_CONFIDENCE,
            coverage=coverage, amount_is_per_100g=False,
        )
    return schemas.NutrientAmountOut.build(key, nutrient_def, amount, drv, coverage=coverage, amount_is_per_100g=False)


def _trend_nutrient_out(
    key: str, nutrient_def, avg_amount: float, drv: float | None, *, goal_adjusted: bool = False,
    coverage: float = 1.0,
) -> schemas.TrendNutrientOut:
    if key == "energy":
        return schemas.TrendNutrientOut.build(
            key, nutrient_def, avg_amount, drv,
            drv_source=_ENERGY_DEFICIT_DRV_SOURCE if goal_adjusted else _ENERGY_DRV_SOURCE,
            drv_confidence=_ENERGY_DRV_CONFIDENCE,
            goal_adjusted=goal_adjusted, coverage=coverage,
        )
    if key == "protein":
        return schemas.TrendNutrientOut.build(
            key, nutrient_def, avg_amount, drv, drv_source=_PROTEIN_DRV_SOURCE, drv_confidence=_PROTEIN_DRV_CONFIDENCE,
            coverage=coverage,
        )
    return schemas.TrendNutrientOut.build(key, nutrient_def, avg_amount, drv, coverage=coverage)


def _entry_out(entry: DiaryEntry, foods_by_id: dict[int, Food], recipes_by_id: dict[int, Recipe]) -> schemas.DiaryEntryOut:
    return schemas.DiaryEntryOut(
        id=entry.id,
        entry_date=entry.entry_date,
        meal=entry.meal,
        food_id=entry.food_id,
        food_name=foods_by_id[entry.food_id].name if entry.food_id else None,
        quantity_g=entry.quantity_g,
        recipe_id=entry.recipe_id,
        recipe_name=recipes_by_id[entry.recipe_id].name if entry.recipe_id else None,
        quantity_servings=entry.quantity_servings,
        updated_at=entry.updated_at,
        version=entry.version,
    )


@router.post("", response_model=schemas.DiaryEntryOut, status_code=201)
def create_entry(
    body: schemas.DiaryEntryCreate,
    current_user: User = Depends(get_current_user),
    profile: Profile = Depends(get_owned_profile),
    db: Session = Depends(get_db),
):
    if body.food_id is not None and db.get(Food, body.food_id) is None:
        raise HTTPException(status_code=422, detail=f"Unknown food id: {body.food_id}")
    if body.recipe_id is not None:
        recipe = db.get(Recipe, body.recipe_id)
        # own, shared-with, or public/stock — hardening prompt 6: this used
        # to require outright ownership, which made a suggested stock or
        # shared recipe impossible to actually log. Still a plain 422 (not
        # get_visible_recipe's 404) to match this endpoint's existing
        # "invalid create body reference" convention for food_id above.
        if recipe is None or not is_recipe_visible(recipe, current_user, db):
            raise HTTPException(status_code=422, detail=f"Unknown recipe id: {body.recipe_id}")
    require_meal(db, profile.user_id, body.meal)

    entry = DiaryEntry(
        user_id=current_user.id,
        profile_id=profile.id,
        entry_date=body.entry_date,
        meal=body.meal,
        food_id=body.food_id,
        quantity_g=body.quantity_g,
        recipe_id=body.recipe_id,
        quantity_servings=body.quantity_servings,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)

    foods_by_id = {entry.food_id: db.get(Food, entry.food_id)} if entry.food_id else {}
    recipes_by_id = {entry.recipe_id: db.get(Recipe, entry.recipe_id)} if entry.recipe_id else {}
    return _entry_out(entry, foods_by_id, recipes_by_id)


@router.post("/copy-day", response_model=list[schemas.DiaryEntryOut], status_code=201)
def copy_day(
    source_date: date,
    target_date: date,
    meal: schemas.Meal | None = None,
    target_meal: schemas.Meal | None = None,
    current_user: User = Depends(get_current_user),
    profile: Profile = Depends(get_owned_profile),
    db: Session = Depends(get_db),
):
    """Copies every entry logged on source_date onto target_date — additive,
    like the meal-plan/diary-template apply endpoints: existing entries on
    target_date are left alone, never overwritten or deleted.

    With `meal`, only that meal's entries are copied ("copy yesterday's
    breakfast"); `target_meal` then puts them in a different meal on the
    target day (e.g. yesterday's dinner as today's lunch)."""
    if target_meal is not None and meal is None:
        raise HTTPException(status_code=422, detail="target_meal needs meal: say which meal to copy")
    if target_meal is not None:
        require_meal(db, profile.user_id, target_meal)
    else:
        lock_meal_keys(db, profile.user_id)  # the copies keep their source meal keys
    query = db.query(DiaryEntry).filter(DiaryEntry.profile_id == profile.id, DiaryEntry.entry_date == source_date)
    if meal is not None:
        query = query.filter(DiaryEntry.meal == meal)
    source_entries = query.order_by(DiaryEntry.id).all()

    created: list[DiaryEntry] = []
    for source_entry in source_entries:
        # a recipe logged that day might since have stopped being visible
        # (unshared) — skip rather than fail the whole copy for one entry.
        # A deleted recipe's entries were already turned into its
        # ingredients (recipe_references.py), so they copy as foods.
        if source_entry.recipe_id is not None:
            recipe = db.get(Recipe, source_entry.recipe_id)
            if recipe is None or not is_recipe_visible(recipe, current_user, db):
                continue

        entry = DiaryEntry(
            user_id=current_user.id,
            profile_id=profile.id,
            entry_date=target_date,
            meal=target_meal or source_entry.meal,
            food_id=source_entry.food_id,
            quantity_g=source_entry.quantity_g,
            recipe_id=source_entry.recipe_id,
            quantity_servings=source_entry.quantity_servings,
        )
        db.add(entry)
        created.append(entry)

    db.commit()
    for entry in created:
        db.refresh(entry)

    food_ids = {e.food_id for e in created if e.food_id is not None}
    recipe_ids = {e.recipe_id for e in created if e.recipe_id is not None}
    foods_by_id = {f.id: f for f in db.query(Food).filter(Food.id.in_(food_ids)).all()}
    recipes_by_id = {r.id: r for r in db.query(Recipe).filter(Recipe.id.in_(recipe_ids)).all()}

    return [_entry_out(e, foods_by_id, recipes_by_id) for e in created]


@dataclass
class NutrientGaps:
    nutrients_out: list[schemas.NutrientAmountOut]
    totals: dict[str, float]
    by_food_id: dict[int, list[FoodNutrient]]


def _compute_nutrient_gaps(
    entries: list[DiaryEntry],
    foods_by_id: dict[int, Food],
    recipes_by_id: dict[int, Recipe],
    profile: Profile,
    db: Session,
) -> NutrientGaps:
    """Shared by get_day() and the gap-suggestions endpoint — a day's logged
    entries turned into per-nutrient amount + %DRV, using the profile's
    own sex/pregnancy/lactation for DRV resolution."""
    items = expand_entries_to_weighted_foods(entries, foods_by_id, recipes_by_id, db)
    all_food_ids = [item.food.id for item in items]
    rows = db.query(FoodNutrient).filter(FoodNutrient.food_id.in_(all_food_ids)).all()
    by_food_id: dict[int, list[FoodNutrient]] = {}
    for row in rows:
        by_food_id.setdefault(row.food_id, []).append(row)

    drv_profile = (profile.sex, profile.is_pregnant, profile.is_lactating)
    totals = aggregate_nutrients(items, by_food_id)  # divide_by=1 — this is a day total, not per-serving
    energy_result = calculate_energy_target(profile)
    energy_target, energy_goal_adjusted = energy_result if energy_result is not None else (None, False)
    protein_target = calculate_protein_target_g(profile)

    nutrients_out = []
    for key, amount in totals.items():
        nutrient_def = NUTRIENTS.get(key)
        if nutrient_def is None:
            continue
        # energy/protein targets are personalized calculations, not a
        # sex/life-stage table lookup — resolve_drv() correctly returns None
        # for them (see nutrients.py), so they're handled separately here
        if key == "energy":
            energy_coverage = coverage_for_nutrient(items, by_food_id, key)
            nutrients_out.append(
                _nutrient_amount_out(
                    key, nutrient_def, amount, energy_target, goal_adjusted=energy_goal_adjusted,
                    coverage=energy_coverage,
                )
            )
            continue
        drv = protein_target if key == "protein" else resolve_drv(key, drv_profile)
        coverage = coverage_for_nutrient(items, by_food_id, key)
        nutrients_out.append(_nutrient_amount_out(key, nutrient_def, amount, drv, coverage=coverage))
    nutrients_out.sort(key=lambda n: n.name)
    return NutrientGaps(nutrients_out=nutrients_out, totals=totals, by_food_id=by_food_id)


def _compute_day_summary(entry_date: date, profile: Profile, db: Session) -> schemas.DiarySummaryOut:
    """The full live computation for one diary day — shared by the "Live
    Mode" GET endpoint below and the snapshot-creation endpoint, which
    freezes this exact output rather than recomputing its own version of
    it. See docs/live-vs-snapshot-mode.md."""
    entries = (
        db.query(DiaryEntry)
        .filter(DiaryEntry.profile_id == profile.id, DiaryEntry.entry_date == entry_date)
        .all()
    )

    food_ids = {e.food_id for e in entries if e.food_id is not None}
    recipe_ids = {e.recipe_id for e in entries if e.recipe_id is not None}
    foods_by_id = {f.id: f for f in db.query(Food).filter(Food.id.in_(food_ids)).all()}
    recipes_by_id = {r.id: r for r in db.query(Recipe).filter(Recipe.id.in_(recipe_ids)).all()}

    entries_out = [_entry_out(e, foods_by_id, recipes_by_id) for e in entries]

    gaps = _compute_nutrient_gaps(entries, foods_by_id, recipes_by_id, profile, db)
    nutrients_out, totals, by_food_id = gaps.nutrients_out, gaps.totals, gaps.by_food_id

    day_items = expand_entries_to_weighted_foods(entries, foods_by_id, recipes_by_id, db)
    absorbed = compute_absorbed_protein_with_coverage(day_items)
    target_g = calculate_protein_target_g(profile)
    absorbed_protein_out = (
        schemas.AbsorbedProteinOut(
            total_protein_g=absorbed.total_protein_g,
            diaas_absorbed_g=absorbed.diaas_absorbed_g,
            pdcaas_absorbed_g=absorbed.pdcaas_absorbed_g,
            target_g=target_g,
            diaas_percent_drv=(
                absorbed.diaas_absorbed_g / target_g * 100
                if absorbed.diaas_absorbed_g is not None and target_g
                else None
            ),
            pdcaas_percent_drv=(
                absorbed.pdcaas_absorbed_g / target_g * 100
                if absorbed.pdcaas_absorbed_g is not None and target_g
                else None
            ),
            diaas_coverage_fraction=absorbed.diaas_coverage_fraction,
            pdcaas_coverage_fraction=absorbed.pdcaas_coverage_fraction,
        )
        if absorbed is not None
        else None
    )

    leucine_threshold_g = leucine_threshold_for_age(calculate_age(profile))

    iron_out: list[schemas.MealIronBioavailabilityOut] = []
    protein_distribution_out: list[schemas.MealProteinDistributionOut] = []
    owner = db.get(User, profile.user_id)
    for meal in ordered_meal_keys(owner, {e.meal for e in entries}):
        meal_entries = [e for e in entries if e.meal == meal]
        if not meal_entries:
            continue
        meal_items = expand_entries_to_weighted_foods(meal_entries, foods_by_id, recipes_by_id, db)

        distribution = compute_meal_protein_distribution(meal, meal_items, leucine_threshold_g)
        if distribution is not None:
            protein_distribution_out.append(
                schemas.MealProteinDistributionOut(
                    meal=distribution.meal,
                    protein_g=distribution.protein_g,
                    leucine_g=distribution.leucine_g,
                    leucine_threshold_g=distribution.leucine_threshold_g,
                    meets_leucine_threshold=distribution.meets_leucine_threshold,
                )
            )

        iron_splits: list[IronSplit] = []
        vitamin_c_mg = 0.0
        has_mfp = False
        for item in meal_items:
            nutrients_by_key = {row.nutrient_key: row.amount_per_100g for row in by_food_id.get(item.food.id, [])}
            scale = item.quantity_g / 100
            total_iron_mg = nutrients_by_key.get("iron", 0.0) * scale
            measured_heme_mg = nutrients_by_key.get("iron_heme")
            measured_non_heme_mg = nutrients_by_key.get("iron_non_heme")
            if total_iron_mg > 0 or measured_heme_mg is not None or measured_non_heme_mg is not None:
                iron_splits.append(
                    split_food_iron(
                        item.food.name,
                        total_iron_mg,
                        measured_heme_mg * scale if measured_heme_mg is not None else None,
                        measured_non_heme_mg * scale if measured_non_heme_mg is not None else None,
                    )
                )
            vitamin_c_mg += nutrients_by_key.get("vitamin_c", 0.0) * scale
            if is_meat_fish_poultry(item.food.name):
                has_mfp = True

        estimate = estimate_meal_iron_absorption(iron_splits, vitamin_c_mg, has_mfp)
        if estimate is not None:
            iron_out.append(
                schemas.MealIronBioavailabilityOut(
                    meal=meal,
                    heme_iron_mg=estimate.heme_iron_mg,
                    non_heme_iron_mg=estimate.non_heme_iron_mg,
                    vitamin_c_mg=estimate.vitamin_c_mg,
                    absorbed_heme_mg=estimate.absorbed_heme_mg,
                    absorbed_non_heme_mg=estimate.absorbed_non_heme_mg,
                    absorbed_total_mg=estimate.absorbed_total_mg,
                    non_heme_absorption_tier=estimate.non_heme_absorption_tier,
                    iron_split_source=estimate.iron_split_source,
                )
            )

    cp_estimate = estimate_calcium_phosphorus(totals.get("calcium", 0.0), totals.get("phosphorus", 0.0))
    calcium_phosphorus = (
        schemas.CalciumPhosphorusOut(
            calcium_mg=cp_estimate.calcium_mg,
            phosphorus_mg=cp_estimate.phosphorus_mg,
            ratio=cp_estimate.ratio,
            guidance=cp_estimate.guidance,
        )
        if cp_estimate is not None
        else None
    )

    nak_estimate = estimate_sodium_potassium(totals.get("sodium", 0.0), totals.get("potassium", 0.0))
    sodium_potassium = (
        schemas.SodiumPotassiumOut(
            sodium_mg=nak_estimate.sodium_mg,
            potassium_mg=nak_estimate.potassium_mg,
            ratio=nak_estimate.ratio,
            guidance=nak_estimate.guidance,
        )
        if nak_estimate is not None
        else None
    )

    return schemas.DiarySummaryOut(
        entries=entries_out,
        nutrients=nutrients_out,
        iron_bioavailability=iron_out,
        calcium_phosphorus=calcium_phosphorus,
        sodium_potassium=sodium_potassium,
        protein_distribution=protein_distribution_out,
        absorbed_protein=absorbed_protein_out,
    )


@router.get("", response_model=schemas.DiarySummaryOut)
def get_day(
    entry_date: date, profile: Profile = Depends(get_owned_profile), db: Session = Depends(get_db)
):
    """Live Mode (the only mode this endpoint has ever had): always
    recomputed from current code and data. See /snapshot for Snapshot Mode
    — reproducing a day exactly as scored on the day it was explicitly
    snapshotted."""
    return _compute_day_summary(entry_date, profile, db)


@router.post("/snapshot", response_model=schemas.DiarySnapshotOut, status_code=201)
def create_snapshot(
    entry_date: date,
    current_user: User = Depends(get_current_user),
    profile: Profile = Depends(get_owned_profile),
    db: Session = Depends(get_db),
):
    """Freezes today's live computation for entry_date so it can be
    reproduced later even after methodology_version moves on. Explicit and
    one-shot: snapshots are never taken automatically, and once taken are
    immutable (never silently re-taken/overwritten) — see
    docs/live-vs-snapshot-mode.md for why. 409 if this day is already
    snapshotted; 422 if there's nothing to snapshot (no entries that day);
    403 if a free-plan user has reached FREE_TIER_SNAPSHOT_LIMIT (see
    docs/product-led-growth-review.md — tied to real per-snapshot storage
    cost, not an arbitrary lock)."""
    existing = (
        db.query(DiarySnapshot)
        .filter(DiarySnapshot.profile_id == profile.id, DiarySnapshot.entry_date == entry_date)
        .one_or_none()
    )
    if existing is not None:
        raise HTTPException(status_code=409, detail="This day already has a snapshot — snapshots are immutable")

    if effective_plan(current_user) not in (PLAN_PAID, PLAN_PROFESSIONAL, PLAN_ENTERPRISE):
        snapshot_count = db.query(DiarySnapshot).filter(DiarySnapshot.profile_id == profile.id).count()
        if snapshot_count >= FREE_TIER_SNAPSHOT_LIMIT:
            raise HTTPException(
                status_code=403,
                detail=(
                    f"Free accounts are limited to {FREE_TIER_SNAPSHOT_LIMIT} diary snapshots — "
                    "upgrade to Pro for unlimited snapshots"
                ),
            )

    summary = _compute_day_summary(entry_date, profile, db)
    if not summary.entries:
        raise HTTPException(status_code=422, detail="Nothing logged this day — nothing to snapshot")

    snapshot = DiarySnapshot(
        user_id=current_user.id,
        profile_id=profile.id,
        entry_date=entry_date,
        summary_json=summary.model_dump(mode="json"),
        drv_methodology_version=DRV_METHODOLOGY_VERSION,
        scoring_methodology_version=SCORING_METHODOLOGY_VERSION,
    )
    db.add(snapshot)
    db.commit()
    db.refresh(snapshot)

    return schemas.DiarySnapshotOut(
        entry_date=snapshot.entry_date,
        drv_methodology_version=snapshot.drv_methodology_version,
        scoring_methodology_version=snapshot.scoring_methodology_version,
        created_at=snapshot.created_at,
        summary=summary,
    )


@router.get("/snapshot", response_model=schemas.DiarySnapshotOut | None)
def get_snapshot(
    entry_date: date, profile: Profile = Depends(get_owned_profile), db: Session = Depends(get_db)
):
    """Snapshot Mode: returns the frozen summary exactly as computed at
    snapshot time, or None if this day was never snapshotted (it only ever
    existed in Live Mode — see docs/live-vs-snapshot-mode.md)."""
    snapshot = (
        db.query(DiarySnapshot)
        .filter(DiarySnapshot.profile_id == profile.id, DiarySnapshot.entry_date == entry_date)
        .one_or_none()
    )
    if snapshot is None:
        return None

    return schemas.DiarySnapshotOut(
        entry_date=snapshot.entry_date,
        drv_methodology_version=snapshot.drv_methodology_version,
        scoring_methodology_version=snapshot.scoring_methodology_version,
        created_at=snapshot.created_at,
        summary=schemas.DiarySummaryOut.model_validate(snapshot.summary_json),
    )


def _find_worst_gap(
    nutrients_out: list[schemas.NutrientAmountOut], goal_keys: list[str] | None = None,
) -> schemas.NutrientAmountOut | None:
    """The single lowest-%DRV nutrient for a day, excluding energy — a
    calorie target isn't a "gap" in the same sense. Shared by
    /gap-suggestions and /meal-optimize so they always agree on what
    "the" gap is.

    `goal_keys` (prompt 2.2 — a profile's active goals, from
    goals.goal_keys_of) lets goals like "longevity" or "athletic_strength"
    nudge which nutrient counts as "the" gap: candidates are ranked by
    percent_drv divided by a goal-derived multiplier (see
    goal_nutrient_priorities.py), so an emphasized nutrient effectively
    looks more urgent — a real behavioural difference between goals,
    not just a cosmetic label, while a genuinely severe unrelated gap can
    still win (the boost is modest by design).

    The boost only ever applies to a nutrient still below 100% DRV — a
    nutrient already at/above target is never boosted, so it can never
    outrank a genuinely deficient one just because a goal happens to
    emphasize it (PR review: with an unconditional boost, a longevity
    profile with calcium at 90% and magnesium at 110% would divide
    magnesium's 110 by 1.3 to ~84.6, ranking it "worse" than calcium's
    real 90% deficiency — exactly backwards)."""
    candidates = [n for n in nutrients_out if n.percent_drv is not None and n.key != "energy"]
    if not candidates:
        return None
    multipliers = nutrient_priority_multipliers(goal_keys or [])

    def effective_percent_drv(n: schemas.NutrientAmountOut) -> float:
        if n.percent_drv >= 100:
            return n.percent_drv
        return n.percent_drv / multipliers.get(n.key, 1.0)

    return min(candidates, key=effective_percent_drv)


def _rank_foods_by_nutrient(
    db: Session, nutrient_key: str, limit: int, profile: Profile | None = None
) -> list[tuple[Food, float]]:
    """Real foods carrying the most of a given nutrient per 100g, paired
    with that amount — the candidate pool both /gap-suggestions and
    /meal-optimize draw from. When profile is given, a hard-excluded
    food (allergy/religious requirement/dietary pattern) never fills one of
    these slots — over-fetches before filtering so exclusions don't quietly
    shrink the result below `limit`.

    Sorting by amount_per_100g.desc() means a data_quality-implausible
    value (see data_quality.py) would otherwise rank first every time —
    over-fetches for that reason too, same as the dietary-exclusion case."""
    fetch_limit = limit if profile is None else limit * 3
    rows = (
        db.query(FoodNutrient)
        .filter(FoodNutrient.nutrient_key == nutrient_key)
        .order_by(FoodNutrient.amount_per_100g.desc())
        .limit(fetch_limit * 3)
        .all()
    )
    rows = [r for r in rows if not is_implausible(nutrient_key, r.amount_per_100g)][:fetch_limit]
    foods_by_id = {f.id: f for f in db.query(Food).filter(Food.id.in_([r.food_id for r in rows])).all()}
    ranked = [(foods_by_id[r.food_id], r.amount_per_100g) for r in rows if r.food_id in foods_by_id]
    if profile is not None:
        allowed_ids = {f.id for f in filter_excluded_foods([f for f, _ in ranked], db, profile)}
        ranked = [(f, amount) for f, amount in ranked if f.id in allowed_ids]
    return ranked[:limit]


def _rank_recipes_by_nutrient(
    db: Session, nutrient_key: str, limit: int, current_user: User, profile: Profile
) -> list[tuple[Recipe, list[WeightedFood], float]]:
    """Real recipes (the user's own, shared with them, or public) carrying
    the most of a given nutrient per serving, paired with their ingredients
    already expanded to 1 serving, and the real simulated one-serving
    amount itself — the "add a whole recipe" counterpart to
    _rank_foods_by_nutrient's "add one food". Ranked the same way: actually
    simulated per-serving nutrient totals, not an estimate. Recipe
    visibility (own/shared/public) is account-level; dietary filtering is
    the specific profile's."""
    shared_recipe_ids = db.query(RecipeShare.recipe_id).filter(RecipeShare.shared_with_user_id == current_user.id)
    visible_recipes = (
        db.query(Recipe)
        .filter(
            or_(
                Recipe.user_id == current_user.id,
                Recipe.is_public.is_(True),
                Recipe.id.in_(shared_recipe_ids),
            )
        )
        .all()
    )
    visible_recipes = filter_excluded_recipes(visible_recipes, db, profile)
    if not visible_recipes:
        return []

    ingredients_by_recipe_id: dict[int, list[RecipeIngredient]] = {}
    for row in db.query(RecipeIngredient).filter(
        RecipeIngredient.recipe_id.in_([r.id for r in visible_recipes])
    ).all():
        ingredients_by_recipe_id.setdefault(row.recipe_id, []).append(row)

    all_food_ids = {i.food_id for rows in ingredients_by_recipe_id.values() for i in rows}
    foods_by_id = {f.id: f for f in db.query(Food).filter(Food.id.in_(all_food_ids)).all()}
    nutrient_rows = db.query(FoodNutrient).filter(
        FoodNutrient.food_id.in_(all_food_ids), FoodNutrient.nutrient_key == nutrient_key
    ).all()
    by_food_id: dict[int, list[FoodNutrient]] = {}
    for row in nutrient_rows:
        by_food_id.setdefault(row.food_id, []).append(row)

    ranked: list[tuple[Recipe, list[WeightedFood], float]] = []
    for recipe in visible_recipes:
        ingredients = ingredients_by_recipe_id.get(recipe.id)
        if not ingredients:
            continue
        items = scale_recipe_ingredients(ingredients, recipe.servings, 1.0, foods_by_id)
        amount = aggregate_nutrients(items, by_food_id).get(nutrient_key, 0.0)
        if amount <= 0:
            continue
        ranked.append((recipe, items, amount))

    ranked.sort(key=lambda t: t[2], reverse=True)
    return ranked[:limit]


@router.get("/gap-suggestions", response_model=schemas.GapSuggestionOut | None)
def get_gap_suggestions(
    entry_date: date,
    limit: int = 8,
    profile: Profile = Depends(get_owned_profile),
    db: Session = Depends(get_db),
):
    """Picks the single nutrient with the lowest %DRV for the given day
    and ranks real foods by how much of that nutrient they carry per 100g.
    Returns None if nothing's logged yet, or if nothing logged has a DRV to
    compare against.

    Prompt 3.2: reuses the exact same medical-constraint guardrail
    /api/recommendations/* already enforces (recommendation_safety.
    assess_eligibility) — a profile with an unacknowledged medical dietary
    constraint gets a non-None response with disabled_reason set instead
    of silently computing a suggestion this feature has no way to know is
    safe against a prescribed diet. Checked first, before any other query,
    same ordering recommendations.py uses."""
    eligibility = assess_eligibility(profile, db)
    if not eligibility.enabled:
        return schemas.GapSuggestionOut(
            disabled_reason=eligibility.disabled_reason, disabled_reason_code=disabled_reason_code_out(eligibility),
        )

    entries = (
        db.query(DiaryEntry)
        .filter(DiaryEntry.profile_id == profile.id, DiaryEntry.entry_date == entry_date)
        .all()
    )

    food_ids = {e.food_id for e in entries if e.food_id is not None}
    recipe_ids = {e.recipe_id for e in entries if e.recipe_id is not None}
    foods_by_id = {f.id: f for f in db.query(Food).filter(Food.id.in_(food_ids)).all()}
    recipes_by_id = {r.id: r for r in db.query(Recipe).filter(Recipe.id.in_(recipe_ids)).all()}

    gaps = _compute_nutrient_gaps(entries, foods_by_id, recipes_by_id, profile, db)
    worst = _find_worst_gap(gaps.nutrients_out, goal_keys_of(profile))
    if worst is None:
        return None

    ranked_foods = _rank_foods_by_nutrient(db, worst.key, limit, profile)

    return schemas.GapSuggestionOut(
        nutrient_key=worst.key,
        nutrient_name=worst.name,
        unit=worst.unit,
        percent_drv=worst.percent_drv,
        foods=[
            schemas.FoodNutrientRankOut(food_id=food.id, food_name=food.name, amount_per_100g=amount)
            for food, amount in ranked_foods
        ],
    )


@router.get("/meal-optimize", response_model=schemas.MealOptimizationOut | None)
def get_meal_optimization(
    entry_date: date,
    meal: schemas.Meal,
    limit: int = 5,
    max_additional_cost: float | None = None,
    current_user: User = Depends(get_current_user),
    profile: Profile = Depends(get_owned_profile),
    db: Session = Depends(get_db),
):
    """Nutri-Matic's flagship feature: real, simulated additions and
    same-family swaps for one logged meal that measurably close the day's
    single worst nutrient gap. See optimizer.py for the full design and
    what's deliberately out of scope (per-cost/per-serving ranking).
    Returns None if the meal has no entries, or there's no gap to target.

    Prompt 3.2: same medical-constraint guardrail as get_gap_suggestions
    above — see its docstring."""
    eligibility = assess_eligibility(profile, db)
    if not eligibility.enabled:
        return schemas.MealOptimizationOut(
            meal=meal,
            disabled_reason=eligibility.disabled_reason, disabled_reason_code=disabled_reason_code_out(eligibility),
        )

    entries = (
        db.query(DiaryEntry)
        .filter(DiaryEntry.profile_id == profile.id, DiaryEntry.entry_date == entry_date)
        .all()
    )
    meal_entries = [e for e in entries if e.meal == meal]
    if not meal_entries:
        return None

    food_ids = {e.food_id for e in entries if e.food_id is not None}
    recipe_ids = {e.recipe_id for e in entries if e.recipe_id is not None}
    foods_by_id = {f.id: f for f in db.query(Food).filter(Food.id.in_(food_ids)).all()}
    recipes_by_id = {r.id: r for r in db.query(Recipe).filter(Recipe.id.in_(recipe_ids)).all()}

    gaps = _compute_nutrient_gaps(entries, foods_by_id, recipes_by_id, profile, db)
    worst = _find_worst_gap(gaps.nutrients_out, goal_keys_of(profile))
    if worst is None:
        return None

    other_entries = [e for e in entries if e.meal != meal]
    meal_recipe_entries = [e for e in meal_entries if e.recipe_id is not None]
    meal_food_entries = [e for e in meal_entries if e.food_id is not None]

    other_items = expand_entries_to_weighted_foods(other_entries, foods_by_id, recipes_by_id, db)
    other_items += expand_entries_to_weighted_foods(meal_recipe_entries, foods_by_id, recipes_by_id, db)
    swappable_items = expand_entries_to_weighted_foods(meal_food_entries, foods_by_id, recipes_by_id, db)

    # "add" suggestions shouldn't just be "eat more of what's already in this
    # meal" — that's what the swap suggestions (and simply logging more of
    # it) already cover; excluded here so every add suggestion is a genuinely
    # new option
    already_in_meal = {item.food.id for item in swappable_items}
    gap_candidates = [
        food
        for food, _amount in _rank_foods_by_nutrient(db, worst.key, 8, profile)
        if food.id not in already_in_meal
    ]

    already_logged_recipe_ids = {e.recipe_id for e in meal_recipe_entries}
    recipe_gap_candidates = [
        (recipe, items)
        for recipe, items, _amount in _rank_recipes_by_nutrient(db, worst.key, 8, current_user, profile)
        if recipe.id not in already_logged_recipe_ids
    ]

    prices_by_food_id = load_prices_by_food_id(db, current_user.id)

    suggestions = suggest_meal_optimizations(
        db,
        other_items,
        swappable_items,
        gaps.by_food_id,
        worst.key,
        worst.adult_drv or 0.0,
        gap_candidates,
        limit,
        target_nutrient_name=worst.name,
        prices_by_food_id=prices_by_food_id,
        max_additional_cost=max_additional_cost,
        recipe_gap_candidates=recipe_gap_candidates,
        profile=profile,
    )

    return schemas.MealOptimizationOut(
        meal=meal,
        target_nutrient_key=worst.key,
        target_nutrient_name=worst.name,
        suggestions=[
            schemas.OptimizationSuggestionOut(
                action=s.action,
                food_id=s.food_id,
                food_name=s.food_name,
                quantity_g=s.quantity_g,
                replaces_food_id=s.replaces_food_id,
                replaces_food_name=s.replaces_food_name,
                before_percent_drv=s.before_percent_drv,
                after_percent_drv=s.after_percent_drv,
                improvement=s.improvement,
                calories_added=s.calories_added,
                improvement_per_100kcal=s.improvement_per_100kcal,
                estimated_cost=s.estimated_cost,
                rationale=s.rationale,
                recipe_id=s.recipe_id,
                quantity_servings=s.quantity_servings,
            )
            for s in suggestions
        ],
    )


@router.get("/quick-add", response_model=schemas.QuickAddOut)
def get_quick_add(
    limit: int = 10,
    current_user: User = Depends(get_current_user),
    profile: Profile = Depends(get_owned_profile),
    db: Session = Depends(get_db),
):
    # Unbounded over a long-lived account this would scan the profile's entire
    # logging history on every call; recent/frequent groupings only need a
    # bounded recent window, so cap it rather than loading every entry ever.
    entries = (
        db.query(DiaryEntry)
        .filter(DiaryEntry.profile_id == profile.id)
        .order_by(DiaryEntry.entry_date.desc())
        .limit(2000)
        .all()
    )

    groups: dict[tuple[str, int], dict] = {}
    for entry in entries:
        key = ("food", entry.food_id) if entry.food_id is not None else ("recipe", entry.recipe_id)
        group = groups.setdefault(key, {"count": 0, "last_entry": entry})
        group["count"] += 1
        if entry.entry_date > group["last_entry"].entry_date:
            group["last_entry"] = entry

    food_ids = {obj_id for kind, obj_id in groups if kind == "food"}
    recipe_ids = {obj_id for kind, obj_id in groups if kind == "recipe"}
    foods_by_id = {f.id: f for f in db.query(Food).filter(Food.id.in_(food_ids)).all()}
    # Only recipes this account can still log: a recipe someone shared and
    # later unshared stays in old diary entries, but offering it here would
    # fail when tapped (POST /api/diary checks the same visibility rule).
    # A missing recipe shouldn't occur at all (deleting one turns its entries
    # into its ingredients, recipe_references.py), but is skipped the same way.
    recipes_by_id = {
        r.id: r
        for r in db.query(Recipe).filter(Recipe.id.in_(recipe_ids)).all()
        if is_recipe_visible(r, current_user, db)
    }

    items: list[schemas.QuickAddItemOut] = []
    for (kind, obj_id), group in groups.items():
        if kind == "recipe" and obj_id not in recipes_by_id:
            continue
        entry = group["last_entry"]
        items.append(
            schemas.QuickAddItemOut(
                food_id=entry.food_id,
                food_name=foods_by_id[entry.food_id].name if entry.food_id else None,
                recipe_id=entry.recipe_id,
                recipe_name=recipes_by_id[entry.recipe_id].name if entry.recipe_id else None,
                quantity_g=entry.quantity_g,
                quantity_servings=entry.quantity_servings,
                last_logged=entry.entry_date,
                log_count=group["count"],
            )
        )

    recent = sorted(items, key=lambda i: i.last_logged, reverse=True)[:limit]
    frequent = sorted(items, key=lambda i: (i.log_count, i.last_logged), reverse=True)[:limit]

    return schemas.QuickAddOut(recent=recent, frequent=frequent)


def _compute_trends(
    start_date: date, end_date: date, group_by: GroupBy, profile: Profile, db: Session
) -> schemas.DiaryTrendsOut:
    """Shared by the Live Mode /trends endpoint below and the clinician
    dashboard's per-client trends view (routers/clinician.py) — same
    reasoning as _compute_day_summary: freeze nothing, just let the caller
    supply whichever Profile's entries to compute against."""
    entries = (
        db.query(DiaryEntry)
        .filter(
            DiaryEntry.profile_id == profile.id,
            DiaryEntry.entry_date >= start_date,
            DiaryEntry.entry_date <= end_date,
        )
        .all()
    )

    entries_by_date: dict[date, list[DiaryEntry]] = {}
    for entry in entries:
        entries_by_date.setdefault(entry.entry_date, []).append(entry)

    food_ids = {e.food_id for e in entries if e.food_id is not None}
    recipe_ids = {e.recipe_id for e in entries if e.recipe_id is not None}
    foods_by_id = {f.id: f for f in db.query(Food).filter(Food.id.in_(food_ids)).all()}
    recipes_by_id = {r.id: r for r in db.query(Recipe).filter(Recipe.id.in_(recipe_ids)).all()}

    drv_profile = (profile.sex, profile.is_pregnant, profile.is_lactating)
    energy_result = calculate_energy_target(profile)
    energy_target, energy_goal_adjusted = energy_result if energy_result is not None else (None, False)
    protein_target = calculate_protein_target_g(profile)

    # expand every day up front so the FoodNutrient lookup below can run once
    # for the whole date range's food set, instead of once per day (which,
    # over a multi-month trend range, meant the same commonly-eaten foods'
    # nutrient rows were re-fetched on every single day they appeared)
    day_items: dict[date, list] = {}
    all_food_ids: set[int] = set()
    for day, day_entries in entries_by_date.items():
        items = expand_entries_to_weighted_foods(day_entries, foods_by_id, recipes_by_id, db)
        day_items[day] = items
        all_food_ids.update(item.food.id for item in items)

    nutrient_rows = db.query(FoodNutrient).filter(FoodNutrient.food_id.in_(all_food_ids)).all()
    by_food_id: dict[int, list[FoodNutrient]] = {}
    for row in nutrient_rows:
        by_food_id.setdefault(row.food_id, []).append(row)

    day_totals: dict[date, dict[str, float]] = {
        day: aggregate_nutrients(items, by_food_id) for day, items in day_items.items()
    }

    # items grouped the same way bucket_day_totals groups day_totals, so
    # coverage can be computed across every logged day in a bucket, not
    # just one day at a time — a nutrient covered on 1 of a bucket's 7
    # logged days must read as low-coverage for the bucket as a whole,
    # not silently averaged away.
    items_by_bucket: dict[tuple[date, date], list] = {}
    for day, items in day_items.items():
        items_by_bucket.setdefault(bucket_bounds(day, group_by), []).extend(items)

    buckets_out = []
    for bucket in bucket_day_totals(day_totals, group_by):
        bucket_items = items_by_bucket[(bucket.bucket_start, bucket.bucket_end)]
        nutrients_out = []
        for key, avg_amount in bucket.avg_nutrients.items():
            nutrient_def = NUTRIENTS.get(key)
            if nutrient_def is None:
                continue
            if key == "energy":
                energy_coverage = coverage_for_nutrient(bucket_items, by_food_id, key)
                nutrients_out.append(
                    _trend_nutrient_out(
                        key, nutrient_def, avg_amount, energy_target, goal_adjusted=energy_goal_adjusted,
                        coverage=energy_coverage,
                    )
                )
                continue
            drv = protein_target if key == "protein" else resolve_drv(key, drv_profile)
            coverage = coverage_for_nutrient(bucket_items, by_food_id, key)
            nutrients_out.append(_trend_nutrient_out(key, nutrient_def, avg_amount, drv, coverage=coverage))
        nutrients_out.sort(key=lambda n: n.name)
        buckets_out.append(
            schemas.TrendBucketOut(
                bucket_start=bucket.bucket_start,
                bucket_end=bucket.bucket_end,
                logged_days=bucket.logged_days,
                nutrients=nutrients_out,
            )
        )

    return schemas.DiaryTrendsOut(group_by=group_by, buckets=buckets_out)


@router.get("/trends", response_model=schemas.DiaryTrendsOut)
def get_trends(
    start_date: date,
    end_date: date,
    group_by: GroupBy = "week",
    profile: Profile = Depends(get_owned_profile),
    db: Session = Depends(get_db),
):
    return _compute_trends(start_date, end_date, group_by, profile, db)


FIND_MIN_QUERY_LENGTH = 2
FIND_RESULT_LIMIT = 20


def _like_pattern(text: str) -> str:
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


@router.get("/find", response_model=list[schemas.DiaryFindResult])
def find_in_diary(q: str, profile: Profile = Depends(get_owned_profile), db: Session = Depends(get_db)):
    """Foods and recipes this profile has logged whose name contains `q`
    (case-insensitive), most recently logged first, each with the last
    date it was logged so the page can jump to that day."""
    text = q.strip()
    if len(text) < FIND_MIN_QUERY_LENGTH:
        raise HTTPException(status_code=422, detail=f"Type at least {FIND_MIN_QUERY_LENGTH} characters")
    pattern = _like_pattern(text)
    results: list[schemas.DiaryFindResult] = []

    food_rows = (
        db.query(Food.id, Food.name, func.max(DiaryEntry.entry_date), func.count(DiaryEntry.id))
        .join(DiaryEntry, DiaryEntry.food_id == Food.id)
        .filter(DiaryEntry.profile_id == profile.id, Food.name.ilike(pattern, escape="\\"))
        .group_by(Food.id, Food.name)
        .order_by(func.max(DiaryEntry.entry_date).desc(), Food.name)
        .limit(FIND_RESULT_LIMIT)
        .all()
    )
    results += [
        schemas.DiaryFindResult(kind="food", food_id=fid, recipe_id=None, name=name, last_logged=last, times_logged=n)
        for fid, name, last, n in food_rows
    ]
    recipe_rows = (
        db.query(Recipe.id, Recipe.name, func.max(DiaryEntry.entry_date), func.count(DiaryEntry.id))
        .join(DiaryEntry, DiaryEntry.recipe_id == Recipe.id)
        .filter(DiaryEntry.profile_id == profile.id, Recipe.name.ilike(pattern, escape="\\"))
        .group_by(Recipe.id, Recipe.name)
        .order_by(func.max(DiaryEntry.entry_date).desc(), Recipe.name)
        .limit(FIND_RESULT_LIMIT)
        .all()
    )
    results += [
        schemas.DiaryFindResult(kind="recipe", food_id=None, recipe_id=rid, name=name, last_logged=last, times_logged=n)
        for rid, name, last, n in recipe_rows
    ]
    results.sort(key=lambda r: (-r.last_logged.toordinal(), r.name.lower()))
    return results[:FIND_RESULT_LIMIT]


@router.patch("/{entry_id}", response_model=schemas.DiaryEntryOut)
def update_entry(
    entry_id: int,
    body: schemas.DiaryEntryUpdate,
    profile: Profile = Depends(get_owned_profile),
    db: Session = Depends(get_db),
):
    """Changes an entry's amount and/or meal in place. A food entry takes
    quantity_g, a recipe entry quantity_servings; the other is a 422.
    409 if the entry changed since the caller loaded it."""
    entry = db.get(DiaryEntry, entry_id)
    if entry is None or entry.profile_id != profile.id:
        raise HTTPException(status_code=404, detail="Diary entry not found")
    if body.meal is None and body.quantity_g is None and body.quantity_servings is None:
        raise HTTPException(status_code=422, detail="Nothing to change: give meal, quantity_g or quantity_servings")
    if body.quantity_g is not None and entry.food_id is None:
        raise HTTPException(status_code=422, detail="This is a recipe entry: change quantity_servings instead")
    if body.quantity_servings is not None and entry.recipe_id is None:
        raise HTTPException(status_code=422, detail="This is a food entry: change quantity_g instead")
    if entry.version != body.expected_version:
        raise HTTPException(status_code=409, detail="This entry changed since you loaded it. Reload and try again.")

    if body.meal is not None:
        require_meal(db, profile.user_id, body.meal)
        entry.meal = body.meal
    if body.quantity_g is not None:
        entry.quantity_g = body.quantity_g
    if body.quantity_servings is not None:
        entry.quantity_servings = body.quantity_servings
    try:
        commit_entry_mutation(db)
    except EntryConflict:
        raise HTTPException(
            status_code=409, detail="This entry changed since you loaded it. Reload and try again."
        ) from None
    db.refresh(entry)
    foods_by_id = {entry.food_id: db.get(Food, entry.food_id)} if entry.food_id else {}
    recipes_by_id = {entry.recipe_id: db.get(Recipe, entry.recipe_id)} if entry.recipe_id else {}
    return _entry_out(entry, foods_by_id, recipes_by_id)


@router.delete("/{entry_id}", status_code=204)
def delete_entry(entry_id: int, profile: Profile = Depends(get_owned_profile), db: Session = Depends(get_db)):
    entry = db.get(DiaryEntry, entry_id)
    if entry is None or entry.profile_id != profile.id:
        raise HTTPException(status_code=404, detail="Diary entry not found")
    db.delete(entry)
    db.commit()
