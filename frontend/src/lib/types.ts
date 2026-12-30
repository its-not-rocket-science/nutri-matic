export interface AminoAcidProfile {
	histidine: number;
	isoleucine: number;
	leucine: number;
	lysine: number;
	met_cys: number;
	phe_tyr: number;
	threonine: number;
	tryptophan: number;
	valine: number;
}

/** Display-only — never "excluded" (those are dropped before display, not
 * badged). Only present on search/discovery results for a signed-in user
 * with dietary constraints; absent (null) elsewhere. See dietary_filter.py. */
export interface DietaryStatus {
	status: 'avoid' | 'unknown';
	confidence: 'high' | 'low';
	reasons: string[];
}

export interface Food {
	id: number;
	name: string;
	protein_g_per_100g: number;
	amino_acids: AminoAcidProfile;
	digestibility_diaas: AminoAcidProfile | null;
	digestibility_pdcaas: number | null;
	gtin_upc: string | null;
	dietary_status?: DietaryStatus | null;
	// name-search results only (GET /api/foods/search-by-name): preparation
	// state read from the food name, its label ("Dry", "Tinned, drained",
	// "Preparation not stated"), and the note/relationship of a regional
	// synonym the result was reached through ("approx. UK semi-skimmed").
	preparation_state?: string | null;
	preparation_label?: string | null;
	search_relationship?: string | null;
	search_note?: string | null;
	canonical_key?: string | null;
	canonical_name?: string | null;
	canonical_source?: string | null;
}

export interface FoodList {
	items: Food[];
	total: number;
	limit: number;
	offset: number;
	has_more: boolean;
}

export interface FoodCreate {
	name: string;
	protein_g_per_100g: number;
	amino_acids: AminoAcidProfile;
	digestibility_diaas: AminoAcidProfile | null;
	digestibility_pdcaas: number | null;
}

export interface ExcludedIngredient {
	food_id: number;
	name: string;
	protein_g: number;
}

export interface Score {
	method: 'diaas' | 'pdcaas';
	pattern_used: string;
	score: number;
	limiting_amino_acid: string;
	per_aa_ratios: Record<string, number>;
	digestibility_source: 'measured' | 'estimated' | null;
	methodology_version: string;
	// coverage_fraction < 1.0 / is_partial true means this score was
	// computed from only the ingredients with complete amino acid +
	// digestibility data -- see backend aggregation.py's
	// compute_protein_quality_with_coverage.
	coverage_fraction: number;
	is_partial: boolean;
	excluded_ingredients: ExcludedIngredient[];
}

export interface ComplementSuggestion {
	food_id: number;
	food_name: string;
	combined_score: number;
	score_improvement: number;
}

export interface Complement {
	original_score: number;
	limiting_amino_acid: string;
	suggestions: ComplementSuggestion[];
	methodology_version: string;
}

export interface NutrientProvenance {
	key: string;
	name: string;
	fdc_nutrient_nbr: string;
	amount_per_100g: number;
	drv_source: string | null;
	drv_confidence: string | null;
	/** set when this raw value is thousands of times its own DRV — almost
	 *  certainly a source data error, not a real property of the food */
	implausible_reason: string | null;
}

export interface FoodProvenance {
	food_id: number;
	food_name: string;
	fdc_id: number | null;
	data_type: string | null;
	dataset_label: string | null;
	gtin_upc: string | null;
	digestibility_diaas_source: string | null;
	digestibility_pdcaas_source: string | null;
	nutrients: NutrientProvenance[];
}

/** One usable phytate observation for a food — see backend
 * app.phytate_selection.SelectedObservation. `is_estimate` is true
 * whenever match_relationship isn't a source-verified identity match
 * (in practice always true today), so the UI can label every value as a
 * category/analogue estimate rather than imply precision it doesn't have. */
export interface PhytateObservation {
	compound_fraction: string;
	family: string;
	value: number;
	unit: string;
	basis: string;
	value_qualifier: string;
	source_dataset_name: string;
	source_dataset_citation: string;
	analytical_method: string | null;
	match_relationship: string;
	match_confidence: number | null;
	is_estimate: boolean;
	preparation_compatible: boolean | null;
	explanation: string;
}

export interface Phytate {
	food_id: number;
	status: 'no_data' | 'insufficient_data' | 'selected';
	coverage: string;
	explanation: string;
	methodology_version: string;
	observations: PhytateObservation[];
	truncated: boolean;
}

export interface NutrientAmount {
	key: string;
	name: string;
	unit: string;
	/** per 100g for a food, per serving for a recipe, per day for a diary summary */
	amount: number;
	adult_drv: number | null;
	percent_drv: number | null;
	/** provenance of adult_drv, e.g. "UK RNI; pregnancy increment confirmed live" */
	drv_source: string | null;
	/** "live_confirmed" | "secondary_source" | "personalized_calculation" | null */
	drv_confidence: string | null;
	drv_methodology_version: string;
	/** set when `amount` is thousands of times its own DRV — almost certainly
	 *  a source data error; excluded from totals/suggestions upstream, shown
	 *  here purely for transparency */
	implausible_reason: string | null;
	/** true only for the "energy" row when adult_drv reflects a weight-loss
	 *  goal's calorie deficit rather than plain maintenance EER */
	goal_adjusted?: boolean;
	/** fraction (0-1) of the underlying amount that had known, plausible
	 *  data for this nutrient — 1.0 for a single food, lower for an
	 *  aggregated total (diary day, recipe, trend bucket) where some
	 *  contributing item didn't report it at all */
	coverage: number;
	/** set instead of trusting a low-coverage percent_drv (which is null
	 *  whenever this is set) — never show 0%/any percentage for a nutrient
	 *  too little of the day's/recipe's mass actually reported */
	insufficient_data_reason: string | null;
}

/** Prompt 5.1 — one of a recipe's most significant nutrient shortfalls,
 * one serving vs. a typical daily target. Built from the same canonical
 * gap-analysis service /api/recommendations/*'s "Improve this recipe"
 * uses (see backend nutrient_gap_analysis.py). */
export interface RecipeNutrientGap {
	key: string;
	name: string;
	unit: string;
	status: 'below_target' | 'near_target';
	consumed_amount: number | null;
	percent_shortfall: number | null;
	absolute_shortfall: number | null;
}

/** Account-level fields only — bio/dietary/goal fields live on Profile
 * (an account can have more than one, see the household-profiles feature). */
export interface User {
	id: number;
	email: string;
	/** ISO 4217 code, or null to use the browser locale's implied currency */
	currency: string | null;
	plan: string;
}

export interface AccountUpdate {
	currency?: string | null;
}

export type ActivityLevel = 'sedentary' | 'light' | 'moderate' | 'active' | 'very_active';

export interface Profile {
	id: number;
	name: string;
	is_account_owner: boolean;
	sex: 'male' | 'female' | null;
	birth_year: number | null;
	activity_level: ActivityLevel | null;
	is_pregnant: boolean;
	is_lactating: boolean;
	weight_kg: number | null;
	height_cm: number | null;
	dietary_pattern: string | null;
	/** onboarding's step-1 pick — null if never set. Mirrors goals[0]
	 * (prompt 2.1); kept for any code still reading the single-value field. */
	goal: string | null;
	/** prompt 2.1: the profile's full active goal set, highest priority first. */
	goals: string[];
}

export interface ProfileCreate {
	name: string;
	sex: 'male' | 'female' | null;
	birth_year: number | null;
	activity_level: ActivityLevel | null;
	is_pregnant: boolean;
	is_lactating: boolean;
	weight_kg: number | null;
	height_cm: number | null;
	dietary_pattern: string | null;
	/** legacy single-goal field — ignored if `goals` is also given */
	goal?: string | null;
	/** preferred field — an ordered list, highest priority first */
	goals?: string[] | null;
}

export interface ProfileUpdate {
	name: string;
	sex: 'male' | 'female' | null;
	birth_year: number | null;
	activity_level: ActivityLevel | null;
	is_pregnant: boolean;
	is_lactating: boolean;
	weight_kg: number | null;
	height_cm: number | null;
	dietary_pattern: string | null;
	goal?: string | null;
	goals?: string[] | null;
}

export type DietaryConstraintCategory = 'allergy' | 'intolerance' | 'religious' | 'medical' | 'preference';
export type DietarySeverity = 'hard_exclude' | 'avoid';

export interface DietaryConstraint {
	id: number;
	category: DietaryConstraintCategory;
	tag: string | null;
	severity: DietarySeverity | null;
	note: string | null;
}

export interface DietaryConstraintCreate {
	category: DietaryConstraintCategory;
	tag: string | null;
	severity: DietarySeverity | null;
	note: string | null;
}

// Explicit, revocable opt-in re-enabling nutrient-gap recommendations for
// a profile with a stored medical dietary constraint (hardening prompt
// 5) — never medical clearance; hard exclusions/upper-limit safeguards
// stay enforced regardless. null (no acknowledgement) means recommendations
// are currently disabled for this profile if it has a medical constraint.
export interface MedicalAcknowledgement {
	id: number;
	profile_id: number;
	policy_version: number;
	acknowledged_at: string;
	revoked_at: string | null;
}

export interface DietaryTag {
	key: string;
	label: string;
}

export interface DietaryPattern {
	key: string;
	label: string;
	excludes: string[];
}

// prompt 3.1 — a curated shortcut onto the same DietaryConstraint
// mechanism an allergy/intolerance entry already uses (see backend
// dietary_tags.CONDITIONS' docstring).
export interface Condition {
	key: string;
	label: string;
	maps_to_tag: string | null;
	default_severity: DietarySeverity | null;
}

export interface DietaryVocabulary {
	allergen_tags: DietaryTag[];
	religious_requirements: DietaryPattern[];
	dietary_patterns: DietaryPattern[];
	conditions: Condition[];
}

export interface WeightLog {
	id: number;
	log_date: string;
	weight_kg: number;
}

export interface WeightLogCreate {
	log_date: string;
	weight_kg: number;
}

export interface TokenResponse {
	access_token: string;
	token_type: string;
}

// only present for a stock-recipe ingredient imported via stock_recipes/
// — null for an ordinary user-added ingredient. See prompt section 8.
export interface RecipeIngredientProvenance {
	match_method: string | null;
	match_confidence: number | null;
	match_relationship: string | null;
	match_rationale: string | null;
	match_preferred_fdc_id: number | null;
	match_preferred_food_id: number | null;
	match_used_fallback: boolean | null;
	match_validation_warning: string | null;
}

export interface RecipeIngredient {
	id: number;
	food_id: number;
	food_name: string;
	quantity_g: number;
	provenance: RecipeIngredientProvenance | null;
}

export interface Recipe {
	id: number;
	name: string;
	servings: number;
	ingredients: RecipeIngredient[];
	is_owner: boolean;
	is_public: boolean;
	average_rating: number | null;
	rating_count: number;
	tags: string[];
	dietary_status?: DietaryStatus | null;
	source_url: string | null;
	method: string | null;
	is_stock: boolean;
	source_name: string | null;
	match_coverage_lines: number | null;
	match_coverage_mass: number | null;
	unresolved_ingredients: string[];
	// set only for a stock recipe whose ingredient list was deliberately
	// adapted/composited for nutritional-analysis purposes rather than
	// transcribed as a specific real-world dish — see the provenance
	// note built in recipes/[id]/+page.svelte.
	educational_note: string | null;
}

// Public-launch hardening prompt 7: what the stock-recipe catalogue
// listing actually renders per row — deliberately narrower than Recipe,
// matching backend/app/schemas.py's RecipeSummaryOut. No ingredients/
// tags/owner details: the catalogue page never shows them, and loading
// them per recipe was the entire cost problem this pagination fixes.
export interface RecipeSummary {
	id: number;
	name: string;
	servings: number;
	average_rating: number | null;
	rating_count: number;
	is_stock: boolean;
}

// GET /api/recipes/search-by-name result row — same shape as RecipeSummary
// plus is_owner/is_shared, so the recipe-picker search box (meal-plan,
// diary) can label where a match came from. See backend/app/schemas.py's
// RecipeSearchResultOut.
export interface RecipeSearchResult {
	id: number;
	name: string;
	servings: number;
	average_rating: number | null;
	rating_count: number;
	is_stock: boolean;
	is_owner: boolean;
	is_shared: boolean;
}

export interface PaginatedRecipes {
	items: RecipeSummary[];
	total: number;
	limit: number;
	offset: number;
}

export interface RecipeCreate {
	name: string;
	servings: number;
	ingredients: { food_id: number; quantity_g: number }[];
	source_url?: string | null;
	method?: string | null;
}

export interface RecipeUpdate {
	name?: string;
	servings?: number;
	source_url?: string | null;
	method?: string | null;
}

export interface RecipeShare {
	id: number;
	email: string;
	created_at: string;
}

export interface RecipeRatingSummary {
	average: number | null;
	count: number;
	my_rating: number | null;
}

export interface RecipeComment {
	id: number;
	body: string;
	created_at: string;
	is_own: boolean;
}

export interface Collection {
	id: number;
	name: string;
	recipe_count: number;
	is_owner: boolean;
	is_public: boolean;
	is_stock: boolean;
}

export interface CollectionDetail {
	id: number;
	name: string;
	is_owner: boolean;
	is_public: boolean;
	is_stock: boolean;
	recipes: Recipe[];
}

export type BuiltinMeal = 'breakfast' | 'lunch' | 'dinner' | 'snack';
/** A built-in meal key, or one of the account's custom meals ("custom-<id>"). */
export type Meal = BuiltinMeal | `custom-${number}`;

/** GET /api/meal-categories: every meal on the account, in display order. */
export interface MealCategory {
	key: Meal;
	name: string;
	/** the built-in meal this one behaves like for suggestions */
	base_meal: BuiltinMeal;
	builtin: boolean;
	id: number | null;
}

export interface DiaryEntry {
	id: number;
	entry_date: string;
	meal: Meal;
	food_id: number | null;
	food_name: string | null;
	quantity_g: number | null;
	recipe_id: number | null;
	recipe_name: string | null;
	quantity_servings: number | null;
	updated_at: string;
	version: number;
}

/** PATCH /api/diary/{id}: amount and/or meal; `expected_version` is the
 * entry's `version` as last loaded (a mismatch is a 409). */
export interface DiaryEntryUpdate {
	expected_version: number;
	meal?: Meal;
	quantity_g?: number;
	quantity_servings?: number;
}

/** One "Find in diary" match, with the last day it was logged. */
export interface DiaryFindResult {
	kind: 'food' | 'recipe';
	food_id: number | null;
	recipe_id: number | null;
	name: string;
	last_logged: string;
	times_logged: number;
}

export interface DiaryEntryCreate {
	entry_date: string;
	meal: Meal;
	food_id?: number | null;
	quantity_g?: number | null;
	recipe_id?: number | null;
	quantity_servings?: number | null;
}

export interface MealIronBioavailability {
	meal: Meal;
	heme_iron_mg: number;
	non_heme_iron_mg: number;
	vitamin_c_mg: number;
	absorbed_heme_mg: number;
	absorbed_non_heme_mg: number;
	absorbed_total_mg: number;
	non_heme_absorption_tier: 'baseline' | 'enhanced';
	iron_split_source: 'measured' | 'estimated';
}

export interface CalciumPhosphorus {
	calcium_mg: number;
	phosphorus_mg: number;
	ratio: number;
	guidance: string;
}

export interface QuickAddItem {
	food_id: number | null;
	food_name: string | null;
	recipe_id: number | null;
	recipe_name: string | null;
	quantity_g: number | null;
	quantity_servings: number | null;
	last_logged: string;
	log_count: number;
}

export interface QuickAdd {
	recent: QuickAddItem[];
	frequent: QuickAddItem[];
}

export interface SodiumPotassium {
	sodium_mg: number;
	potassium_mg: number;
	ratio: number | null;
	guidance: string;
}

export interface MealProteinDistribution {
	meal: Meal;
	protein_g: number;
	leucine_g: number;
	leucine_threshold_g: number;
	meets_leucine_threshold: boolean;
}

export interface AbsorbedProtein {
	total_protein_g: number;
	/** null if that method's digestibility data is incomplete for the day's mix */
	diaas_absorbed_g: number | null;
	pdcaas_absorbed_g: number | null;
	/** null if the profile is incomplete (weight, birth year, activity level) */
	target_g: number | null;
	diaas_percent_drv: number | null;
	pdcaas_percent_drv: number | null;
	/** < 1.0 means diaas/pdcaas_absorbed_g came from only the ingredients with
	 * complete data for that method; null whenever the corresponding
	 * *_absorbed_g is itself null */
	diaas_coverage_fraction: number | null;
	pdcaas_coverage_fraction: number | null;
}

export interface RobustnessMetric {
	baseline: number | null;
	median: number | null;
	p10: number | null;
	p90: number | null;
	cv: number | null;
	threshold: number | null;
	prob_above_threshold: number | null;
	top_influential: { ingredient: string; impact: number }[];
	optional_sensitivity: number | null;
	unmatched_uncertainty_note: string | null;
	display_rating: number | null;
	explanation: string;
	not_calculated_reason: string | null;
	/** only meaningful for protein_quality_diaas/pdcaas and
	 * absorbed_protein_diaas/pdcaas -- null/empty for every other metric */
	coverage_fraction: number | null;
	excluded_foods: { food_id: number; name: string; protein_g: number }[];
}

/** A stock recipe's nutritional-robustness analysis — how stable its
 * calculated nutrition is under plausible ingredient-quantity variation.
 * NOT a health score or a suitability judgement — see docs/stock-recipes.md. */
export interface Robustness {
	model_version: string;
	computed_at: string;
	simulation_count: number;
	random_seed: number;
	metrics: Record<string, RobustnessMetric>;
	overall_rating: number | null;
	overall_explanation: string;
}

export interface DiarySummary {
	entries: DiaryEntry[];
	nutrients: NutrientAmount[];
	iron_bioavailability: MealIronBioavailability[];
	calcium_phosphorus: CalciumPhosphorus | null;
	sodium_potassium: SodiumPotassium | null;
	protein_distribution: MealProteinDistribution[];
	absorbed_protein: AbsorbedProtein | null;
}

export interface DiarySnapshot {
	entry_date: string;
	drv_methodology_version: string;
	scoring_methodology_version: string;
	created_at: string;
	summary: DiarySummary;
}

export interface DiaryMealTemplateItem {
	food_id: number | null;
	food_name: string | null;
	quantity_g: number | null;
	recipe_id: number | null;
	recipe_name: string | null;
	quantity_servings: number | null;
}

export interface DiaryMealTemplate {
	id: number;
	name: string;
	item_count: number;
}

export interface DiaryMealTemplateDetail {
	id: number;
	name: string;
	items: DiaryMealTemplateItem[];
}

export interface MealPlanEntry {
	id: number;
	plan_date: string;
	meal: Meal;
	food_id: number | null;
	food_name: string | null;
	quantity_g: number | null;
	recipe_id: number | null;
	recipe_name: string | null;
	quantity_servings: number | null;
	updated_at: string;
	version: number;
}

export interface MealPlanEntryCreate {
	plan_date: string;
	meal: Meal;
	food_id?: number | null;
	quantity_g?: number | null;
	recipe_id?: number | null;
	quantity_servings?: number | null;
}

export interface MealPlanTemplateEntry {
	day_offset: number;
	meal: Meal;
	food_id: number | null;
	food_name: string | null;
	quantity_g: number | null;
	recipe_id: number | null;
	recipe_name: string | null;
	quantity_servings: number | null;
}

export interface MealPlanTemplate {
	id: number;
	name: string;
	entry_count: number;
}

export interface MealPlanTemplateDetail {
	id: number;
	name: string;
	entries: MealPlanTemplateEntry[];
}

export interface ShoppingListItem {
	food_id: number;
	food_name: string;
	quantity_g: number;
	price_per_100g: number | null;
	estimated_cost: number | null;
}

export interface ShoppingList {
	items: ShoppingListItem[];
	total_cost: number;
	items_missing_price: number;
}

export interface FoodPrice {
	id: number;
	food_id: number;
	food_name: string;
	package_price: number;
	package_quantity_g: number;
	price_per_100g: number;
}

export interface FoodPriceCreate {
	package_price: number;
	package_quantity_g: number;
}

export type TrendGroupBy = 'week' | 'month';

export interface TrendNutrient {
	key: string;
	name: string;
	unit: string;
	avg_amount: number;
	adult_drv: number | null;
	avg_percent_drv: number | null;
	drv_source: string | null;
	drv_confidence: string | null;
	drv_methodology_version: string;
	goal_adjusted?: boolean;
	coverage: number;
	insufficient_data_reason: string | null;
}

export interface TrendBucket {
	bucket_start: string;
	bucket_end: string;
	logged_days: number;
	nutrients: TrendNutrient[];
}

export interface DiaryTrends {
	group_by: TrendGroupBy;
	buckets: TrendBucket[];
}

export interface FoodNutrientRank {
	food_id: number;
	food_name: string;
	amount_per_100g: number;
}

export interface GapSuggestion {
	// all four null together only when disabled_reason is set (prompt 3.2
	// — an unacknowledged medical dietary constraint disables this the
	// same way it already disables /api/recommendations/*)
	nutrient_key: string | null;
	nutrient_name: string | null;
	unit: string | null;
	percent_drv: number | null;
	foods: FoodNutrientRank[];
	disabled_reason: string | null;
	disabled_reason_code: string | null;
}

export interface OptimizationSuggestion {
	action: 'add' | 'swap' | 'add_recipe';
	/** null for "add_recipe" — recipe_id/quantity_servings are set instead */
	food_id: number | null;
	food_name: string;
	quantity_g: number | null;
	replaces_food_id: number | null;
	replaces_food_name: string | null;
	before_percent_drv: number;
	after_percent_drv: number;
	improvement: number;
	calories_added: number;
	improvement_per_100kcal: number | null;
	/** null when no price is on file for the food(s) involved — never fabricated */
	estimated_cost: number | null;
	rationale: string;
	recipe_id: number | null;
	quantity_servings: number | null;
}

export interface MealOptimization {
	meal: Meal;
	// null together only when disabled_reason is set (prompt 3.2)
	target_nutrient_key: string | null;
	target_nutrient_name: string | null;
	suggestions: OptimizationSuggestion[];
	disabled_reason: string | null;
	disabled_reason_code: string | null;
}

export interface PlanOptimization {
	start_date: string;
	end_date: string;
	// null together only when disabled_reason is set (prompt 3.2)
	target_nutrient_key: string | null;
	target_nutrient_name: string | null;
	suggestions: OptimizationSuggestion[];
	disabled_reason: string | null;
	disabled_reason_code: string | null;
}

// --- nutrient-gap recommendations (prompts 6-10) ------------------------
// `remaining_shortfalls`/`new_warnings` are nutrient keys, not diagnoses —
// see docs/nutrient-gap-recommendations.md: the feature never claims a
// "deficiency", only below/near/within/above-preferred/above-upper-limit
// against the app's own target.

// Every term recommendation_scoring.score_candidate calculates
// (hardening prompt 3) — `total` matches the suggestion's own `score`
// field (kept for backwards compatibility). Benefits are positive;
// penalties are also positive magnitudes (named `..._penalty`,
// subtracted from `total`) — never a sign to interpret. Not rounded —
// round only for display.
export interface ScoreBreakdown {
	weighted_gap_reduction: number;
	multi_nutrient_bonus: number;
	protein_quality_benefit: number;
	dietary_fit: number;
	practicality: number;
	upper_limit_penalty: number;
	above_preferred_penalty: number;
	energy_overshoot_penalty: number;
	uncertainty_penalty: number;
	implausible_serving_penalty: number;
	// positive (low-carbon bonus), negative (high/very_high penalty), or
	// exactly 0 (medium tier, no tier data, or reduce_carbon_footprint
	// wasn't an active goal for this suggestion)
	carbon_footprint_adjustment: number;
	// Operational-hardening prompt 3: classification metadata alongside
	// the two approximate/opt-in adjustment terms above — never show the
	// adjustment number alone without these, see recommendationSafety.ts's
	// carbonTierLabel/glycaemicTierLabel for the honest, no-false-
	// precision copy these drive. All fields in a pair (carbon_tier/
	// carbon_confidence/carbon_provenance, or the four glycaemic ones) are
	// `null` together whenever there's no real classification to report —
	// a `null` tier never means "measured as zero", only "no signal".
	carbon_tier: 'very_high' | 'high' | 'medium' | 'low' | null;
	carbon_confidence: 'low' | null;
	carbon_provenance: 'name_match' | 'dominant_ingredient_proxy' | null;
	// Which version of the carbon-tiering keyword ruleset produced
	// carbon_tier — independent of model_version (a ruleset edit doesn't
	// change the scoring formula, and vice versa), so this is the only
	// way to tell a previously-seen classification apart from one under
	// a different ruleset. null whenever carbon_tier is null.
	carbon_classification_version: number | null;
	// positive (low-GI bonus), negative (high-GI penalty), or exactly 0
	// (medium tier, no tier data — including the deliberately-untiered
	// bread/rice/potato/banana staples, see the backend's
	// glycaemic_load.py — or blood_sugar_stability wasn't active)
	glycaemic_load_adjustment: number;
	glycaemic_tier: 'high' | 'medium' | 'low' | null;
	glycaemic_confidence: 'low' | null;
	glycaemic_provenance: 'name_match' | 'dominant_ingredient_proxy' | null;
	// "category_match" (a real, researched whole-food GI category) or
	// "negligible_carbohydrate" (GI doesn't meaningfully apply — meat,
	// fish, eggs, cheese, nuts) — never conflated. A food described as
	// negligible-carbohydrate must never be shown as having a measured
	// "low GI".
	glycaemic_basis: 'category_match' | 'negligible_carbohydrate' | null;
	// carbon_classification_version's exact counterpart for the
	// glycaemic-tiering ruleset.
	glycaemic_classification_version: number | null;
	total: number;
	model_version: number;
}

export interface IngredientSuggestion {
	food_id: number;
	food_name: string;
	quantity_g: number;
	candidate_kind: string;
	score: number;
	score_breakdown: ScoreBreakdown;
	nutrients_improved: string[];
	remaining_shortfalls: string[];
	new_warnings: string[];
	extra_energy_kcal: number;
	data_coverage: number;
	// hardening prompt 4 — food-data provenance
	fdc_id: number | null;
	data_type: string | null;
	candidate_source: string;
	explanation: string;
}

// One recommendation_provenance.RecipeQualitySummary (hardening prompt
// 4) — a recipe's aggregate ingredient-mapping quality, reused from
// persisted provenance only (matching is never re-run). `null` fields
// mean "not applicable" (a plain user-built recipe has no ingredient-
// mapping system involved at all), not zero.
export interface RecipeQualitySummary {
	ingredient_count: number;
	unmapped_count: number;
	exact_or_regional_count: number;
	analogue_count: number;
	proxy_or_reviewed_count: number;
	fuzzy_unclassified_count: number;
	proportion_exact_or_regional: number | null;
	proportion_analogue: number | null;
	proportion_proxy_or_reviewed: number | null;
	min_mapping_confidence: number | null;
	weighted_mapping_confidence: number | null;
	fallback_resolution_count: number;
	unresolved_or_low_confidence_count: number;
	nutrient_coverage: number | null;
}

export interface IngredientSuggestions {
	suggestions: IngredientSuggestion[];
	// SafetyWarningCode values (recommendation_safety.py) — standing
	// caveats that apply regardless of what suggestions came back.
	warnings: string[];
	// set (with suggestions always empty) when the recommendation engine
	// is disabled outright for this profile — e.g. a child profile.
	disabled_reason: string | null;
	disabled_reason_code: string | null;
	// set only when suggestions is empty and the engine wasn't disabled
	// outright (disabled_reason_code covers that separate case) — see
	// recommendationSafety.ts's noSuggestionReasonMessage.
	no_suggestion_reason_code: string | null;
}

export interface RecipeSuggestion {
	recipe_id: number;
	recipe_name: string;
	suggested_servings: number;
	energy_added_kcal: number;
	protein_added_g: number;
	score: number;
	score_breakdown: ScoreBreakdown;
	nutrients_improved: string[];
	remaining_shortfalls: string[];
	new_warnings: string[];
	is_stock: boolean;
	source_name: string | null;
	match_coverage_lines: number | null;
	robustness_rating: number | null;
	robustness_model_version: string | null;
	quality_summary: RecipeQualitySummary;
	robustness_note: string | null;
	explanation: string;
}

export interface RecipeSuggestions {
	suggestions: RecipeSuggestion[];
	warnings: string[];
	disabled_reason: string | null;
	disabled_reason_code: string | null;
}

export interface SubstitutionSuggestion {
	current_recipe_id: number;
	current_recipe_name: string;
	current_servings: number;
	current_entry_version: number;
	replacement_recipe_id: number;
	replacement_recipe_name: string;
	replacement_servings: number;
	energy_difference_kcal: number;
	protein_difference_g: number;
	fiber_difference_g: number;
	saturated_fat_difference_g: number;
	sodium_difference_mg: number;
	key_nutrient_differences: Record<string, number>;
	protein_quality_before: number | null;
	protein_quality_after: number | null;
	score: number;
	score_breakdown: ScoreBreakdown;
	remaining_shortfalls: string[];
	new_warnings: string[];
	is_stock: boolean;
	match_coverage_lines: number | null;
	robustness_rating: number | null;
	robustness_model_version: string | null;
	quality_summary: RecipeQualitySummary;
	provenance_note: string | null;
	explanation: string;
}

export interface SubstitutionSuggestions {
	current_recipe_id: number;
	current_recipe_name: string;
	current_entry_version: number | null;
	suggestions: SubstitutionSuggestion[];
	warnings: string[];
	disabled_reason: string | null;
	disabled_reason_code: string | null;
}

export interface SubstitutionApplyResult {
	entry_id: number;
	source: 'diary' | 'meal_plan';
	recipe_id: number;
	recipe_name: string;
	quantity_servings: number;
}

export type FilterOp = 'gte' | 'lte' | 'eq';

export interface FilterKey {
	key: string;
	label: string;
	unit: string | null;
}

export interface NutrientSource {
	kind: 'food' | 'recipe';
	food_id: number | null;
	recipe_id: number | null;
	name: string;
	amount: number;
	unit: string;
	per: '100g' | 'serving';
	dietary_status?: DietaryStatus | null;
}

export interface NutrientSources {
	foods: NutrientSource[];
	recipes: NutrientSource[];
}

export interface NutrientFilterInput {
	key: string;
	op: FilterOp;
	value: number;
}

export interface SearchRequest {
	filters: NutrientFilterInput[];
	limit?: number;
}

export interface FilterKeysResponse {
	food: FilterKey[];
	recipe: FilterKey[];
}

export type FilterScope = 'food' | 'recipe';

export interface SavedFilterPreset {
	id: number;
	name: string;
	scope: FilterScope;
	filters: NutrientFilterInput[];
}

export interface SavedFilterPresetCreate {
	name: string;
	scope: FilterScope;
	filters: NutrientFilterInput[];
}

export type ClinicianLinkStatus = 'pending' | 'active' | 'revoked';

export interface ClinicianLink {
	id: number;
	clinician_email: string;
	client_email: string;
	/** set once the link is active (and on the client's own view); null
	 * for the clinician until the client accepts */
	client_user_id: number | null;
	status: ClinicianLinkStatus;
	created_at: string;
	responded_at: string | null;
}

/** What the public /invite/[token] landing page shows before the
 * recipient has an account — no auth required to fetch this. */
export interface ClinicianInvitePreview {
	clinician_email: string;
	invite_email: string;
	message: string;
}

export interface ClinicianNote {
	id: number;
	note_text: string;
	created_at: string;
}

export interface ClinicianClientSummary {
	client_email: string;
	day: DiarySummary;
}

export const AMINO_ACID_LABELS: Record<keyof AminoAcidProfile, string> = {
	histidine: 'Histidine',
	isoleucine: 'Isoleucine',
	leucine: 'Leucine',
	lysine: 'Lysine',
	met_cys: 'Methionine + Cysteine',
	phe_tyr: 'Phenylalanine + Tyrosine',
	threonine: 'Threonine',
	tryptophan: 'Tryptophan',
	valine: 'Valine'
};

/** GET /api/evidence-notes (routers/evidence.py). Published notes only. */
export type EvidenceTier = 'established' | 'emerging' | 'speculative';

export interface EvidenceNoteSummary {
	slug: string;
	title: string;
	claim_statement: string;
	tier: EvidenceTier;
	specialist_reviewed: boolean;
	/** Past its next_review_date (plan 4.3). */
	review_overdue: boolean;
	/** A re-review is under way (plan 4.3). */
	under_review: boolean;
}

/** GET /api/evidence-notes/{slug} for a withdrawn note (plan 4.3): only
 * what it was, when and why it went; none of its content. */
export interface WithdrawnEvidenceNote {
	status: 'withdrawn';
	/** Bumps when a tier, verdict or status readers see changes. */
	evidence_notes_version: string;
	slug: string;
	title: string;
	withdrawn_on: string;
	withdrawn_reason: string;
}

export interface EvidenceNote extends EvidenceNoteSummary {
	status: 'published';
	/** Bumps when a tier, verdict or status readers see changes. */
	evidence_notes_version: string;
	verdict_plain: string;
	evidence_breakdown: { design: string; certainty: string; finding: string }[];
	agreement: string;
	known: string[];
	not_known: string[];
	populations: string[];
	cost_level: 'low' | 'moderate' | 'higher';
	cost_reason: string;
	sources: { type: string; citation: string; url: string; accessed: string; used_for: string }[];
	further_viewing: { title: string; url: string; creator: string }[];
	body: string;
	reviewer: string;
	review_date: string | null;
	next_review_date: string;
	under_review_since: string | null;
	under_review_reason: string | null;
	/** Date of the latest substantive change, from the changelog. */
	updated_on: string | null;
	specialist_reviewer_name: string | null;
	specialist_reviewer_credential: string | null;
	changelog: { date: string; change: string; substantive: boolean }[];
	/** Where "Report a problem with this note" goes; null hides the link. */
	corrections_email: string | null;
	/** The reply time the owner commits to, in working days, if set. */
	corrections_response_days: number | null;
}

/** GET /api/evidence-notes/policy: the corrections details for the policy
 * page, from the same settings as each note's. 404 while notes are off. */
export interface EvidencePolicy {
	evidence_notes_version: string;
	corrections_email: string | null;
	corrections_response_days: number | null;
}
