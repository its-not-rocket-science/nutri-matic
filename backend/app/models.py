from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String, unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    # profile fields (Phase 3) — always 1:1 with the user, no reason for a
    # separate table. Nullable because a fresh registration has none of
    # these set yet.
    sex: Mapped[str | None] = mapped_column(String, nullable=True)  # "male" | "female"
    birth_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    activity_level: Mapped[str | None] = mapped_column(String, nullable=True)
    is_pregnant: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_lactating: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # needed for energy.py's BMR calculation — nullable since not required
    # to use the rest of the app, only for a personalized calorie target
    weight_kg: Mapped[float | None] = mapped_column(Float, nullable=True)
    height_cm: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Phase 3 — dietary pattern is a single overriding choice (you are
    # either vegan or you aren't), unlike allergies/religious requirements/
    # preferences below, which are inherently multiple and live in
    # DietaryConstraint. Nullable: not set means "no pattern declared",
    # not "omnivore" — the two are different (a fresh signup has never
    # said either way). See dietary_tags.py for what each pattern implies.
    dietary_pattern: Mapped[str | None] = mapped_column(String, nullable=True)

    # ISO 4217 code (e.g. "USD", "GBP"). Null means "not set" — the
    # frontend defaults to whatever the user's browser locale implies in
    # that case, only falling back to this column when they've explicitly
    # overridden it in their profile. Never guessed/defaulted server-side:
    # the browser is the only thing that actually knows the user's locale.
    currency: Mapped[str | None] = mapped_column(String, nullable=True)

    # onboarding's step-1 pick ("protein_quality" | "nutrient_gaps" | "budget"
    # | "exploring") — persisted so it can personalize the dashboard/
    # recommendations beyond onboarding's own closing message, and so it's
    # editable later rather than a one-time-only signal. Null means never
    # set (skipped onboarding, or a pre-this-feature account), not any
    # specific goal.
    goal: Mapped[str | None] = mapped_column(String, nullable=True)

    # entitlement primitive (Phase 3) — see entitlements.py. A plain string,
    # not a DB enum: adding "educational"/"enterprise" later is just a new
    # string value used in entitlements.py's tables, no migration needed.
    plan: Mapped[str] = mapped_column(String, nullable=False, default="free", server_default="free")
    # only meaningful when plan == "trial" — null for free/paid. A trial
    # whose expiry has passed is treated as "free" by entitlements.py
    # (see user_has_feature), not auto-downgraded in the database itself.
    plan_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # the stock-recipe library's system account (see stock_recipes/pipeline.py)
    # is a real User row with this flag set, so ownership of a curated recipe
    # goes through the same user_id FK / owner-only-mutation checks every
    # other recipe uses — no hard-coded user id special case anywhere. Nobody
    # can authenticate as this account: it's created with an unknown random
    # password (same pattern as demo_data.py) AND routers/auth.py::login
    # refuses is_system users outright as a second, explicit layer. Not
    # settable via the API, only ever set directly in the db — same
    # convention as Recipe.is_public/Collection.is_public below.
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")

    # Public-launch hardening prompt 2 — demo-account lifecycle (see
    # app/demo_lifecycle.py). is_demo is the unambiguous marker (never
    # inferred from email domain at runtime, only at migration-backfill
    # time — see that migration's docstring for why relying on the email
    # pattern alone forever would be wrong: nothing stops a real
    # registration from choosing an email under the same reserved
    # domain). expires_at is set once, at creation, by
    # demo_data.create_demo_account; null for every non-demo account and
    # never recomputed afterward.
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Carried in every access token as `sv` (see auth.create_access_token).
    # Changing the password or "sign out other devices" increments it,
    # which ends every session holding an older token.
    session_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")

    # The account's custom meal categories and the order every meal is
    # shown in, shared by all its profiles. Null means the four built-in
    # meals in their usual order. Shape and rules: meal_categories.py.
    meal_settings: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class Profile(Base):
    """One individual under an account — see routers/profiles.py. The
    account owner gets one auto-created at registration/migration
    (is_account_owner=True, the only profile that can't be deleted and the
    default when no explicit profile_id is given, see
    auth.get_owned_profile); additional household members (partner, kids)
    can be added with no login of their own. The personal/biometric fields
    below used to live directly on User (Phase 3) — moved here so a
    household can track more than one person's diet/diary/weight/meal-plan
    under one login. User keeps its Phase-3 columns for now (unused by
    application code once every account has a Profile, but left in place —
    no destructive migration); Recipe/Collection/FoodPrice/ApiKey and the
    clinician-link tables stay account-level (shared content, billing, and
    clinician relationships aren't per-individual)."""

    __tablename__ = "profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    is_account_owner: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")

    # same fields/meaning/nullability as User's Phase-3 profile fields above
    sex: Mapped[str | None] = mapped_column(String, nullable=True)
    birth_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    activity_level: Mapped[str | None] = mapped_column(String, nullable=True)
    is_pregnant: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_lactating: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    weight_kg: Mapped[float | None] = mapped_column(Float, nullable=True)
    height_cm: Mapped[float | None] = mapped_column(Float, nullable=True)
    dietary_pattern: Mapped[str | None] = mapped_column(String, nullable=True)
    goal: Mapped[str | None] = mapped_column(String, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class DietaryConstraint(Base):
    """A profile's allergy, intolerance, religious requirement, or
    preference — see dietary_tags.py for the controlled vocabulary and how
    each tag maps to a keyword-based food match. Medical considerations and
    free-text preferences are NOT enforced as filters (see dietary_tags.py's
    module docstring for why) and are stored with tag=None, note=<free
    text> instead — informational only, shown on the profile but never used
    to exclude a food/recipe from search or the optimizer."""

    __tablename__ = "dietary_constraints"
    __table_args__ = (
        UniqueConstraint("profile_id", "category", "tag", name="uq_dietary_constraint"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    # nullable only during the profiles migration — every row is backfilled
    # by migrate_profiles.py and every new row sets this going forward; see
    # Profile's docstring for why user_id is kept alongside it regardless.
    profile_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("profiles.id"), nullable=True, index=True)
    # "allergy" | "intolerance" | "religious" | "medical" | "preference"
    category: Mapped[str] = mapped_column(String, nullable=False)
    # a dietary_tags.py vocabulary key (e.g. "peanut", "halal") for
    # allergy/intolerance/religious/preference rows; null for medical rows
    # and any free-text preference not in the controlled vocabulary
    tag: Mapped[str | None] = mapped_column(String, nullable=True)
    # "hard_exclude" (never show/suggest) | "avoid" (soft — flagged, not
    # hidden); null for medical/informational rows, which aren't enforced
    severity: Mapped[str | None] = mapped_column(String, nullable=True)
    note: Mapped[str | None] = mapped_column(String, nullable=True)


class ProfileGoal(Base):
    """One of a profile's active goals (prompt 2.1) — additive multi-goal
    support. `Profile.goal` (the single-value column) is kept, unmigrated,
    as a mirror of whichever goal is priority 1, so nothing that only ever
    read the old column breaks; this table is the actual source of truth
    for the full set going forward (see app/goals.py).

    `priority` is a 1-indexed rank, unique per profile — 1 is a profile's
    most important goal. app/goals.py's `goal_weight()` turns a rank into
    a relative scoring weight for prompt 2.2's goal-aware recommendation
    work, rather than leaving "what happens when goals disagree" (e.g.
    "bulk" vs. "reduce carbon footprint") undefined."""

    __tablename__ = "profile_goals"
    __table_args__ = (
        UniqueConstraint("profile_id", "goal", name="uq_profile_goal"),
        UniqueConstraint("profile_id", "priority", name="uq_profile_goal_priority"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int] = mapped_column(Integer, ForeignKey("profiles.id"), nullable=False, index=True)
    goal: Mapped[str] = mapped_column(String, nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False)


class MedicalRecommendationAcknowledgement(Base):
    """An explicit, stored, revocable opt-in allowing the nutrient-gap
    recommendation engine to run for a profile that has a
    `DietaryConstraint(category="medical")` row — hardening prompt 5. By
    default such a profile is disabled outright (see
    `recommendation_safety.assess_eligibility`); this table is the *only*
    way to re-enable it — there is deliberately no query-string or
    request-parameter bypass anywhere in the recommendation endpoints.

    Never mutated in place: acknowledging again inserts a new row rather
    than updating an old one (same immutable-history convention as
    `RobustnessResult`), and revoking sets `revoked_at` rather than
    deleting — a full audit trail of when a profile did and didn't have
    an active acknowledgement. "Active" means the *latest* row for a
    profile has `revoked_at IS NULL` and `policy_version` matches the
    current `recommendation_safety.MEDICAL_ACKNOWLEDGEMENT_POLICY_
    VERSION` — a past acknowledgement under an older policy version
    doesn't carry forward if the policy's wording/scope changes.

    Acknowledging this never re-enables anything beyond running the
    engine: hard dietary exclusions, upper-limit penalties, and every
    other safety behaviour stay fully enforced regardless, and the
    profile's `medical_constraint_present` warning keeps showing on every
    response — this is not medical clearance, just "I understand this
    doesn't know my prescribed diet and want general suggestions
    anyway.\""""

    __tablename__ = "medical_recommendation_acknowledgements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int] = mapped_column(Integer, ForeignKey("profiles.id"), nullable=False, index=True)
    policy_version: Mapped[int] = mapped_column(Integer, nullable=False)
    acknowledged_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    # null while active; set to revoke — never deleted, so a profile's
    # full acknowledge/revoke history is always reconstructable
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Food(Base):
    __tablename__ = "foods"
    __table_args__ = (
        # search.py's search_foods_by_name/search_foods (ILIKE '%term%') and
        # its pg_trgm similarity() fallback, plus demo_data.py's seeding
        # lookups, all filter on Food.name with a leading wildcard — a
        # plain btree index can't help there. Measured on the real 1.4M-row
        # ingested catalog: demo account creation (6 name lookups) took
        # ~6.6s without this index; a GIN trigram index is what pg_trgm's
        # own docs recommend for exactly this substring/similarity pattern.
        # No-ops (falls back to a plain index) on SQLite, which the test
        # suite uses — trigram matching there is untested by design, since
        # search.py already gates the fuzzy path on postgresql specifically.
        Index("ix_foods_name_trgm", "name", postgresql_using="gin", postgresql_ops={"name": "gin_trgm_ops"}),
        # The same index over generic (non-branded) rows only, about 8,000
        # of the 1.4M. search_foods_by_name_hits fetches its generic pool
        # with this exact predicate; through the full index, a common word
        # ("cookie": 59,000 branded matches) made it visit every branded
        # match only to discard it. The predicate must stay identical to the
        # query's for the planner to use the index.
        Index(
            "ix_foods_name_trgm_generic", "name",
            postgresql_using="gin", postgresql_ops={"name": "gin_trgm_ops"},
            postgresql_where=text("data_type IS NULL OR data_type <> 'branded_food'"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    protein_g_per_100g: Mapped[float] = mapped_column(Float, nullable=False)

    # mg indispensable amino acid per g protein; keys match reference_patterns.AMINO_ACIDS.
    # Individual values may be null where source data doesn't cover that amino acid.
    amino_acids: Mapped[dict] = mapped_column(JSON, nullable=False)

    # per-amino-acid true ileal digestibility coefficients (0-1), for DIAAS
    digestibility_diaas: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # provenance of digestibility_diaas: "measured" (published coefficient for this
    # specific food) or "estimated" (broad food-category fallback), null if unset
    digestibility_diaas_source: Mapped[str | None] = mapped_column(String, nullable=True)

    # single overall crude protein digestibility coefficient (0-1), for PDCAAS
    digestibility_pdcaas: Mapped[float | None] = mapped_column(Float, nullable=True)

    # provenance of digestibility_pdcaas: "measured" (published coefficient for this
    # specific food) or "estimated" (broad food-category fallback), null if unset
    digestibility_pdcaas_source: Mapped[str | None] = mapped_column(String, nullable=True)

    # USDA FoodData Central provenance, null for manually-entered foods
    fdc_id: Mapped[int | None] = mapped_column(Integer, unique=True, nullable=True, index=True)
    data_type: Mapped[str | None] = mapped_column(String, nullable=True)

    # UPC/EAN barcode, from FDC's Branded Foods dataset — null for
    # Foundation/SR Legacy foods, which aren't sold as packaged retail items
    gtin_upc: Mapped[str | None] = mapped_column(String, unique=True, nullable=True, index=True)


class FoodNutrient(Base):
    __tablename__ = "food_nutrients"
    __table_args__ = (
        UniqueConstraint("food_id", "nutrient_key", name="uq_food_nutrient"),
        # Phase 5.2 technical audit: _rank_foods_by_nutrient() (gap-suggestions,
        # meal-optimize — both diary and meal-plan versions) filters by
        # nutrient_key and sorts by amount_per_100g descending on every call.
        # At 222k real ingested rows this was a 137ms parallel sequential
        # scan with no supporting index — this composite index serves that
        # exact filter+sort directly. See docs/production-readiness-audit.md.
        Index("ix_food_nutrients_key_amount", "nutrient_key", "amount_per_100g"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    food_id: Mapped[int] = mapped_column(Integer, ForeignKey("foods.id"), nullable=False, index=True)
    # key into nutrients.NUTRIENTS
    nutrient_key: Mapped[str] = mapped_column(String, nullable=False)
    # amount per 100g of food, in the unit nutrients.NUTRIENTS[nutrient_key].unit
    amount_per_100g: Mapped[float] = mapped_column(Float, nullable=False)


class FoundationNutrientBackfill(Base):
    """Audit log for data migration 868a02252a15 (Foundation Foods energy
    and folate backfill, canonical foods plan 1.3): one row per
    food_nutrients row that migration inserted, so its downgrade removes
    exactly those rows and nothing that was already present. Written and
    read only by that migration; the app never touches it. No foreign
    keys, so a re-ingest that replaces food_nutrients is never blocked by
    it. Must match the migration's create_table exactly (see
    check_schema_drift.py)."""

    __tablename__ = "foundation_nutrient_backfill"

    food_nutrient_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    food_id: Mapped[int] = mapped_column(Integer, nullable=False)
    nutrient_key: Mapped[str] = mapped_column(String, nullable=False)
    amount_per_100g: Mapped[float] = mapped_column(Float, nullable=False)


class Recipe(Base):
    __tablename__ = "recipes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    servings: Mapped[float] = mapped_column(Float, nullable=False)
    # visible to every user regardless of ownership/RecipeShare — for
    # curated stock recipes. Still owner-only to edit/delete/add-to-collection;
    # this only widens read access. Not settable via the API (no
    # RecipeCreate/RecipeUpdate field for it), only ever set directly in the db.
    is_public: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    # both optional — a recipe built directly in-app has neither. source_url
    # is where the recipe came from (if anywhere); method is free-text
    # cooking instructions, shown collapsed by default on the recipe page
    # since ingredients/scoring are this app's focus, not step-by-step prep.
    source_url: Mapped[str | None] = mapped_column(String, nullable=True)
    method: Mapped[str | None] = mapped_column(String, nullable=True)

    # --- stock-recipe provenance (stock_recipes/pipeline.py) ---
    # all nullable: only ever populated for is_system-owned recipes. A
    # user-created recipe leaves every one of these null forever.
    #
    # human-readable source name ("Pinch of Nom", "manual") — distinct from
    # source_url above, which is the specific page/attribution link shown
    # to end users; source_name is the adapter identity used for dedup and
    # for the excluded/included-sources report.
    # stock_recipes/manifest.py's ManifestEntry.slug — the authoritative
    # idempotency key for import-approved (prefer this over guessing from
    # source_url/title: a manual entry may have no source_url at all, and
    # titles aren't guaranteed unique). Unique among system-owned recipes;
    # null for every ordinary user-created recipe.
    import_slug: Mapped[str | None] = mapped_column(String, unique=True, nullable=True, index=True)
    source_name: Mapped[str | None] = mapped_column(String, nullable=True)
    # licence the source recipe was published under, where declared (e.g.
    # "CC-BY-SA-3.0") — null means "no licence found", not "public domain".
    source_licence: Mapped[str | None] = mapped_column(String, nullable=True)
    retrieved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # version stamp of stock_recipes/ingredient_parser.py at import time, so
    # a parser fix can identify which imported recipes were parsed with the
    # old logic and should be re-run through `refresh`.
    parser_version: Mapped[str | None] = mapped_column(String, nullable=True)
    # hash of the source's raw ingredient/serving data as of retrieved_at —
    # `refresh` recomputes this on every re-fetch; a change signals the
    # source recipe itself changed and should be flagged for review rather
    # than silently re-imported.
    content_fingerprint: Mapped[str | None] = mapped_column(String, nullable=True)
    # "discovered" | "parsed" | "matched" | "needs_review" | "approved" |
    # "rejected" | "imported" | "source_unavailable" — the pipeline stage
    # workflow (prompt section 4). Only ever set/read by stock_recipes/;
    # nothing in the ordinary recipe API cares about it.
    stock_status: Mapped[str | None] = mapped_column(String, nullable=True)
    # ingredient-match coverage at import time — proportion of ingredient
    # *lines* successfully matched to a Food, and proportion of ingredient
    # *mass* successfully matched (more meaningful where conversion data
    # permits it — see stock_recipes/food_matching.py). Both 0-1.
    match_coverage_lines: Mapped[float | None] = mapped_column(Float, nullable=True)
    match_coverage_mass: Mapped[float | None] = mapped_column(Float, nullable=True)
    # raw ingredient lines that stock_recipes/food_matching.py could not
    # resolve to any Food — kept for transparency even though they never
    # become RecipeIngredient rows (so the recipe's nutrition analysis is
    # honestly incomplete, not silently short by an unlisted ingredient).
    unresolved_ingredients: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # free-text label shown on "Educational Comparisons" collection members
    # (prompt section 2) — e.g. "rice alone, for comparison with rice+beans".
    # Null for every other stock recipe.
    educational_note: Mapped[str | None] = mapped_column(String, nullable=True)


class RecipeIngredient(Base):
    __tablename__ = "recipe_ingredients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    recipe_id: Mapped[int] = mapped_column(Integer, ForeignKey("recipes.id"), nullable=False, index=True)
    food_id: Mapped[int] = mapped_column(Integer, ForeignKey("foods.id"), nullable=False)
    quantity_g: Mapped[float] = mapped_column(Float, nullable=False)


class RecipeIngredientProvenance(Base):
    """Optional 1:1 supplement to a RecipeIngredient, populated only for
    stock-recipe ingredients imported via stock_recipes/ — everything
    section 5/6 of the stock-recipe spec wants tracked about how a
    RecipeIngredient's food_id/quantity_g were derived from a source's raw
    ingredient line. A plain user-built RecipeIngredient has no row here at
    all (not "empty", genuinely absent) — kept as a separate table rather
    than columns on RecipeIngredient so every existing user-recipe code
    path is completely untouched by this feature."""

    __tablename__ = "recipe_ingredient_provenance"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    recipe_ingredient_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("recipe_ingredients.id"), nullable=False, unique=True, index=True
    )
    # exactly as it appeared in the source ("2 tbsp tomato puree", "1 large
    # onion (peeled and finely diced)") — never reconstructed from the
    # parsed fields, so provenance survives even if the parser improves.
    raw_text: Mapped[str] = mapped_column(String, nullable=False)
    # both null for an unspecified amount ("salt to taste") — never invented.
    # Equal when the line gave a single amount rather than a range.
    quantity_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    quantity_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    # midpoint of min/max, in `unit` — what unit_conversion.py actually
    # converted to quantity_g. Null alongside quantity_min/max.
    normalised_quantity: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit: Mapped[str | None] = mapped_column(String, nullable=True)
    # free text describing prep ("peeled and finely diced"), stripped out of
    # the ingredient name before food matching ran against it.
    prep_note: Mapped[str | None] = mapped_column(String, nullable=True)
    optional_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    # ingredient-list section heading ("For the sauce", "To serve"), null if
    # the source had no sections.
    section: Mapped[str | None] = mapped_column(String, nullable=True)
    # ingredient_parser.py's confidence in raw_text -> (quantity, unit, name)
    # (0-1) — low for anything it had to guess at (e.g. an unrecognised unit).
    parsing_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    # "alias" | "canonical" | "exact_name" | "fuzzy" | "manual_review" —
    # which tier of food_matching.py's priority order resolved this
    # ingredient. Null if unresolved (see Recipe.unresolved_ingredients).
    match_method: Mapped[str | None] = mapped_column(String, nullable=True)
    match_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    # only set when match_method is "alias"/"manual_review" — the
    # ingredient_aliases.AliasRelationship value behind that match
    # ("exact" | "regional_equivalent" | "close_analogue" |
    # "category_proxy" | "reviewed_substitution"; see food_matching.
    # MatchResult.relationship and prompt sections 1/8). Null for
    # "canonical"/"fuzzy" matches, and for an unresolved ingredient.
    # Exposed via the API/frontend as provenance metadata only — never
    # read by aggregation.py, so it can't affect a nutrition calculation.
    match_relationship: Mapped[str | None] = mapped_column(String, nullable=True)
    # the AliasTarget.rationale behind an "alias"/"manual_review" match —
    # the human-readable sentence shown in the API/frontend (prompt
    # section 6). Null for "canonical"/"fuzzy" matches.
    match_rationale: Mapped[str | None] = mapped_column(String, nullable=True)
    # the AliasTarget's pinned fdc_id/food_id, if any, regardless of
    # whether it actually resolved (prompt section 5's "preferred target
    # identifier") — both null for a match with no pinned id at all.
    match_preferred_fdc_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    match_preferred_food_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # True only when a preferred fdc_id/food_id was set but didn't
    # resolve, so the description search_phrase resolved this match
    # instead (prompt section 5's "whether preferred-ID or fallback
    # search resolved the food"). Null when not applicable (no alias/
    # manual_review match at all, e.g. canonical/fuzzy/unresolved).
    match_used_fallback: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    # a human-readable note when this match's target-validation is worth a
    # maintainer's attention (dangling preferred id, name drift since
    # review) — see food_matching.validate_reviewed_mappings, which checks
    # the alias TABLE; this is the same check's result for the specific
    # match THIS ingredient actually made. Null when nothing was amiss.
    match_validation_warning: Mapped[str | None] = mapped_column(String, nullable=True)
    # other candidate foods food_matching.py considered, most to least likely
    # — [{"food_id": int, "name": str, "score": float}, ...]. Informational,
    # for the review file; never auto-applied.
    match_candidates: Mapped[list | None] = mapped_column(JSON, nullable=True)
    manually_approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    # unit_conversion.py's working, when `unit` wasn't already grams/kg —
    # e.g. {"unit_weight_g": 60, "source": "density_table", "confidence": "low"}.
    # Null when the source line was already in grams/kg (no assumption made).
    conversion_assumptions: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class RecipeShare(Base):
    __tablename__ = "recipe_shares"
    __table_args__ = (UniqueConstraint("recipe_id", "shared_with_user_id", name="uq_recipe_share"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    recipe_id: Mapped[int] = mapped_column(Integer, ForeignKey("recipes.id"), nullable=False, index=True)
    shared_with_user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class RecipeRating(Base):
    __tablename__ = "recipe_ratings"
    __table_args__ = (UniqueConstraint("recipe_id", "user_id", name="uq_recipe_rating"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    recipe_id: Mapped[int] = mapped_column(Integer, ForeignKey("recipes.id"), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    rating: Mapped[int] = mapped_column(Integer, nullable=False)  # 1-5, enforced in schemas.RecipeRatingCreate
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class RecipeComment(Base):
    __tablename__ = "recipe_comments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    recipe_id: Mapped[int] = mapped_column(Integer, ForeignKey("recipes.id"), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    body: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class RecipeTag(Base):
    __tablename__ = "recipe_tags"
    __table_args__ = (UniqueConstraint("recipe_id", "tag", name="uq_recipe_tag"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    recipe_id: Mapped[int] = mapped_column(Integer, ForeignKey("recipes.id"), nullable=False, index=True)
    # denormalized string rather than a separate Tag entity — tags are
    # scoped to whoever owns the recipe (no cross-user tag reuse/renaming
    # to worry about), so there's nothing a normalized Tag table would buy
    tag: Mapped[str] = mapped_column(String, nullable=False, index=True)


class Collection(Base):
    __tablename__ = "collections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    # same meaning as Recipe.is_public — visible to every user, but only
    # the owner can rename/delete it or add/remove recipes. Not settable
    # via the API, only ever set directly in the db.
    is_public: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")


class CollectionRecipe(Base):
    __tablename__ = "collection_recipes"
    __table_args__ = (UniqueConstraint("collection_id", "recipe_id", name="uq_collection_recipe"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    collection_id: Mapped[int] = mapped_column(Integer, ForeignKey("collections.id"), nullable=False, index=True)
    # the recipe doesn't have to be owned by the collection's owner — a
    # recipe shared with you can be filed into your own collection too,
    # same as it can be copied; unlike copying, this doesn't clone anything
    recipe_id: Mapped[int] = mapped_column(Integer, ForeignKey("recipes.id"), nullable=False, index=True)

    # --- stock-collection assignment metadata (prompt section 11) ---
    # all null for an ordinary user filing their own recipe into their own
    # collection via the API — only stock_recipes/pipeline.py ever sets
    # these, for a system-owned collection's membership rows.
    # "manual" | "source_supplied" | "computed"
    assignment_source: Mapped[str | None] = mapped_column(String, nullable=True)
    assignment_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    assignment_reason: Mapped[str | None] = mapped_column(String, nullable=True)
    # "approved" | "pending" | "rejected" — defaults to "approved" so every
    # existing/ordinary personal-collection membership (added straight
    # through the API, never through this workflow) is unaffected.
    approval_status: Mapped[str] = mapped_column(String, nullable=False, default="approved", server_default="approved")


class RobustnessResult(Base):
    """One immutable nutritional-robustness analysis run for a recipe —
    see stock_recipes/robustness.py for the Monte Carlo simulation that
    produces this, and prompt sections 9/10 for what a robustness rating
    is and (importantly) isn't.

    Multiple rows can exist per recipe: `analyse`/`refresh` never update
    or delete a past result (model_version, computed_at, and the
    simulation parameters are stored precisely so any given row can
    always be identified as stale-or-not and reproduced), they insert a
    new row and flip `is_latest` — see stock_recipes/pipeline.py's
    _upsert_robustness. This is what prompt section 4 wants: a full
    history retained for auditing/debugging/scientific comparison
    (e.g. "did this recipe's rating change when the model was updated,
    or only when its ingredients did?"), while
    routers/recipes.py's /robustness endpoint continues to expose only
    `is_latest=True` — the history exists for whoever goes looking, not
    as something every caller has to filter out."""

    __tablename__ = "robustness_results"
    __table_args__ = (
        Index("ix_robustness_results_recipe_id_is_latest", "recipe_id", "is_latest"),
        # enforces "at most one current run per recipe" at the database
        # level (prompt section 9), not just by convention in
        # _upsert_robustness's application code — a partial unique index,
        # supported by both Postgres (production) and SQLite (tests) since
        # SQLite 3.8.0, so it's the strongest constraint available on
        # either dialect this project actually runs against.
        Index(
            "uq_robustness_results_recipe_id_latest", "recipe_id", unique=True,
            postgresql_where=text("is_latest"), sqlite_where=text("is_latest"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    recipe_id: Mapped[int] = mapped_column(Integer, ForeignKey("recipes.id"), nullable=False, index=True)
    # exactly one row per recipe_id should have is_latest=True at any time
    # — enforced by _upsert_robustness's insert-then-flip-previous
    # sequence, not a DB constraint (SQLite/Postgres partial-unique-index
    # syntax differs enough that a hand-rolled check here wasn't worth the
    # portability cost; see _upsert_robustness's docstring).
    is_latest: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    # stock_recipes/robustness.py's ROBUSTNESS_MODEL_VERSION at analysis time
    model_version: Mapped[str] = mapped_column(String, nullable=False)
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    simulation_count: Mapped[int] = mapped_column(Integer, nullable=False)
    random_seed: Mapped[int] = mapped_column(Integer, nullable=False)
    # keyed by metric ("protein", "absorbed_protein_diaas",
    # "absorbed_protein_pdcaas", "protein_quality_diaas",
    # "protein_quality_pdcaas", "iron", "calcium", "fibre", "sodium"); each
    # value is {baseline, median, p10, p90, cv, prob_above_threshold,
    # threshold, top_influential: [{ingredient, impact}], optional_sensitivity,
    # unmatched_uncertainty_note, display_rating: 1-5|null, explanation,
    # not_calculated_reason: str|null}. A metric this app has no validated
    # model for (e.g. anything phytate/oxalate-dependent) is present with
    # display_rating=null and a not_calculated_reason, never a fabricated
    # score — see robustness.py's module docstring.
    metrics: Mapped[dict] = mapped_column(JSON, nullable=False)
    overall_rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    overall_explanation: Mapped[str] = mapped_column(String, nullable=False)


class DiaryEntry(Base):
    __tablename__ = "diary_entries"
    __table_args__ = (
        # exactly one of (food_id, quantity_g) / (recipe_id, quantity_servings)
        CheckConstraint(
            "(food_id IS NOT NULL AND quantity_g IS NOT NULL AND recipe_id IS NULL AND quantity_servings IS NULL) "
            "OR (recipe_id IS NOT NULL AND quantity_servings IS NOT NULL AND food_id IS NULL AND quantity_g IS NULL)",
            name="ck_diary_entry_exactly_one_of_food_or_recipe",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    profile_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("profiles.id"), nullable=True, index=True)
    entry_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    meal: Mapped[str] = mapped_column(String, nullable=False)  # "breakfast" | "lunch" | "dinner" | "snack"

    food_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("foods.id"), nullable=True)
    quantity_g: Mapped[float | None] = mapped_column(Float, nullable=True)

    # a recipe entry is logged in servings (recipes are already computed
    # per-serving) rather than grams, since a recipe's total mass isn't tracked
    recipe_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("recipes.id"), nullable=True)
    quantity_servings: Mapped[float | None] = mapped_column(Float, nullable=True)

    # audit metadata — bumped on every mutation (currently only the
    # substitution-apply endpoint mutates an existing row rather than
    # delete+recreate). No longer the optimistic-concurrency check itself
    # (see `version` below, production-hardening prompt 3) — kept as a
    # plain "when was this last touched" timestamp, which `version` alone
    # doesn't give a caller.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False,
        default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc),
    )

    # the optimistic-concurrency check `SubstitutionApplyIn.expected_
    # version` compares against (production-hardening prompt 3, replacing
    # the timestamp-based check hardening prompt 6/8 used — a plain
    # integer equality comparison has none of a timestamp's
    # precision/timezone-normalisation edge cases).
    #
    # Structurally enforced, not just conventionally incremented
    # (operational-hardening prompt 4): `__mapper_args__["version_id_col"]`
    # below tells SQLAlchemy to manage this column itself on every flush
    # — every UPDATE it emits for this table gets `WHERE version =
    # <the value this session loaded>` appended and `version = version +
    # 1` added to SET, and if zero rows match (because some other
    # transaction already changed this row and bumped its version first)
    # SQLAlchemy raises `StaleDataError` instead of silently updating
    # nothing. This is what actually closes the race a purely
    # application-level "check then write" can't: two requests can both
    # read the same version and both pass an equality check in Python,
    # but only one of their UPDATEs can match the WHERE clause once the
    # other has already committed — the loser's commit fails at the
    # database, not by hoping every future mutation site remembers to
    # increment this column itself. See `app/entry_mutation.py`, the one
    # place that translates `StaleDataError` into this app's own
    # `EntryConflict` for routers to catch.
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")

    __mapper_args__ = {"version_id_col": version}


class DiarySnapshot(Base):
    """A frozen copy of a diary day's computed nutrient breakdown, taken
    explicitly by the user (not automatic — see docs/live-vs-snapshot-mode.md
    for why). Immutable once created: the whole point is that Snapshot Mode
    reproduces exactly what was computed at snapshot time, even after
    methodology_version moves on. Days never snapshotted only ever exist in
    Live Mode — this table does not retroactively cover diary history from
    before this feature existed."""

    __tablename__ = "diary_snapshots"
    __table_args__ = (UniqueConstraint("profile_id", "entry_date", name="uq_diary_snapshot_user_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    profile_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("profiles.id"), nullable=True, index=True)
    entry_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    # the DiarySummaryOut-shaped payload, as JSON, exactly as computed at
    # snapshot time — see routers/diary.py's snapshot endpoint
    summary_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    drv_methodology_version: Mapped[str] = mapped_column(String, nullable=False)
    scoring_methodology_version: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class ApiKey(Base):
    """A public-API credential (Phase 3.2) — separate from the JWT session
    auth used everywhere else in the app. Keys are created via the JWT-
    authed /api/api-keys endpoints and then used, via the X-API-Key header,
    against the versioned /api/v1/* public endpoints. See api_keys.py."""

    __tablename__ = "api_keys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    # sha256 of the actual key — see api_keys.py::hash_api_key for why
    # sha256 rather than bcrypt for this. The raw key is shown to the user
    # exactly once, at creation; only its hash is ever stored.
    key_hash: Mapped[str] = mapped_column(String, nullable=False, unique=True, index=True)
    # first few characters of the raw key, stored in the clear so a user
    # can tell their keys apart in a list without the full secret being
    # displayable again
    key_prefix: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    quota_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=1000, server_default="1000")
    requests_this_period: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    period_started_at: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)


class ClinicianClientLink(Base):
    """Grants a clinician (any registered user acting as one — this app has
    no license-verification mechanism, see docs/professional-dashboard-scope.md)
    read access to a client's diary data, subject to the client's explicit
    consent. Deliberately NOT a direct grant-by-email like RecipeShare —
    unlike sharing a recipe you own, this grants access to someone else's
    private health data, so it requires the client to accept before
    `status` moves from "pending" to "active". Either party can revoke.

    client_user_id is nullable to support inviting someone who doesn't have
    an account yet (see routers/clinician.py's invite_client): such a row
    is created with client_user_id=NULL, invite_email set to the address
    invited, and invite_token set to an unguessable value used both by the
    public /invite/{token} preview page and by routers/auth.py's register()
    to resolve client_user_id automatically the moment that email
    registers. This never skips the explicit-consent step above — the row
    still starts, and stays, "pending" until the (now real) client
    explicitly accepts, exactly as for an invite sent to an
    already-registered email."""

    __tablename__ = "clinician_client_links"
    __table_args__ = (
        UniqueConstraint("clinician_user_id", "client_user_id", name="uq_clinician_client"),
        # the above allows unlimited rows with client_user_id NULL (most
        # DBs treat every NULL as distinct for uniqueness purposes), so
        # two concurrent invites from the same clinician to the same
        # unregistered address could otherwise both be created; this
        # partial index closes that race — only enforced while
        # client_user_id is still NULL, so it never constrains real
        # (resolved) links at all. Found by an automated PR review: two
        # such rows would both later try to resolve to the same
        # client_user_id at registration and collide with the
        # constraint above, returning a 500 that blocks the new account
        # from being created at all, not just the invite.
        Index(
            "uq_clinician_invite_email_unresolved", "clinician_user_id", "invite_email",
            unique=True, postgresql_where=text("client_user_id IS NULL"), sqlite_where=text("client_user_id IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    clinician_user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    client_user_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String, nullable=False, default="pending")  # "pending" | "active" | "revoked"
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # only set while client_user_id is still NULL — an unregistered invite's
    # target address, and the token in its join-link/preview URL. Both are
    # cleared (not just left stale) once resolved: invite_email is nulled
    # alongside client_user_id being set, and invite_token specifically is
    # single-use, cleared on resolution so it can't be replayed against a
    # different email later.
    invite_email: Mapped[str | None] = mapped_column(String, nullable=True)
    invite_token: Mapped[str | None] = mapped_column(String, nullable=True, unique=True, index=True)
    # the clinician's own wording, sent verbatim in the invite email body —
    # editable per-invite rather than a fixed template (see
    # DEFAULT_INVITE_MESSAGE for what a client starts from). Only
    # meaningful for an unregistered invite; null for a direct invite to an
    # already-registered email, which sends no email at all.
    invite_message: Mapped[str | None] = mapped_column(String, nullable=True)


class ClinicianNote(Base):
    """A clinician's private note about a client — never exposed to the
    client themselves via any endpoint. Requires an active
    ClinicianClientLink to create or read (enforced in routers/clinician.py,
    not at the DB layer)."""

    __tablename__ = "clinician_notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    clinician_user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    client_user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    note_text: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class MealPlanEntry(Base):
    __tablename__ = "meal_plan_entries"
    __table_args__ = (
        # exactly one of (food_id, quantity_g) / (recipe_id, quantity_servings) — same shape as DiaryEntry
        CheckConstraint(
            "(food_id IS NOT NULL AND quantity_g IS NOT NULL AND recipe_id IS NULL AND quantity_servings IS NULL) "
            "OR (recipe_id IS NOT NULL AND quantity_servings IS NOT NULL AND food_id IS NULL AND quantity_g IS NULL)",
            name="ck_meal_plan_entry_exactly_one_of_food_or_recipe",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    profile_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("profiles.id"), nullable=True, index=True)
    plan_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    meal: Mapped[str] = mapped_column(String, nullable=False)  # "breakfast" | "lunch" | "dinner" | "snack"

    food_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("foods.id"), nullable=True)
    quantity_g: Mapped[float | None] = mapped_column(Float, nullable=True)

    recipe_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("recipes.id"), nullable=True)
    quantity_servings: Mapped[float | None] = mapped_column(Float, nullable=True)

    # see DiaryEntry.updated_at/.version's own docstrings — same audit
    # timestamp + optimistic-concurrency version, same reasons.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False,
        default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc),
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")

    __mapper_args__ = {"version_id_col": version}


class FoodPrice(Base):
    __tablename__ = "food_prices"
    __table_args__ = (UniqueConstraint("user_id", "food_id", name="uq_food_price_user_food"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    food_id: Mapped[int] = mapped_column(Integer, ForeignKey("foods.id"), nullable=False, index=True)
    # what the user actually sees on the shelf/receipt — price-per-100g is
    # derived from these at query time rather than stored, so re-editing
    # either field doesn't require the user to redo any unit conversion
    package_price: Mapped[float] = mapped_column(Float, nullable=False)
    package_quantity_g: Mapped[float] = mapped_column(Float, nullable=False)


class MealPlanTemplate(Base):
    __tablename__ = "meal_plan_templates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    profile_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("profiles.id"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class MealPlanTemplateEntry(Base):
    __tablename__ = "meal_plan_template_entries"
    __table_args__ = (
        # exactly one of (food_id, quantity_g) / (recipe_id, quantity_servings) — same shape as MealPlanEntry
        CheckConstraint(
            "(food_id IS NOT NULL AND quantity_g IS NOT NULL AND recipe_id IS NULL AND quantity_servings IS NULL) "
            "OR (recipe_id IS NOT NULL AND quantity_servings IS NOT NULL AND food_id IS NULL AND quantity_g IS NULL)",
            name="ck_meal_plan_template_entry_exactly_one_of_food_or_recipe",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    template_id: Mapped[int] = mapped_column(Integer, ForeignKey("meal_plan_templates.id"), nullable=False, index=True)
    # 0 = Monday .. 6 = Sunday, relative to whatever week the template gets applied to —
    # a template has no absolute dates of its own, that's the whole point of it being reusable
    day_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    meal: Mapped[str] = mapped_column(String, nullable=False)  # "breakfast" | "lunch" | "dinner" | "snack"

    food_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("foods.id"), nullable=True)
    quantity_g: Mapped[float | None] = mapped_column(Float, nullable=True)

    recipe_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("recipes.id"), nullable=True)
    quantity_servings: Mapped[float | None] = mapped_column(Float, nullable=True)


class DiaryMealTemplate(Base):
    __tablename__ = "diary_meal_templates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    profile_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("profiles.id"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class DiaryMealTemplateItem(Base):
    __tablename__ = "diary_meal_template_items"
    __table_args__ = (
        # exactly one of (food_id, quantity_g) / (recipe_id, quantity_servings) — same shape as DiaryEntry.
        # No date/meal here — unlike MealPlanTemplateEntry's day_offset, a meal template isn't tied to
        # any particular slot in the week, it's applied to whatever date+meal the user picks when logging.
        CheckConstraint(
            "(food_id IS NOT NULL AND quantity_g IS NOT NULL AND recipe_id IS NULL AND quantity_servings IS NULL) "
            "OR (recipe_id IS NOT NULL AND quantity_servings IS NOT NULL AND food_id IS NULL AND quantity_g IS NULL)",
            name="ck_diary_meal_template_item_exactly_one_of_food_or_recipe",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    template_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("diary_meal_templates.id"), nullable=False, index=True
    )

    food_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("foods.id"), nullable=True)
    quantity_g: Mapped[float | None] = mapped_column(Float, nullable=True)

    recipe_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("recipes.id"), nullable=True)
    quantity_servings: Mapped[float | None] = mapped_column(Float, nullable=True)


class WeightLog(Base):
    __tablename__ = "weight_logs"
    __table_args__ = (UniqueConstraint("profile_id", "log_date", name="uq_weight_log_user_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    profile_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("profiles.id"), nullable=True, index=True)
    log_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    weight_kg: Mapped[float] = mapped_column(Float, nullable=False)


class SavedFilterPreset(Base):
    __tablename__ = "saved_filter_presets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    profile_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("profiles.id"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    scope: Mapped[str] = mapped_column(String, nullable=False)  # "food" | "recipe"
    # list of {"key": str, "op": "gte"|"lte"|"eq", "value": float} — same
    # shape as search.NutrientFilter, validated against FOOD_FILTER_KEYS /
    # RECIPE_FILTER_KEYS at save time in routers/presets.py
    filters: Mapped[list] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class CompoundObservation(Base):
    """A single reported value for how much of some dietary compound (e.g.
    "phytate" — see docs/phytate-evidence-review.md; oxalate/tannin are
    explicitly out of scope for now) a specific food/preparation contains,
    as published in one external dataset. Generic across compounds by
    design — nothing here is phytate-specific — so a later compound adds
    rows with a new `compound` value, not a schema change.

    Deliberately a separate table from Food/FoodNutrient: this data has a
    different provenance/confidence shape (external per-compound
    literature compilations, not the FDC catalog Food/FoodNutrient are
    built from), and an observation may have no confident match to a Food
    row at all — matched_food_id is nullable so it's still stored for a
    maintainer to review rather than silently dropped (see prompts.txt
    Prompt 2/3's ground rules).
    """

    __tablename__ = "compound_observations"
    __table_args__ = (
        # match_relationship reuses RecipeIngredientProvenance's
        # AliasRelationship vocabulary (exact / regional_equivalent /
        # close_analogue / category_proxy — see ingredient_aliases.py)
        # plus "needs_review" for a candidate match no ingestion script
        # could confidently place (prompts.txt Prompt 3). Enforced here,
        # not just documented in a comment, because a silently-invented
        # sixth value would defeat the point of a shared, honest
        # confidence vocabulary.
        CheckConstraint(
            "match_relationship IN ('exact', 'regional_equivalent', 'close_analogue', "
            "'category_proxy', 'needs_review')",
            name="ck_compound_observation_match_relationship",
        ),
        # normalised_value/unit/basis/method are derived together (see
        # their column comments) — fully present or fully absent, never
        # partial. normalisation_method is included so incomplete
        # conversion provenance (a normalised triple with no recorded
        # method, or a method with no normalised triple) can't persist.
        CheckConstraint(
            "(normalised_value IS NULL AND normalised_unit IS NULL AND normalised_basis IS NULL "
            "AND normalisation_method IS NULL) "
            "OR (normalised_value IS NOT NULL AND normalised_unit IS NOT NULL AND normalised_basis IS NOT NULL "
            "AND normalisation_method IS NOT NULL)",
            name="ck_compound_observation_normalised_all_or_none",
        ),
        # Prompt 5's seven-value vocabulary — a silently-invented eighth
        # value would defeat the point of an honest, closed qualifier set,
        # same reasoning as ck_compound_observation_match_relationship.
        CheckConstraint(
            "value_qualifier IN ('measured', 'reported_zero', 'below_detection_limit', "
            "'below_quantification_limit', 'trace', 'not_reported', 'unparseable')",
            name="ck_compound_observation_value_qualifier",
        ),
        # measured/reported_zero are the only qualifiers backed by a real
        # number; the other five (no value at all, by construction — see
        # value_qualifier's column comment) must never carry one, and
        # original_value_provenance only makes sense paired with an
        # actual original_value.
        CheckConstraint(
            "(value_qualifier IN ('measured', 'reported_zero') "
            "AND original_value IS NOT NULL AND original_value_provenance IS NOT NULL) "
            "OR (value_qualifier NOT IN ('measured', 'reported_zero') "
            "AND original_value IS NULL AND original_value_provenance IS NULL)",
            name="ck_compound_observation_value_qualifier_pairing",
        ),
        CheckConstraint(
            "original_value_provenance IS NULL "
            "OR original_value_provenance IN ('source_reported', 'converted', 'imputed')",
            name="ck_compound_observation_original_value_provenance",
        ),
        CheckConstraint(
            "(detection_limit_value IS NULL AND detection_limit_unit IS NULL) "
            "OR (detection_limit_value IS NOT NULL AND detection_limit_unit IS NOT NULL)",
            name="ck_compound_observation_detection_limit_pairing",
        ),
        # lets re-running an ingestion script find "this exact source row
        # already has an observation" instead of duplicating it. Silent
        # for sources with no row identifier (source_row_identifier NULL
        # never conflicts with another NULL under standard unique-
        # constraint semantics) — those sources need their own dedup
        # strategy in the ingestion script, out of scope here.
        UniqueConstraint(
            "compound", "source_dataset_name", "source_dataset_version", "source_row_identifier",
            name="uq_compound_observation_source_row",
        ),
        Index("ix_compound_observations_compound_food", "compound", "matched_food_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    # "phytate" for this phase; generic so oxalate/tannin (separately
    # scoped) can reuse this table later without a migration.
    compound: Mapped[str] = mapped_column(String, nullable=False, index=True)
    # specific form/fraction the source measured, where it distinguishes
    # one (e.g. "IP6", "total inositol phosphates") — null when the
    # source reports one undifferentiated total.
    compound_fraction: Mapped[str | None] = mapped_column(String, nullable=True)

    # value and unit exactly as the source dataset published them — never
    # altered, so this is always independently recoverable even if
    # normalisation logic below changes or turns out to be wrong.
    # Nullable since Prompt 5 (prompts.txt): a censored/non-numeric source
    # cell ("< LOD", "trace", blank) has no number to store here at all —
    # see value_qualifier/original_value_text below for what's preserved
    # instead. Never populated with a fabricated 0 or any other stand-in.
    original_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    original_unit: Mapped[str] = mapped_column(String, nullable=False)
    # "per_100g_edible_portion" | "per_100g_dry_matter" | other source-
    # stated basis — explicit per row rather than assumed at the dataset
    # level, since a single source can mix bases across entries (see
    # docs/phytate-evidence-review.md on wet/dry-basis reporting).
    original_basis: Mapped[str] = mapped_column(String, nullable=False)

    # Prompt 5 (prompts.txt): preserves the exact original reported cell
    # text regardless of whether it parsed as a number — "547.507", "<
    # LOD", "trace", or "" for a genuinely blank cell — so provenance
    # survives even when original_value is null.
    original_value_text: Mapped[str] = mapped_column(String, nullable=False)

    # What kind of value this row actually represents. "measured" and
    # "reported_zero" are the only qualifiers that pair with a non-null
    # original_value (see ck_compound_observation_value_qualifier_pairing)
    # — reported_zero is kept distinct from measured so a literal
    # source-reported 0 is never conflated with "no value reported at
    # all" (below_detection_limit/below_quantification_limit/trace/
    # not_reported/unparseable), and none of those five is ever silently
    # coerced to 0.
    value_qualifier: Mapped[str] = mapped_column(String, nullable=False)

    # Only populated when the source explicitly states a detection/
    # quantification limit alongside a censored value — never invented
    # when the source (e.g. PhyFoodComp's "< LOD" cells) gives no number
    # at all. All-or-none together (see
    # ck_compound_observation_detection_limit_pairing).
    detection_limit_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    detection_limit_unit: Mapped[str | None] = mapped_column(String, nullable=True)

    # Whether original_value (when not null) came straight from the
    # source, was converted by this app, or was imputed — distinct from
    # normalisation_method below, which documents how normalised_value
    # (a further-derived figure) was produced, not original_value's own
    # provenance. Every ingestion path in this app today only ever
    # source-reports original_value; "converted"/"imputed" exist for a
    # future source that might do either.
    original_value_provenance: Mapped[str | None] = mapped_column(String, nullable=True)

    # this app's normalised value/unit/basis, when normalisation (e.g. a
    # dry-matter -> edible-portion conversion) was needed and possible —
    # all three null together when the original value already matched
    # what this app standardises on, so there was nothing to derive.
    normalised_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    normalised_unit: Mapped[str | None] = mapped_column(String, nullable=True)
    normalised_basis: Mapped[str | None] = mapped_column(String, nullable=True)
    # human-readable account of how normalised_value was derived from
    # original_value (e.g. "converted from dry-matter using source-
    # reported moisture content of 11.2%") — the working, not just the
    # result, so a reviewer can sanity-check the conversion itself.
    normalisation_method: Mapped[str | None] = mapped_column(String, nullable=True)

    # the food name/description exactly as the source dataset gave it —
    # not FDC's name for whatever it eventually gets matched to.
    source_food_description: Mapped[str] = mapped_column(String, nullable=False)
    # cooking/processing state as the source described it ("raw", "boiled
    # 30 min", "dehulled and milled") — free text, since sources vary
    # widely in how (or whether) they record this.
    source_preparation_state: Mapped[str | None] = mapped_column(String, nullable=True)

    # dataset-level metadata, constant across one ingestion run rather
    # than per-row source data — an ingestion script sets these from its
    # own constants (see docs/phytate-evidence-review.md's citation
    # list), not from anything row-specific.
    source_dataset_name: Mapped[str] = mapped_column(String, nullable=False)
    source_dataset_citation: Mapped[str] = mapped_column(String, nullable=False)
    source_dataset_version: Mapped[str] = mapped_column(String, nullable=False)
    source_access_date: Mapped[date] = mapped_column(Date, nullable=False)

    # analytical method, in the source's own terms (e.g. PhyFoodComp's
    # HPLC vs anion-exchange vs colorimetric-precipitation tagnames) —
    # null when the source doesn't record it for this row.
    analytical_method: Mapped[str | None] = mapped_column(String, nullable=True)

    # a stable per-row identifier from the source dataset itself (its own
    # row/food code), where it has one — see uq_compound_observation_source_row.
    # Null for sources with no such identifier.
    source_row_identifier: Mapped[str | None] = mapped_column(String, nullable=True)

    # honest match-confidence metadata for matched_food_id below — see
    # the ck_compound_observation_match_relationship CheckConstraint for
    # allowed values. Always set, even when matched_food_id is null (a
    # "needs_review" observation is still worth storing — see class
    # docstring).
    match_relationship: Mapped[str] = mapped_column(String, nullable=False)
    match_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    # human-readable justification for the match (or for why it was left
    # needs_review) — shown to whoever reviews the flagged list in Prompt 3.
    match_rationale: Mapped[str | None] = mapped_column(String, nullable=True)

    # nullable: an observation with no confident FDC match is still
    # stored (ground rules, Prompt 2) rather than discarded — it just
    # can't be used in any FDC-food-keyed display until it's matched.
    matched_food_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("foods.id"), nullable=True, index=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class ImportManifest(Base):
    """A recorded snapshot of one externally-sourced dataset/catalogue as
    it existed at some point this app depended on it — general-purpose
    across sources (the USDA FDC Food catalogue, PhyFoodComp, any later
    compound source), per prompts.txt PROMPT 2's requirement not to
    scatter a release string through 1,139 individual mapping rows.

    Exists because neither `Food` nor `ingest_fdc.py` records which FDC
    "Download Datasets" release actually populated the live catalogue —
    confirmed by inspection (no release/version field anywhere, and
    `ingest_fdc.py`'s own data-loading logic hasn't changed since the
    single historical ingestion run that built the current Food table,
    per git history). Rather than guess a release date, `checksum` is a
    deterministic fingerprint of the catalogue rows actually relied on
    (see app.catalogue_manifest), so future drift is still detectable
    even though the original release identity is unrecoverable.
    """

    __tablename__ = "import_manifests"
    __table_args__ = (
        UniqueConstraint("source_name", "checksum", name="uq_import_manifest_source_checksum"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    # e.g. "usda_fdc_food_catalogue", "phyfoodcomp_1_0" — one row per
    # distinct snapshot of one source, not one row per source overall.
    source_name: Mapped[str] = mapped_column(String, nullable=False, index=True)

    # The source's own release/version label, when positively known.
    # Explicit "unrecorded_at_ingestion" (not blank/NULL) when the true
    # upstream release could not be verified from any repository
    # configuration, ingest metadata, or embedded source citation — a
    # missing value here must never be read as "assume the latest
    # release", per prompts.txt's fail-closed default.
    release_version: Mapped[str] = mapped_column(String, nullable=False)

    # When this snapshot was captured (not necessarily when the source
    # was originally published — see release_version's caveat above).
    import_date: Mapped[date] = mapped_column(Date, nullable=False)

    # Deterministic fingerprint over the exact rows this snapshot
    # represents (see app.catalogue_manifest for the FDC computation) —
    # the actual drift-detection mechanism, independent of whether
    # release_version is known.
    checksum: Mapped[str] = mapped_column(String, nullable=False)

    # Row count backing the checksum, for a cheap human-readable drift
    # sanity check without recomputing the full fingerprint.
    row_count: Mapped[int] = mapped_column(Integer, nullable=False)

    # Version of the methodology/code that computed this snapshot's
    # checksum — so a later change to what's included in the fingerprint
    # doesn't silently get compared against an incompatible old value.
    importer_version: Mapped[str] = mapped_column(String, nullable=False)

    notes: Mapped[str | None] = mapped_column(String, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class CompoundImportAuditRecord(Base):
    """An immutable audit row for one real (--apply) run of a compound
    reviewed-import command — prompts.txt PROMPT 10. Never written for a
    dry run: dry-run's whole safety design rests on "writes nothing to
    the database, ever" (see import_reviewed_phytate_mappings.py's module
    docstring), and an audit-log write is still a database write, so
    extending that guarantee to cover this table too was judged safer
    than recording dry-run attempts here.

    Exists because the write path previously only carried an operator's
    self-declared --scope string, never actually checked against
    app.source_licence_policy — a real gap prompts.txt PROMPT 10 closes.
    This table is the durable record that a given import run was in fact
    checked, and against what: the exact licence status, destination
    surface, and source/workbook/catalogue identity at the moment of
    that specific apply, not a claim reconstructible only from whichever
    CompoundObservation rows happen to still exist afterward (which,
    across repeated re-imports, "unchanged" rows and "updated" rows,
    would not on their own reproduce this history).

    Written inside the same transaction as the observations it accounts
    for (see apply_plans' caller) so a rolled-back import never leaves an
    audit row behind with no matching data, and a successfully committed
    import never lacks one."""

    __tablename__ = "compound_import_audit_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    # e.g. "phytate" — CompoundObservation.compound this run wrote.
    compound: Mapped[str] = mapped_column(String, nullable=False, index=True)

    # e.g. "phyfoodcomp_1_0" — app.source_licence_policy's source_key for
    # the data this run consumed.
    source_key: Mapped[str] = mapped_column(String, nullable=False, index=True)

    dataset_version: Mapped[str] = mapped_column(String, nullable=False)

    # SourceLicencePolicy.licence_status *at the moment of this run* —
    # never re-derived from the current live policy afterward, since the
    # policy can legitimately change (e.g. once FAO responds) without
    # rewriting history about what was true when this import actually ran.
    licence_status_at_import: Mapped[str] = mapped_column(String, nullable=False)

    # The app.source_licence_policy surface this run was authorised
    # against — checked both against SOURCE_LICENCE_POLICIES and against
    # this deployment's own DEPLOYMENT_PERMITTED_SURFACES configuration
    # before the transaction that produced this row was ever opened.
    destination_surface: Mapped[str] = mapped_column(String, nullable=False)

    workbook_checksum: Mapped[str] = mapped_column(String, nullable=False)
    catalogue_checksum: Mapped[str] = mapped_column(String, nullable=False)

    # Version of the importer code that ran this import — same
    # incompatible-fingerprint-versioning convention as
    # ImportManifest.importer_version above.
    importer_version: Mapped[str] = mapped_column(String, nullable=False)

    # The operator's own typed second acknowledgement (see
    # check_apply_confirmation) — not a secret or credential, just a
    # repeat of already-public values, kept here so this row alone shows
    # the operator actively confirmed rather than merely that the values
    # happened to match.
    operator_confirmed_dataset_version: Mapped[str] = mapped_column(String, nullable=False)
    operator_confirmed_workbook_checksum: Mapped[str] = mapped_column(String, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


# --- canonical foods (docs/plans/canonical-foods-plan.md, sections 3.1-3.5) ---
#
# A curated layer *over* the FDC catalogue: one canonical food per concept
# and preparation state ("chickpeas, tinned, drained"), pointing at existing
# `foods` rows. Nothing here alters `foods`, so the catalogue checksum is
# unchanged; diary, recipe and plan rows keep storing a concrete food_id.
# Canonical tables are never consulted for phytate (plan 1.5 #2).
#
# The data comes only from the reviewed CSV
# (app/canonical_foods/canonical_foods_en_gb.csv) via app.canonical_foods
# .loader. The CHECK vocabularies below are repeated, literally, in the
# migration that created them; change both together.

CANONICAL_PREPARATION_STATES = (
    "unspecified", "raw", "dry", "soaked", "sprouted", "cooked_boiled", "canned_drained",
    "canned_with_liquid", "frozen", "roasted", "fried", "dehydrated",
)
CANONICAL_ALIAS_LOCALES = ("en-GB", "en-US", "*")
CANONICAL_ALIAS_RELATIONSHIPS = ("exact", "regional_equivalent", "close_analogue", "category_proxy")


def _in_list(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class CanonicalFood(Base):
    """One concept in one preparation state. `preparation_state` is
    `unspecified` for concepts where preparation does not apply (cheddar,
    jam); it is never `unknown`."""

    __tablename__ = "canonical_foods"
    __table_args__ = (
        CheckConstraint(_in_list("preparation_state", CANONICAL_PREPARATION_STATES),
                        name="ck_canonical_food_preparation_state"),
        CheckConstraint("status IN ('active', 'retired')", name="ck_canonical_food_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # "chickpeas.canned_drained": always f"{concept}.{preparation_state}"
    key: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    concept: Mapped[str] = mapped_column(String, nullable=False, index=True)
    preparation_state: Mapped[str] = mapped_column(String, nullable=False)
    display_name_en_gb: Mapped[str] = mapped_column(String, nullable=False)
    display_name_en_us: Mapped[str | None] = mapped_column(String, nullable=True)
    # the concrete row logged when this canonical is chosen (an SR Legacy or
    # Foundation anchor in PR 4; a branded medoid only once PR 5 exists)
    default_food_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("foods.id"), nullable=True)
    status: Mapped[str] = mapped_column(String, nullable=False, default="active")
    # where the decision lives: "<csv file name>#<canonical key>"
    review_ref: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class CanonicalAlias(Base):
    """A search term for a canonical food in one locale ('*' = any)."""

    __tablename__ = "canonical_aliases"
    __table_args__ = (
        UniqueConstraint("locale", "alias", "canonical_food_id", name="uq_canonical_alias_locale_alias_food"),
        CheckConstraint(_in_list("locale", CANONICAL_ALIAS_LOCALES), name="ck_canonical_alias_locale"),
        CheckConstraint(_in_list("relationship", CANONICAL_ALIAS_RELATIONSHIPS),
                        name="ck_canonical_alias_relationship"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    canonical_food_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("canonical_foods.id", ondelete="CASCADE"), nullable=False, index=True
    )
    alias: Mapped[str] = mapped_column(String, nullable=False)
    locale: Mapped[str] = mapped_column(String, nullable=False)
    relationship: Mapped[str] = mapped_column(String, nullable=False)
    # shown to the user wherever this alias resolves the canonical, e.g.
    # "approx. UK semi-skimmed" (plan 3.2); required for close_analogue and
    # category_proxy. Not in the plan's 3.1 sketch, which predates 3.2.
    display_note: Mapped[str | None] = mapped_column(String, nullable=True)


Index("ix_canonical_aliases_lower_alias", func.lower(CanonicalAlias.alias))


class CanonicalMember(Base):
    """A concrete `foods` row belonging to a canonical food. Invariant
    (plan 3.1, checked by the loader): an anchor or member has the same
    classified preparation state as its canonical food."""

    __tablename__ = "canonical_members"
    __table_args__ = (
        UniqueConstraint("canonical_food_id", "food_id", name="uq_canonical_member_food"),
        CheckConstraint("confidence IN ('high', 'medium', 'low')", name="ck_canonical_member_confidence"),
        CheckConstraint("role IN ('anchor', 'member', 'excluded')", name="ck_canonical_member_role"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    canonical_food_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("canonical_foods.id", ondelete="CASCADE"), nullable=False
    )
    food_id: Mapped[int] = mapped_column(Integer, ForeignKey("foods.id"), nullable=False, index=True)
    match_method: Mapped[str] = mapped_column(String, nullable=False)  # "reviewed" | "rule:<name>"
    confidence: Mapped[str] = mapped_column(String, nullable=False)  # not a model score
    role: Mapped[str] = mapped_column(String, nullable=False)


class CanonicalTypicalValue(Base):
    """Derived "typical" nutrient values for a canonical food with no
    anchor (plan 3.2). Created empty here; filled only by PR 5."""

    __tablename__ = "canonical_typical_values"

    canonical_food_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("canonical_foods.id", ondelete="CASCADE"), primary_key=True
    )
    nutrient_key: Mapped[str] = mapped_column(String, primary_key=True)
    median: Mapped[float] = mapped_column(Float, nullable=False)
    p25: Mapped[float | None] = mapped_column(Float, nullable=True)
    p75: Mapped[float | None] = mapped_column(Float, nullable=True)
    n_members: Mapped[int] = mapped_column(Integer, nullable=False)
    computed_from_catalogue_checksum: Mapped[str] = mapped_column(String, nullable=False)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
