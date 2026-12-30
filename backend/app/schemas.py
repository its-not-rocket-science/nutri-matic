from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from .data_quality import implausibility_reason
from .meal_categories import MAX_NAME_LENGTH, MEAL_KEY_PATTERN
from .methodology import DRV_METHODOLOGY_VERSION
from .nutrient_gap_analysis import MINIMUM_COVERAGE_FOR_STATUS
from .nutrients import NutrientDef

Sex = Literal["male", "female"]
ActivityLevel = Literal["sedentary", "light", "moderate", "active", "very_active"]
# A built-in meal, or one of the account's custom meals ("custom-<id>").
# Whether a custom key exists on the account is checked by the router
# (meal_categories.require_meal), since it depends on who is asking.
Meal = Annotated[str, StringConstraints(pattern=MEAL_KEY_PATTERN)]
BuiltinMeal = Literal["breakfast", "lunch", "dinner", "snack"]


class MealCategoryOut(BaseModel):
    key: str
    name: str
    # the built-in meal this one behaves like for suggestions
    base_meal: BuiltinMeal
    builtin: bool
    id: int | None = None


class MealCategoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=MAX_NAME_LENGTH * 2)
    base_meal: BuiltinMeal


class MealCategoryUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=MAX_NAME_LENGTH * 2)
    base_meal: BuiltinMeal | None = None


class MealOrderUpdate(BaseModel):
    keys: list[Meal] = Field(min_length=1, max_length=32)


class MealCategoryDeleteOut(BaseModel):
    moved_entries: int


class AminoAcidProfile(BaseModel):
    histidine: float | None = None
    isoleucine: float | None = None
    leucine: float | None = None
    lysine: float | None = None
    met_cys: float | None = Field(default=None, description="methionine + cysteine")
    phe_tyr: float | None = Field(default=None, description="phenylalanine + tyrosine")
    threonine: float | None = None
    tryptophan: float | None = None
    valine: float | None = None


class FoodCreate(BaseModel):
    name: str
    protein_g_per_100g: float
    amino_acids: AminoAcidProfile
    digestibility_diaas: AminoAcidProfile | None = None
    digestibility_diaas_source: str | None = None
    digestibility_pdcaas: float | None = None
    digestibility_pdcaas_source: str | None = None
    fdc_id: int | None = None
    data_type: str | None = None
    gtin_upc: str | None = None


class DietaryStatusOut(BaseModel):
    """Display-only — see dietary_filter.py's module docstring. Never
    "excluded": excluded items are dropped before display, not badged."""

    status: Literal["avoid", "unknown"]
    confidence: Literal["high", "low"]
    reasons: list[str]


class FoodOut(FoodCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    # only set on search/discovery results for a signed-in user with dietary
    # constraints — see dietary_filter.py. Absent (null) elsewhere, not a
    # claim that the food's been checked and is safe.
    dietary_status: DietaryStatusOut | None = None
    # only set on name-search results (search.search_foods_by_name_hits):
    # the preparation state read from the food's name and its user-facing
    # label (so dry and tinned chickpeas are never confused when logging),
    # and, when the result was reached through a regional synonym, that
    # synonym's relationship and note (e.g. "approx. UK semi-skimmed").
    # Absent (null) elsewhere.
    preparation_state: str | None = None
    preparation_label: str | None = None
    search_relationship: str | None = None
    search_note: str | None = None
    # name-search results that are a reviewed canonical food (tier 1,
    # docs/canonical-foods.md): its key, display name in the request
    # locale, and the source of the logged row ("USDA SR Legacy"). `name`
    # stays the FDC row's own name, which is what gets logged.
    canonical_key: str | None = None
    canonical_name: str | None = None
    canonical_source: str | None = None


class FoodListOut(BaseModel):
    items: list[FoodOut]
    total: int
    limit: int
    offset: int
    has_more: bool


class ExcludedIngredientOut(BaseModel):
    food_id: int
    name: str
    protein_g: float


class ScoreOut(BaseModel):
    method: str
    pattern_used: str
    score: float
    limiting_amino_acid: str
    per_aa_ratios: dict[str, float]
    digestibility_source: str | None = None
    # see methodology.SCORING_METHODOLOGY_VERSION — bumps whenever a change
    # to the scoring formula or reference patterns would alter this score
    # for the same input data
    methodology_version: str
    # coverage_fraction < 1.0 / is_partial True means this score was computed
    # from only the ingredients with complete amino acid + digestibility
    # data — see aggregation.compute_protein_quality_with_coverage.
    # excluded_ingredients lists exactly what was left out and how much
    # protein it represents. coverage_fraction is 1.0 and the list is empty
    # whenever every ingredient had complete data.
    coverage_fraction: float = 1.0
    is_partial: bool = False
    excluded_ingredients: list[ExcludedIngredientOut] = []


class RobustnessMetricOut(BaseModel):
    """One metric's Monte Carlo robustness result — see
    stock_recipes/robustness.py. baseline/display_rating/explanation are
    always present when the metric could be calculated at all;
    not_calculated_reason is set (and every numeric field null) when it
    couldn't — never a fabricated rating."""

    baseline: float | None = None
    median: float | None = None
    p10: float | None = None
    p90: float | None = None
    cv: float | None = None
    threshold: float | None = None
    prob_above_threshold: float | None = None
    top_influential: list[dict] = []
    optional_sensitivity: float | None = None
    unmatched_uncertainty_note: str | None = None
    display_rating: int | None = None
    explanation: str = ""
    not_calculated_reason: str | None = None
    # only meaningful for protein_quality_diaas/pdcaas and
    # absorbed_protein_diaas/pdcaas — see
    # aggregation.compute_protein_quality_with_coverage. None/empty for
    # every other metric.
    coverage_fraction: float | None = None
    excluded_foods: list[dict] = []


class RobustnessOut(BaseModel):
    """A stock recipe's current robustness analysis (models.RobustnessResult)
    — describes how stable this recipe's calculated nutrition is under
    plausible ingredient-quantity variation. NOT a health score, a
    suitability judgement, or a claim about the source recipe's own
    reliability — see docs/stock-recipes.md."""

    model_version: str
    computed_at: datetime
    simulation_count: int
    random_seed: int
    metrics: dict[str, RobustnessMetricOut]
    overall_rating: int | None
    overall_explanation: str


class NutrientProvenanceOut(BaseModel):
    key: str
    name: str
    fdc_nutrient_nbr: str
    amount_per_100g: float
    drv_source: str | None
    drv_confidence: str | None
    # see data_quality.implausibility_reason — set when this raw value is
    # thousands of times its own DRV (almost certainly a source data error).
    # Still shown here as-is; excluded from totals/suggestions elsewhere.
    implausible_reason: str | None = None


class FoodProvenanceOut(BaseModel):
    food_id: int
    food_name: str
    fdc_id: int | None
    data_type: str | None
    dataset_label: str | None
    gtin_upc: str | None
    digestibility_diaas_source: str | None
    digestibility_pdcaas_source: str | None
    nutrients: list[NutrientProvenanceOut]


class PhytateObservationOut(BaseModel):
    """One usable phytate observation for a food — see
    app.phytate_selection.SelectedObservation. `is_estimate` is true
    whenever match_relationship isn't a source-verified identity match
    (in practice, always true today — see ingest_phytate.classify_match's
    own docstring on why "exact" is never assigned automatically), so the
    frontend can label every value as a category/analogue estimate
    rather than imply source-confirmed precision it doesn't have."""

    compound_fraction: str
    family: str
    value: float
    unit: str
    basis: str
    value_qualifier: str
    source_dataset_name: str
    source_dataset_citation: str
    analytical_method: str | None
    match_relationship: str
    match_confidence: float | None
    is_estimate: bool
    preparation_compatible: bool | None
    explanation: str


class PhytateOut(BaseModel):
    food_id: int
    status: str  # no_data | insufficient_data | selected
    coverage: str
    explanation: str
    methodology_version: str
    observations: list[PhytateObservationOut]
    # true when the real observation count exceeded
    # routers.phytate.MAX_OBSERVATIONS_RETURNED and was truncated — see
    # that constant's comment for why a hard cap exists at all.
    truncated: bool


class ComplementSuggestionOut(BaseModel):
    food_id: int
    food_name: str
    # the DIAAS/PDCAAS score of 100g of the subject food + 100g of this
    # suggestion, actually computed — not a guess from raw amino acid content
    combined_score: float
    score_improvement: float


class ComplementOut(BaseModel):
    original_score: float
    limiting_amino_acid: str
    suggestions: list[ComplementSuggestionOut]
    methodology_version: str


class NutrientAmountOut(BaseModel):
    key: str
    name: str
    unit: str
    # per 100g for a food, per serving for a recipe, per day for a diary summary
    amount: float
    adult_drv: float | None
    percent_drv: float | None
    # provenance of adult_drv — see nutrients.NutrientDef.drv_source; null only
    # for nutrients with no DRV at all (adult_drv is also null in that case)
    drv_source: str | None
    # "live_confirmed" | "secondary_source" | null — see nutrients.NutrientDef.drv_confidence
    drv_confidence: str | None
    # see methodology.DRV_METHODOLOGY_VERSION — bumps whenever a change to
    # the DRV matrix or resolve_drv() would alter this figure for the same
    # profile/nutrient
    drv_methodology_version: str
    # see data_quality.implausibility_reason — set when `amount` is thousands
    # of times its own DRV (almost certainly a source data error, e.g. a
    # branded food's manufacturer-submitted value). Still shown as-is; this
    # amount has already been excluded from the total/suggestion it appears
    # in by the caller — the field is purely explanatory.
    implausible_reason: str | None = None
    # True only for the "energy" row when the target reflects a weight-loss
    # goal's calorie deficit (see energy_goal.py) rather than plain
    # maintenance EER — the frontend shows a visible note (not just a
    # tooltip) whenever this is set, so the deficit is never applied silently
    goal_adjusted: bool = False
    # Public-launch hardening prompt 3. Fraction (0-1) of the underlying
    # mass that had a known, plausible value for this nutrient — 1.0 for a
    # single food's own per-100g row (nothing to aggregate), lower for an
    # aggregated total (diary day, recipe, trend bucket) where some
    # contributing item didn't report this nutrient at all. Always present;
    # callers that never aggregate anything just always pass/default 1.0.
    coverage: float = 1.0
    # Set instead of trusting a low-coverage percent_drv — see
    # nutrient_gap_analysis.py's identical concept/wording (the canonical
    # service this mirrors). When this is set, percent_drv is deliberately
    # None: prompt 3's core fix is that missing data must never be
    # presented as a confirmed 0% of target.
    insufficient_data_reason: str | None = None

    @classmethod
    def build(
        cls,
        key: str,
        nutrient_def: NutrientDef,
        amount: float,
        drv: float | None,
        *,
        drv_source: str | None = None,
        drv_confidence: str | None = None,
        goal_adjusted: bool = False,
        coverage: float = 1.0,
        amount_is_per_100g: bool = True,
    ) -> "NutrientAmountOut":
        """Shared shaping logic for the call sites that turn a
        (nutrient_def, amount, drv) triple into this schema — food/recipe
        nutrients endpoints and the diary day/trends endpoints. Callers with
        a personalized override (currently just diary's/recipes' "energy"
        nutrient, whose source/confidence describe a BMR calculation rather
        than a table lookup) pass drv_source/drv_confidence explicitly;
        everyone else gets them straight from nutrient_def.

        `coverage` matters only for an aggregated amount (diary day,
        recipe, trend bucket) — see nutrient_gap_analysis.
        MINIMUM_COVERAGE_FOR_STATUS. Below that bar, percent_drv is
        withheld (set None) and insufficient_data_reason explains why,
        rather than showing e.g. "0% of target" for a nutrient no
        contributing food actually reported.

        `amount_is_per_100g=False` (diary/recipe/trend callers — an
        aggregated day/serving/bucket total, not a per-100g source
        figure) skips the implausibility check entirely: data_quality's
        thresholds are calibrated against a per-100g amount, and a
        multi-hundred-gram serving or multi-item day total of a
        perfectly plausible per-100g value can itself exceed that
        multiple (a real gap: liver's ~65x-DRV-per-100g B12 becomes
        ~130x in a 200g serving, which the tightened prompt-3 default
        would otherwise flag as a false source-error). Any actually
        implausible SOURCE row was already excluded before this
        aggregate amount was ever summed — see aggregation.
        aggregate_nutrients, which checks is_implausible per FoodNutrient
        row, in per-100g terms, before adding its contribution."""
        insufficient = drv is not None and coverage < MINIMUM_COVERAGE_FOR_STATUS
        return cls(
            key=key,
            name=nutrient_def.name,
            unit=nutrient_def.unit,
            amount=amount,
            adult_drv=drv,
            percent_drv=(amount / drv * 100) if drv and not insufficient else None,
            drv_source=drv_source if drv_source is not None else (nutrient_def.drv_source or None),
            drv_confidence=(
                drv_confidence
                if drv_confidence is not None
                else (nutrient_def.drv_confidence if nutrient_def.drv_source else None)
            ),
            drv_methodology_version=DRV_METHODOLOGY_VERSION,
            implausible_reason=implausibility_reason(key, amount) if amount_is_per_100g else None,
            goal_adjusted=goal_adjusted,
            coverage=coverage,
            insufficient_data_reason=(
                f"only {coverage:.0%} of the contributing amount has known {nutrient_def.name} data — "
                "too little to compare reliably against a target"
                if insufficient
                else None
            ),
        )


class RecipeNutrientGapOut(BaseModel):
    """Prompt 5.1 — one of a recipe's most significant nutrient shortfalls,
    one serving compared against a typical daily target. Built from
    nutrient_gap_analysis.NutrientGapResult (the canonical gap-analysis
    service also behind /api/recommendations/*'s "Improve this recipe"),
    not a second gap-finding implementation."""

    key: str
    name: str
    unit: str
    # "below_target" | "near_target" — the only two statuses this endpoint
    # ever returns (see routers/recipes.py's filtering)
    status: str
    consumed_amount: float | None
    percent_shortfall: float | None
    absolute_shortfall: float | None


class UserCreate(BaseModel):
    email: str
    password: str = Field(min_length=8)

    @field_validator("email")
    @classmethod
    def email_must_look_like_email(cls, v: str) -> str:
        # Deliberately not pulling in the `email-validator` package for full
        # RFC validation — registration still has no verification link or
        # password reset (the one place this app now sends real email,
        # app/email_sender.py, is clinician-invite-by-email, which targets
        # someone else's address the clinician typed, not this field), so
        # deep validation still isn't worth the dependency; this just
        # blocks the obviously-not-an-email inputs (empty string, no "@")
        # that register() would otherwise cheerfully hash a password for
        # and store.
        if "@" not in v or v.startswith("@") or v.endswith("@"):
            raise ValueError("must be a valid email address")
        return v


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    """Account-level fields only — sex/birth_year/weight/dietary_pattern/
    goal etc. moved to ProfileOut with the household-profiles feature (an
    account can have more than one Profile, so they no longer belong here).
    See routers/profiles.py."""

    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    # ISO 4217 code, or null to use the browser locale's implied currency
    currency: str | None = None
    # entitlement primitive (Phase 3) — see entitlements.py. Not editable
    # via AccountUpdate: plan changes go through a future billing/admin
    # flow, never self-service.
    plan: str = "free"


class AccountUpdate(BaseModel):
    currency: str | None = None


class PasswordChangeRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8)


class AccountDeleteRequest(BaseModel):
    """The account's current password, asked for again before deletion."""

    password: str


class ProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    is_account_owner: bool
    sex: Sex | None = None
    birth_year: int | None = None
    activity_level: ActivityLevel | None = None
    is_pregnant: bool = False
    is_lactating: bool = False
    weight_kg: float | None = None
    height_cm: float | None = None
    dietary_pattern: str | None = None
    # onboarding's step-1 pick — null if never set (skipped onboarding, or a
    # pre-this-feature account). Kept as a read-only mirror of `goals[0]`
    # (prompt 2.1) for any caller still reading the single-value field.
    goal: str | None = None
    # prompt 2.1: a profile's full active goal set, highest priority
    # (most important) first. `goal` above always equals `goals[0]` (or
    # null if empty) — never a separate, driftable value.
    goals: list[str] = []


class ProfileCreate(BaseModel):
    name: str = Field(min_length=1)
    sex: Sex | None = None
    birth_year: int | None = None
    activity_level: ActivityLevel | None = None
    is_pregnant: bool = False
    is_lactating: bool = False
    weight_kg: float | None = None
    height_cm: float | None = None
    dietary_pattern: str | None = None
    # legacy single-goal field — still honored (treated as goals=[goal])
    # when `goals` isn't given, so an old client keeps working unchanged.
    goal: str | None = None
    # prompt 2.1: preferred field going forward — an ordered list, highest
    # priority first. Wins over `goal` if both are given.
    goals: list[str] | None = None


class EntitlementsOut(BaseModel):
    plan: str
    effective_plan: str
    plan_expires_at: datetime | None = None


class ProfileUpdate(BaseModel):
    name: str = Field(min_length=1)
    sex: Sex | None = None
    birth_year: int | None = None
    activity_level: ActivityLevel | None = None
    is_pregnant: bool = False
    is_lactating: bool = False
    weight_kg: float | None = None
    height_cm: float | None = None
    dietary_pattern: str | None = None
    goal: str | None = None
    goals: list[str] | None = None


class DietaryConstraintCreate(BaseModel):
    # "allergy" | "intolerance" | "religious" | "medical" | "preference"
    category: str
    # a dietary_tags.TAGS/RELIGIOUS_REQUIREMENTS key; null for medical rows
    # and free-text preferences, which are informational-only (see
    # models.DietaryConstraint's docstring for why those aren't enforced)
    tag: str | None = None
    # "hard_exclude" | "avoid"; null for medical/free-text rows
    severity: str | None = None
    note: str | None = None


class DietaryConstraintOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    category: str
    tag: str | None
    severity: str | None
    note: str | None


class MedicalAcknowledgementOut(BaseModel):
    """A `models.MedicalRecommendationAcknowledgement` row — hardening
    prompt 5. `revoked_at` is null while active. See `recommendation_
    safety.py`'s module docstring for the full policy this backs."""

    model_config = ConfigDict(from_attributes=True)
    id: int
    profile_id: int
    policy_version: int
    acknowledged_at: datetime
    revoked_at: datetime | None


class DietaryTagOut(BaseModel):
    key: str
    label: str


class DietaryPatternOut(BaseModel):
    key: str
    label: str
    excludes: list[str]


class ConditionOut(BaseModel):
    key: str
    label: str
    # a dietary_tags.TAGS key this condition should exclude/downweight the
    # same way an allergy tag does, or null for an informational-only
    # condition with no defensible food-exclusion list (see
    # dietary_tags.CONDITIONS' docstring)
    maps_to_tag: str | None
    # "hard_exclude" | "avoid" | null (null only when maps_to_tag is null)
    default_severity: str | None


class DietaryVocabularyOut(BaseModel):
    """The full controlled vocabulary (dietary_tags.py), so the frontend
    never hardcodes tag keys/labels — a new tag added there shows up here
    automatically."""

    allergen_tags: list[DietaryTagOut]
    religious_requirements: list[DietaryPatternOut]
    dietary_patterns: list[DietaryPatternOut]
    # prompt 3.1
    conditions: list[ConditionOut]


class RecipeIngredientCreate(BaseModel):
    food_id: int
    quantity_g: float


class RecipeCreate(BaseModel):
    name: str
    servings: float
    ingredients: list[RecipeIngredientCreate]
    source_url: str | None = None
    method: str | None = None


class RecipeUpdate(BaseModel):
    name: str | None = None
    servings: float | None = None
    source_url: str | None = None
    method: str | None = None


class RecipeIngredientAdd(BaseModel):
    food_id: int
    quantity_g: float


class RecipeIngredientUpdate(BaseModel):
    quantity_g: float


class RecipeIngredientProvenanceOut(BaseModel):
    """Only present for a stock-recipe ingredient imported via
    stock_recipes/ — null on RecipeIngredientOut for an ordinary
    user-added ingredient, which has no underlying
    models.RecipeIngredientProvenance row at all.

    Exposes the alias/proxy confidence distinction prompt sections 6/8 ask
    for — which relationship food_matching.py's match was
    ("exact"/"regional_equivalent"/"close_analogue"/"category_proxy"/
    "reviewed_substitution" — see ingredient_aliases.AliasRelationship),
    how confident that tier is, the human-readable rationale behind it,
    and (for a reviewed/preferred-id match) whether resolution actually
    had to fall back to a description search — so a user or developer can
    tell an exact match apart from a reviewed approximation, and know when
    a substitution's target validation is worth a second look. Purely
    informational: nothing here is read by aggregation.py, so it can never
    affect a nutrition calculation."""

    model_config = ConfigDict(from_attributes=True)
    match_method: str | None
    match_confidence: float | None
    match_relationship: str | None
    match_rationale: str | None = None
    match_preferred_fdc_id: int | None = None
    match_preferred_food_id: int | None = None
    match_used_fallback: bool | None = None
    match_validation_warning: str | None = None


class RecipeIngredientOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    food_id: int
    food_name: str
    quantity_g: float
    provenance: RecipeIngredientProvenanceOut | None = None


class RecipeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    servings: float
    ingredients: list[RecipeIngredientOut]
    # No owner identity: another user's email address must never appear in a
    # recipe, collection or comment response (security fix, Dec 2026). The
    # app has no public display names, so is_owner / is_stock / shared-with-me
    # are the only authorship signals clients get.
    is_owner: bool
    is_public: bool
    average_rating: float | None
    rating_count: int
    tags: list[str]
    # only set on recipe search/discovery results for a signed-in user with
    # dietary constraints — see dietary_filter.py. Worst status across the
    # recipe's ingredients; absent (null) elsewhere.
    dietary_status: DietaryStatusOut | None = None
    # both optional — see models.Recipe
    source_url: str | None = None
    method: str | None = None
    # curated-stock-library fields (stock_recipes/) — all null/false for an
    # ordinary user-created recipe, which never touches these.
    # True only for a recipe owned by the is_system account — distinct from
    # is_public, which a community "share" feature could someday also set.
    is_stock: bool = False
    source_name: str | None = None
    match_coverage_lines: float | None = None
    match_coverage_mass: float | None = None
    # raw ingredient lines the importer couldn't match to a food — shown as
    # a data-quality warning; empty for a non-stock recipe.
    unresolved_ingredients: list[str] = []
    # set only for a stock recipe whose ingredient list was deliberately
    # adapted/composited for nutritional-analysis purposes rather than
    # transcribed as a specific real-world dish (e.g. a generic "muesli"
    # stand-in built from rolled oats/dried fruit/nuts/seeds) — see prompt
    # section 6/7. The frontend surfaces this as its own provenance
    # category, distinct from both a structured-data import and an
    # ordinary manually-curated recipe, so it's never presented as if
    # scraped or transcribed verbatim from source_url.
    educational_note: str | None = None


class RecipeSummaryOut(BaseModel):
    """Public-launch hardening prompt 7: the stock-recipe catalogue listing
    doesn't render ingredients, tags, or owner details (see
    `frontend/src/routes/recipes/+page.svelte`'s stock section) — only
    what's actually shown per row. Deliberately a separate, narrower model
    from `RecipeOut` rather than reusing it with fields omitted at the call
    site: this is what keeps `list_public_recipes` from ever needing the
    per-recipe ingredient/tag/provenance queries `_recipe_out` does, which
    is what made the unpaginated version of this endpoint cost ~6 SQL
    queries per recipe regardless of whether the page displays any of that
    data."""

    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    servings: float
    average_rating: float | None
    rating_count: int
    is_stock: bool = False


class RecipeSearchResultOut(BaseModel):
    """Result row for GET /api/recipes/search-by-name — same lightweight
    shape as RecipeSummaryOut (the picker doesn't render ingredients/tags),
    plus is_owner/is_shared so the frontend can label where a match came
    from (own catalogue, shared with you, or the public/stock catalogue)."""

    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    servings: float
    average_rating: float | None
    rating_count: int
    is_stock: bool = False
    is_owner: bool
    is_shared: bool


class PaginatedRecipesOut(BaseModel):
    items: list[RecipeSummaryOut]
    total: int
    limit: int
    offset: int


class RecipeShareCreate(BaseModel):
    email: str


class RecipeShareOut(BaseModel):
    id: int
    email: str
    created_at: datetime


class RecipeRatingCreate(BaseModel):
    rating: int = Field(ge=1, le=5)


class RecipeRatingSummary(BaseModel):
    average: float | None
    count: int
    my_rating: int | None


class RecipeCommentCreate(BaseModel):
    body: str


class RecipeCommentOut(BaseModel):
    # No author identity (see RecipeOut): is_own tells the caller which
    # comments are theirs; everyone else's are anonymous.
    id: int
    body: str
    created_at: datetime
    is_own: bool


class TagAdd(BaseModel):
    tag: str


class CollectionCreate(BaseModel):
    name: str


class CollectionOut(BaseModel):
    id: int
    name: str
    recipe_count: int
    is_owner: bool
    is_public: bool
    is_stock: bool = False


class CollectionDetailOut(BaseModel):
    id: int
    name: str
    is_owner: bool
    is_public: bool
    is_stock: bool = False
    recipes: list[RecipeOut]


class CollectionRecipeAdd(BaseModel):
    recipe_id: int


class DiaryEntryCreate(BaseModel):
    entry_date: date
    meal: Meal
    food_id: int | None = None
    quantity_g: float | None = None
    recipe_id: int | None = None
    quantity_servings: float | None = None

    @model_validator(mode="after")
    def _exactly_one_of_food_or_recipe(self):
        is_food = self.food_id is not None and self.quantity_g is not None
        is_recipe = self.recipe_id is not None and self.quantity_servings is not None
        if is_food == is_recipe:  # both or neither
            raise ValueError(
                "Provide exactly one of (food_id, quantity_g) or (recipe_id, quantity_servings)"
            )
        return self


class DiaryEntryUpdate(BaseModel):
    """Edits an entry in place: its amount and/or meal. The food or recipe
    itself isn't changed here; remove the entry and add another for that.
    `expected_version` is the entry's `version` as the caller last saw it;
    a mismatch (someone else edited it since) is a 409, as for
    SubstitutionApplyIn."""

    expected_version: int = Field(ge=1)
    meal: Meal | None = None
    quantity_g: float | None = Field(default=None, gt=0)
    quantity_servings: float | None = Field(default=None, gt=0)


class DiaryFindResult(BaseModel):
    """One food or recipe matching a "Find in diary" search, with when it
    was last logged so the page can jump to that day."""

    kind: Literal["food", "recipe"]
    food_id: int | None
    recipe_id: int | None
    name: str
    last_logged: date
    times_logged: int


class DiaryEntryOut(BaseModel):
    id: int
    entry_date: date
    meal: Meal
    food_id: int | None
    food_name: str | None
    quantity_g: float | None
    recipe_id: int | None
    recipe_name: str | None
    quantity_servings: float | None
    updated_at: datetime
    version: int


class MealIronBioavailabilityOut(BaseModel):
    meal: Meal
    heme_iron_mg: float
    non_heme_iron_mg: float
    vitamin_c_mg: float
    absorbed_heme_mg: float
    absorbed_non_heme_mg: float
    absorbed_total_mg: float
    non_heme_absorption_tier: Literal["baseline", "enhanced"]
    iron_split_source: Literal["measured", "estimated"]


class CalciumPhosphorusOut(BaseModel):
    calcium_mg: float
    phosphorus_mg: float
    ratio: float
    guidance: str


class SodiumPotassiumOut(BaseModel):
    sodium_mg: float
    potassium_mg: float
    ratio: float | None
    guidance: str


class MealProteinDistributionOut(BaseModel):
    meal: Meal
    protein_g: float
    leucine_g: float
    leucine_threshold_g: float
    meets_leucine_threshold: bool


class AbsorbedProteinOut(BaseModel):
    total_protein_g: float
    # null if that method's digestibility data is incomplete for the day's
    # ingredient mix — never a guessed/averaged fallback (see
    # protein_absorption.py)
    diaas_absorbed_g: float | None
    pdcaas_absorbed_g: float | None
    # null if the profile is incomplete (see protein_requirement.py) —
    # weight, birth year, and activity level are all required
    target_g: float | None
    diaas_percent_drv: float | None
    pdcaas_percent_drv: float | None
    # < 1.0 means the corresponding *_absorbed_g was computed from only the
    # ingredients with complete data for that method — null whenever the
    # corresponding *_absorbed_g is itself null (nothing to qualify)
    diaas_coverage_fraction: float | None = None
    pdcaas_coverage_fraction: float | None = None


class QuickAddItemOut(BaseModel):
    food_id: int | None
    food_name: str | None
    recipe_id: int | None
    recipe_name: str | None
    # the quantity used the most recent time this was logged — a reasonable
    # one-click default, not necessarily today's intended amount
    quantity_g: float | None
    quantity_servings: float | None
    last_logged: date
    log_count: int


class QuickAddOut(BaseModel):
    recent: list[QuickAddItemOut]
    frequent: list[QuickAddItemOut]


class DiarySummaryOut(BaseModel):
    entries: list[DiaryEntryOut]
    nutrients: list[NutrientAmountOut]
    iron_bioavailability: list[MealIronBioavailabilityOut]
    calcium_phosphorus: CalciumPhosphorusOut | None
    sodium_potassium: SodiumPotassiumOut | None
    protein_distribution: list[MealProteinDistributionOut]
    absorbed_protein: AbsorbedProteinOut | None


class DiarySnapshotOut(BaseModel):
    """Snapshot Mode's response shape — the frozen summary plus the
    methodology versions in effect when it was taken, so a caller can tell
    at a glance whether today's Live Mode would compute something
    different. See docs/live-vs-snapshot-mode.md."""

    entry_date: date
    drv_methodology_version: str
    scoring_methodology_version: str
    created_at: datetime
    summary: DiarySummaryOut


class FoodNutrientRankOut(BaseModel):
    food_id: int
    food_name: str
    amount_per_100g: float


class GapSuggestionOut(BaseModel):
    # all four are null together, only when disabled_reason is set (prompt
    # 3.2 — this profile has an unacknowledged medical dietary constraint,
    # the same guardrail routers/recommendations.py already enforces, see
    # recommendation_safety.assess_eligibility) — never a real answer
    # dressed up alongside a disabled response.
    nutrient_key: str | None = None
    nutrient_name: str | None = None
    unit: str | None = None
    percent_drv: float | None = None
    foods: list[FoodNutrientRankOut] = []
    disabled_reason: str | None = None
    disabled_reason_code: str | None = None


class OptimizationSuggestionOut(BaseModel):
    action: Literal["add", "swap", "add_recipe"]
    # food_id/quantity_g are null for "add_recipe" (recipe_id/quantity_servings
    # are set instead) — a recipe addition isn't a single food at a gram amount
    food_id: int | None
    food_name: str
    quantity_g: float | None
    replaces_food_id: int | None
    replaces_food_name: str | None
    before_percent_drv: float
    after_percent_drv: float
    improvement: float
    calories_added: float
    improvement_per_100kcal: float | None
    # None when no price is on file for this user for the food(s) involved
    # — never fabricated, never defaulted to 0
    estimated_cost: float | None
    rationale: str
    recipe_id: int | None = None
    quantity_servings: float | None = None


class MealOptimizationOut(BaseModel):
    meal: Meal
    # null together only when disabled_reason is set (prompt 3.2 — see
    # GapSuggestionOut's identical convention)
    target_nutrient_key: str | None = None
    target_nutrient_name: str | None = None
    suggestions: list[OptimizationSuggestionOut] = []
    disabled_reason: str | None = None
    disabled_reason_code: str | None = None


class PlanOptimizationOut(BaseModel):
    """Same idea as MealOptimizationOut but scoped to a whole meal-plan date
    range rather than one day's meal — there's no single `meal` to name, so
    this is a distinct (not reused) response shape."""

    start_date: date
    end_date: date
    # null together only when disabled_reason is set (prompt 3.2 — see
    # GapSuggestionOut's identical convention)
    target_nutrient_key: str | None = None
    target_nutrient_name: str | None = None
    suggestions: list[OptimizationSuggestionOut] = []
    disabled_reason: str | None = None
    disabled_reason_code: str | None = None


class MealPlanEntryCreate(BaseModel):
    plan_date: date
    meal: Meal
    food_id: int | None = None
    quantity_g: float | None = None
    recipe_id: int | None = None
    quantity_servings: float | None = None

    @model_validator(mode="after")
    def _exactly_one_of_food_or_recipe(self):
        is_food = self.food_id is not None and self.quantity_g is not None
        is_recipe = self.recipe_id is not None and self.quantity_servings is not None
        if is_food == is_recipe:  # both or neither
            raise ValueError(
                "Provide exactly one of (food_id, quantity_g) or (recipe_id, quantity_servings)"
            )
        return self


class MealPlanEntryOut(BaseModel):
    id: int
    plan_date: date
    meal: Meal
    food_id: int | None
    food_name: str | None
    quantity_g: float | None
    recipe_id: int | None
    recipe_name: str | None
    quantity_servings: float | None
    updated_at: datetime
    version: int


class FoodPriceCreate(BaseModel):
    package_price: float = Field(gt=0)
    package_quantity_g: float = Field(gt=0)


class FoodPriceOut(BaseModel):
    id: int
    food_id: int
    food_name: str
    package_price: float
    package_quantity_g: float
    price_per_100g: float


class DiaryMealTemplateItemOut(BaseModel):
    food_id: int | None
    food_name: str | None
    quantity_g: float | None
    recipe_id: int | None
    recipe_name: str | None
    quantity_servings: float | None


class DiaryMealTemplateCreate(BaseModel):
    name: str
    entry_date: date
    meal: Meal


class DiaryMealTemplateOut(BaseModel):
    id: int
    name: str
    item_count: int


class DiaryMealTemplateDetailOut(BaseModel):
    id: int
    name: str
    items: list[DiaryMealTemplateItemOut]


class MealPlanTemplateEntryOut(BaseModel):
    day_offset: int = Field(ge=0, le=6)
    meal: Meal
    food_id: int | None
    food_name: str | None
    quantity_g: float | None
    recipe_id: int | None
    recipe_name: str | None
    quantity_servings: float | None


class MealPlanTemplateCreate(BaseModel):
    name: str
    start_date: date
    end_date: date


class MealPlanTemplateOut(BaseModel):
    id: int
    name: str
    entry_count: int


class MealPlanTemplateDetailOut(BaseModel):
    id: int
    name: str
    entries: list[MealPlanTemplateEntryOut]


class ShoppingListItemOut(BaseModel):
    food_id: int
    food_name: str
    quantity_g: float
    price_per_100g: float | None
    estimated_cost: float | None


class ShoppingListOut(BaseModel):
    items: list[ShoppingListItemOut]
    total_cost: float
    items_missing_price: int


class TrendNutrientOut(BaseModel):
    key: str
    name: str
    unit: str
    avg_amount: float
    adult_drv: float | None
    avg_percent_drv: float | None
    drv_source: str | None
    drv_confidence: str | None
    drv_methodology_version: str
    goal_adjusted: bool = False
    coverage: float = 1.0
    insufficient_data_reason: str | None = None

    @classmethod
    def build(
        cls,
        key: str,
        nutrient_def: NutrientDef,
        avg_amount: float,
        drv: float | None,
        *,
        drv_source: str | None = None,
        drv_confidence: str | None = None,
        goal_adjusted: bool = False,
        coverage: float = 1.0,
    ) -> "TrendNutrientOut":
        """See NutrientAmountOut.build — same shaping logic (including the
        coverage-gated avg_percent_drv), different field names
        (avg_amount/avg_percent_drv) for the trends endpoint."""
        insufficient = drv is not None and coverage < MINIMUM_COVERAGE_FOR_STATUS
        return cls(
            key=key,
            name=nutrient_def.name,
            unit=nutrient_def.unit,
            avg_amount=avg_amount,
            adult_drv=drv,
            avg_percent_drv=(avg_amount / drv * 100) if drv and not insufficient else None,
            drv_source=drv_source if drv_source is not None else (nutrient_def.drv_source or None),
            drv_confidence=(
                drv_confidence
                if drv_confidence is not None
                else (nutrient_def.drv_confidence if nutrient_def.drv_source else None)
            ),
            drv_methodology_version=DRV_METHODOLOGY_VERSION,
            goal_adjusted=goal_adjusted,
            coverage=coverage,
            insufficient_data_reason=(
                f"only {coverage:.0%} of the contributing amount has known {nutrient_def.name} data — "
                "too little to compare reliably against a target"
                if insufficient
                else None
            ),
        )


class TrendBucketOut(BaseModel):
    bucket_start: date
    bucket_end: date
    logged_days: int
    nutrients: list[TrendNutrientOut]


class DiaryTrendsOut(BaseModel):
    group_by: Literal["week", "month"]
    buckets: list[TrendBucketOut]


class WeightLogCreate(BaseModel):
    log_date: date
    weight_kg: float = Field(gt=0)


class WeightLogOut(BaseModel):
    id: int
    log_date: date
    weight_kg: float


FilterOp = Literal["gte", "lte", "eq"]


class NutrientFilterIn(BaseModel):
    key: str
    op: FilterOp
    value: float


class SearchRequest(BaseModel):
    filters: list[NutrientFilterIn]
    limit: int = 100


class FilterKeyOut(BaseModel):
    key: str
    label: str
    unit: str | None


Scope = Literal["food", "recipe"]


class NutrientSourceOut(BaseModel):
    kind: Scope
    food_id: int | None
    recipe_id: int | None
    name: str
    amount: float
    unit: str
    # "100g" for a food (its raw per-100g content); "serving" for a
    # recipe (its real ingredient list simulated at 1 serving) — never
    # the same number, so foods and recipes are ranked in separate lists
    # (see NutrientSourcesOut), not merged into one sorted-by-amount list
    per: Literal["100g", "serving"]
    # same "avoid"/"unknown" display-only badge food/recipe search already
    # show (see dietary_filter.py) — an item retained past filter_excluded_
    # foods/recipes (a soft "avoid" constraint, not a hard exclusion) must
    # not render identically to a genuinely unconstrained result here either
    dietary_status: DietaryStatusOut | None = None


class NutrientSourcesOut(BaseModel):
    foods: list[NutrientSourceOut]
    recipes: list[NutrientSourceOut]


class SavedFilterPresetCreate(BaseModel):
    name: str
    scope: Scope
    filters: list[NutrientFilterIn]


class SavedFilterPresetOut(BaseModel):
    id: int
    name: str
    scope: Scope
    filters: list[NutrientFilterIn]


class ApiKeyCreate(BaseModel):
    name: str


class ApiKeyOut(BaseModel):
    id: int
    name: str
    key_prefix: str
    created_at: datetime
    revoked_at: datetime | None
    quota_limit: int
    requests_this_period: int
    period_started_at: date


class ApiKeyCreatedOut(ApiKeyOut):
    # only present on the create response — the one and only time the raw
    # key is ever visible; not retrievable again afterward
    key: str


class IronBioavailabilityRequestItem(BaseModel):
    food_id: int
    quantity_g: float


class IronBioavailabilityRequest(BaseModel):
    items: list[IronBioavailabilityRequestItem]


class IronBioavailabilityResultOut(BaseModel):
    heme_iron_mg: float
    non_heme_iron_mg: float
    vitamin_c_mg: float
    absorbed_heme_mg: float
    absorbed_non_heme_mg: float
    absorbed_total_mg: float
    non_heme_absorption_tier: str
    iron_split_source: str


class ClinicianInviteCreate(BaseModel):
    client_email: str
    # only used when client_email isn't yet a registered account — sent
    # verbatim in the invite email body. Ignored (no email is sent) when
    # client_email already belongs to a real user, same as today.
    message: str | None = None


ClinicianLinkStatus = Literal["pending", "active", "revoked"]


class ClinicianLinkOut(BaseModel):
    id: int
    clinician_email: str
    client_email: str
    # Never null for "active" (accepting requires being a real logged-in
    # user). The clinician sees it only once the link is active: before the
    # client accepts, it would reveal whether the invited address has an
    # account (see routers/clinician.py's _clinician_link_out).
    client_user_id: int | None
    status: ClinicianLinkStatus
    created_at: datetime
    responded_at: datetime | None


class ClinicianInvitePreviewOut(BaseModel):
    """Public (no auth) — what the /invite/{token} landing page shows
    before the recipient has an account. Never includes anything besides
    what the clinician themselves wrote/the invite address, which the
    recipient's own inbox already told them."""

    clinician_email: str
    invite_email: str
    message: str


class ClinicianNoteCreate(BaseModel):
    note_text: str


class ClinicianNoteOut(BaseModel):
    id: int
    note_text: str
    created_at: datetime


class ClinicianClientSummaryOut(BaseModel):
    client_email: str
    day: DiarySummaryOut


class ScoreBreakdownOut(BaseModel):
    """Every term `recommendation_scoring.score_candidate` actually
    calculated — hardening prompt 3. `total` matches the suggestion's own
    top-level `score` field (kept for backwards compatibility — existing
    clients reading `score` alone are unaffected). Benefits are positive
    (added to `total`); penalties are also positive magnitudes (named
    `..._penalty`, subtracted from `total`) — never a sign a reader has
    to interpret. Not rounded here — round only for display, per the
    hardening prompt's own instruction.

    `model_version` is `recommendation_scoring.RECOMMENDATION_MODEL_
    VERSION` at the time this suggestion was scored — bump that constant
    (see its docstring) whenever the formula/weights change materially;
    this field lets a client detect when a previously-seen suggestion was
    scored under a different model.

    Operational-hardening prompt 3: `carbon_footprint_adjustment`/
    `glycaemic_load_adjustment` are approximate, opt-in ranking nudges,
    never a measured emissions figure or an individual's predicted
    glucose response — the accompanying `carbon_tier`/`carbon_
    confidence`/`carbon_provenance` (and the glycaemic equivalents,
    `glycaemic_basis` besides) exist so a client can say *why*, not just
    *how much*, whenever the adjustment is non-zero. All six are `None`
    together whenever the corresponding adjustment is exactly `0.0` for
    lack of any signal (goal inactive, or the food's name matched no
    keyword) — never a guessed classification standing in for "no
    data"."""

    weighted_gap_reduction: float
    multi_nutrient_bonus: float
    protein_quality_benefit: float
    dietary_fit: float
    practicality: float
    upper_limit_penalty: float
    above_preferred_penalty: float
    energy_overshoot_penalty: float
    uncertainty_penalty: float
    implausible_serving_penalty: float
    carbon_footprint_adjustment: float
    # "very_high" | "high" | "medium" | "low", or None (no signal)
    carbon_tier: str | None = None
    # always "low" for a real classification, or None — see
    # carbon_footprint.py's own docstring for why a name-keyword tier can
    # never be reported as higher confidence than that
    carbon_confidence: str | None = None
    # "name_match" (the candidate's own name) or "dominant_ingredient_
    # proxy" (a recipe/pair/substitution's by-mass-dominant ingredient
    # standing in for the whole candidate) — or None
    carbon_provenance: str | None = None
    # PR review: recommendation_scoring.CARBON_CLASSIFICATION_VERSION
    # threaded all the way through — a keyword-ruleset edit (unlike a
    # scoring-formula edit) doesn't bump model_version, so this is the
    # only way a client can tell a previously-seen classification apart
    # from one produced under a different ruleset. None whenever
    # carbon_tier is None.
    carbon_classification_version: int | None = None
    glycaemic_load_adjustment: float
    # "high" | "medium" | "low", or None
    glycaemic_tier: str | None = None
    glycaemic_confidence: str | None = None
    glycaemic_provenance: str | None = None
    # "category_match" (a real, researched whole-food GI category) or
    # "negligible_carbohydrate" (GI doesn't meaningfully apply — meat,
    # fish, eggs, cheese, nuts) — never conflated. See glycaemic_load.py.
    glycaemic_basis: str | None = None
    glycaemic_classification_version: int | None = None
    total: float
    model_version: int


class IngredientSuggestionOut(BaseModel):
    """One `recommend_ingredients.IngredientSuggestion` — prompt 6.
    `score` is the total from `recommendation_scoring.ScoreBreakdown`,
    kept for backwards compatibility; `score_breakdown` (hardening
    prompt 3) exposes every term behind it, for an expandable "why this
    ranked here" view — the compact default response (prompt 10's "do
    not overwhelm users by default") is unaffected, since a client that
    only reads `score` sees no difference."""

    food_id: int
    food_name: str
    quantity_g: float
    candidate_kind: str
    score: float
    score_breakdown: ScoreBreakdownOut
    nutrients_improved: list[str]
    remaining_shortfalls: list[str]
    new_warnings: list[str]
    extra_energy_kcal: float
    data_coverage: float
    # hardening prompt 4 — food-data provenance. fdc_id is a stable
    # cross-reference id (None for a manually-entered food), never this
    # app's own nutritional truth. candidate_source is candidate_
    # metadata.py's curation tier ("curated" | "category_default") — this
    # mode's own analogue of a mapping-relationship confidence signal,
    # since a direct food suggestion involves no ingredient-alias
    # matching at all (see recommend_ingredients.IngredientSuggestion).
    fdc_id: int | None
    data_type: str | None
    candidate_source: str
    explanation: str


class IngredientSuggestionsOut(BaseModel):
    suggestions: list[IngredientSuggestionOut]
    # SafetyWarningCode values (recommendation_safety.py) — standing
    # caveats (data is an estimate, absorption varies, pregnancy/lactation
    # conservatism, a stored medical constraint this feature can't read)
    # that apply regardless of what suggestions came back, prompt 11.
    warnings: list[str] = []
    # set (with suggestions always empty) when recommendation_safety.
    # assess_eligibility disables the engine outright for this profile —
    # e.g. a child profile, where the underlying target formulas aren't
    # valid — rather than guessing at a number that doesn't apply.
    disabled_reason: str | None = None
    disabled_reason_code: str | None = None
    # Public-launch hardening prompt 4 item 6. Set only when suggestions
    # is empty AND the engine wasn't disabled outright (disabled_reason_
    # code covers that separate case) — recommend_ingredients.
    # NoSuggestionReason's value: "no_shortfall" | "no_eligible_candidates"
    # | "energy_limit" | "no_meaningful_improvement". "No safe or useful
    # addition found" is a real, valid result; this is why, not a guess.
    no_suggestion_reason_code: str | None = None


class RecipeQualitySummaryOut(BaseModel):
    """One `recommendation_provenance.RecipeQualitySummary` — hardening
    prompt 4. Aggregated from persisted `RecipeIngredientProvenance` rows
    only (matching is never re-run). Every `None` field means "not
    applicable" — a plain user-built recipe has no ingredient-mapping
    system involved at all, which is a different claim from "0%"."""

    ingredient_count: int
    unmapped_count: int
    exact_or_regional_count: int
    analogue_count: int
    proxy_or_reviewed_count: int
    fuzzy_unclassified_count: int
    proportion_exact_or_regional: float | None
    proportion_analogue: float | None
    proportion_proxy_or_reviewed: float | None
    min_mapping_confidence: float | None
    weighted_mapping_confidence: float | None
    fallback_resolution_count: int
    unresolved_or_low_confidence_count: int
    nutrient_coverage: float | None


class RecipeSuggestionOut(BaseModel):
    """One `recommend_recipes.RecipeSuggestion` — prompt 7. `score_
    breakdown` (hardening prompt 3) — see IngredientSuggestionOut.
    `quality_summary` (hardening prompt 4) is the recipe's aggregate
    ingredient-mapping quality — expand for detail, the compact default
    view is just `robustness_rating`/`robustness_note` as before."""

    recipe_id: int
    recipe_name: str
    suggested_servings: float
    energy_added_kcal: float
    protein_added_g: float
    score: float
    score_breakdown: ScoreBreakdownOut
    nutrients_improved: list[str]
    remaining_shortfalls: list[str]
    new_warnings: list[str]
    is_stock: bool
    source_name: str | None
    match_coverage_lines: float | None
    robustness_rating: int | None
    robustness_model_version: str | None
    quality_summary: RecipeQualitySummaryOut
    robustness_note: str | None
    explanation: str


class RecipeSuggestionsOut(BaseModel):
    suggestions: list[RecipeSuggestionOut]
    warnings: list[str] = []
    disabled_reason: str | None = None
    disabled_reason_code: str | None = None


class SubstitutionSuggestionOut(BaseModel):
    """One `recommend_substitutions.SubstitutionSuggestion` — prompt 8.
    Proposal only. Applying it is a separate call to
    `POST /api/recommendations/substitutions/apply` (hardening prompt 6),
    which mutates the target entry in place in a single transaction —
    see that endpoint's docstring, and `SubstitutionApplyIn`/
    `SubstitutionApplyOut` below, for why the original delete-then-
    recreate two-call plan was replaced."""

    current_recipe_id: int
    current_recipe_name: str
    current_servings: float
    # the target entry's optimistic-concurrency version at the moment
    # this suggestion was generated — round-trip this back unmodified as
    # `SubstitutionApplyIn.expected_version` (production-hardening
    # prompt 3, replacing the timestamp-based check hardening prompt
    # 6/8 used — see `models.DiaryEntry.version`'s own docstring).
    current_entry_version: int
    replacement_recipe_id: int
    replacement_recipe_name: str
    replacement_servings: float
    energy_difference_kcal: float
    protein_difference_g: float
    fiber_difference_g: float
    saturated_fat_difference_g: float
    sodium_difference_mg: float
    key_nutrient_differences: dict[str, float]
    protein_quality_before: float | None
    protein_quality_after: float | None
    score: float
    score_breakdown: ScoreBreakdownOut
    remaining_shortfalls: list[str]
    new_warnings: list[str]
    is_stock: bool
    match_coverage_lines: float | None
    robustness_rating: int | None
    robustness_model_version: str | None
    quality_summary: RecipeQualitySummaryOut
    provenance_note: str | None
    explanation: str


class SubstitutionSuggestionsOut(BaseModel):
    current_recipe_id: int
    current_recipe_name: str
    current_entry_version: int | None = None
    suggestions: list[SubstitutionSuggestionOut]
    warnings: list[str] = []
    disabled_reason: str | None = None
    disabled_reason_code: str | None = None


class SubstitutionApplyIn(BaseModel):
    """Hardening prompt 6, extended by prompt 8's follow-up review, then
    production-hardening prompt 3. `expected_current_recipe_id` must
    match the entry's *current* `recipe_id` at apply time — it's the
    value the suggestion was generated against
    (`SubstitutionSuggestionOut.current_recipe_id`). A mismatch means the
    entry moved on since the suggestion was shown (edited, already
    substituted, or replayed) and the apply is rejected with 409 rather
    than silently overwriting whatever is there now — this doubles as
    duplicate-apply protection, since a second identical request no
    longer matches after the first one succeeds.

    `expected_version` is the broader, "full entry-version" companion
    check (`SubstitutionSuggestionOut.current_entry_version`,
    round-tripped unmodified): `recipe_id` alone only catches the recipe
    itself changing, not some other field on the entry changing in
    between (e.g. `quantity_servings` edited by a future update
    endpoint) — comparing the entry's whole version catches any such
    drift, not just a recipe swap specifically. This used to compare
    `updated_at` timestamps; a plain integer is simpler and has none of
    a timestamp's precision/timezone-normalisation edge cases, so
    production-hardening prompt 3 replaced it — `updated_at` itself
    remains on the entry as an audit timestamp, just no longer the
    concurrency check."""

    entry_id: int = Field(gt=0)
    source: Literal["diary", "meal_plan"] = "diary"
    expected_current_recipe_id: int = Field(gt=0)
    expected_version: int = Field(gt=0)
    replacement_recipe_id: int = Field(gt=0)
    replacement_servings: float = Field(gt=0, le=20.0)


class SubstitutionApplyOut(BaseModel):
    entry_id: int
    source: Literal["diary", "meal_plan"]
    recipe_id: int
    recipe_name: str
    quantity_servings: float


class PairContributionOut(BaseModel):
    food_id: int
    food_name: str
    quantity_g: float
    solo_score: float


class PairSuggestionOut(BaseModel):
    """One `recommend_pairs.PairSuggestion` — prompt 9. `score` is the
    *combined* pair's score, not the sum of `first.solo_score` +
    `second.solo_score` — see recommend_pairs.py's module docstring for
    why those can differ. `score_breakdown` (hardening prompt 3) is the
    breakdown behind that same combined score — `first`/`second`'s own
    `solo_score` stay bare floats (never the ranking metric, see
    recommend_pairs.py) rather than gaining their own full breakdown."""

    first: PairContributionOut
    second: PairContributionOut
    combined_energy_kcal: float
    score: float
    score_breakdown: ScoreBreakdownOut
    nutrients_improved: list[str]
    remaining_shortfalls: list[str]
    new_warnings: list[str]
    explanation: str


class PairSuggestionsOut(BaseModel):
    suggestions: list[PairSuggestionOut]
    warnings: list[str] = []
    disabled_reason: str | None = None
    disabled_reason_code: str | None = None
