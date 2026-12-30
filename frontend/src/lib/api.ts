import { goto } from '$app/navigation';
import { activeProfile } from './activeProfile.svelte';
import { auth } from './auth.svelte';
import type {
	AbsorbedProtein,
	AccountUpdate,
	BuiltinMeal,
	ClinicianClientSummary,
	ClinicianInvitePreview,
	ClinicianLink,
	ClinicianNote,
	Collection,
	CollectionDetail,
	Complement,
	DiaryEntry,
	DiaryEntryCreate,
	DiaryEntryUpdate,
	DiaryFindResult,
	DiaryMealTemplate,
	DiaryMealTemplateDetail,
	DiarySnapshot,
	DiarySummary,
	DiaryTrends,
	DietaryConstraint,
	DietaryConstraintCreate,
	DietaryVocabulary,
	EvidenceNote,
	EvidenceNoteSummary,
	EvidencePolicy,
	WithdrawnEvidenceNote,
	FilterKeysResponse,
	FilterScope,
	Food,
	FoodCreate,
	FoodList,
	FoodPrice,
	FoodPriceCreate,
	FoodProvenance,
	GapSuggestion,
	IngredientSuggestions,
	Meal,
	MealCategory,
	MealOptimization,
	MedicalAcknowledgement,
	MealPlanEntry,
	MealPlanEntryCreate,
	MealPlanTemplate,
	MealPlanTemplateDetail,
	NutrientAmount,
	NutrientSources,
	OptimizationSuggestion,
	PaginatedRecipes,
	Phytate,
	PlanOptimization,
	Profile,
	ProfileCreate,
	ProfileUpdate,
	QuickAdd,
	Recipe,
	RecipeComment,
	RecipeCreate,
	RecipeNutrientGap,
	RecipeRatingSummary,
	RecipeSearchResult,
	RecipeShare,
	RecipeSuggestions,
	RecipeUpdate,
	Robustness,
	SavedFilterPreset,
	SavedFilterPresetCreate,
	Score,
	SearchRequest,
	ShoppingList,
	SubstitutionApplyResult,
	SubstitutionSuggestions,
	TokenResponse,
	TrendGroupBy,
	User,
	WeightLog,
	WeightLogCreate
} from './types';

const API_URL = import.meta.env.VITE_API_URL;

// Without this, a request that never gets a response (dead backend, stalled
// proxy, huge unpaginated payload) leaves every "Loading…" screen spinning
// forever instead of surfacing an error — see the pagination fix on
// GET /api/foods for the case that originally exposed this.
const REQUEST_TIMEOUT_MS = 20_000;

/** The request never got an HTTP response (offline, DNS/TLS failure, CORS
 * block, timeout). Distinct from an HTTP error so callers can treat it as
 * "unknown" rather than as a definitive answer — e.g. a failed session
 * check must not log the user out just because the network blipped. */
export class NetworkError extends Error {
	constructor(message: string) {
		super(message);
		this.name = 'NetworkError';
	}
}

/** The server answered with a non-2xx status. `status` lets callers tell a
 * definitive auth failure (401) apart from everything else. */
export class HttpError extends Error {
	constructor(
		message: string,
		readonly status: number
	) {
		super(message);
		this.name = 'HttpError';
	}
}

/** True only when the server definitively rejected the credentials (401).
 * Network errors, timeouts, 5xx and other statuses say nothing reliable about
 * whether the session is still valid, so they must not end it. */
export function isAuthFailure(e: unknown): boolean {
	return e instanceof HttpError && e.status === 401;
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
	const headers: Record<string, string> = { 'Content-Type': 'application/json' };
	if (auth.token) headers['Authorization'] = `Bearer ${auth.token}`;

	const controller = new AbortController();
	const timeout = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);

	let res: Response;
	try {
		res = await fetch(`${API_URL}${path}`, {
			headers,
			signal: controller.signal,
			...options
		});
	} catch (e) {
		if (e instanceof DOMException && e.name === 'AbortError') {
			throw new NetworkError('Request timed out. Please check your connection and try again.');
		}
		throw new NetworkError('Network error. Please check your connection and try again.');
	} finally {
		clearTimeout(timeout);
	}

	if (res.status === 401 && auth.token) {
		// Token expired or invalid (tokens are now 24h-lived, not 7 days — see
		// docs/auth-model-review.md) — clear it and send the user back to log
		// in rather than surfacing a raw "Invalid or expired token" error.
		auth.logout();
		await goto('/login');
		throw new HttpError('Session expired — please log in again.', 401);
	}
	if (!res.ok) {
		const body = await res.json().catch(() => ({}));
		throw new HttpError(body.detail ?? `Request failed: ${res.status}`, res.status);
	}
	if (res.status === 204) return undefined as T;
	return res.json();
}

/** Appends the currently active household profile's id as a query param —
 * every profile-scoped endpoint (diary, weight log, meal plan, templates,
 * presets, dietary constraints) defaults to the account's owner profile
 * server-side when this is omitted, so omitting it before a profile list
 * has ever loaded is still safe, just not switchable yet. */
function withProfile(path: string): string {
	if (activeProfile.id == null) return path;
	const sep = path.includes('?') ? '&' : '?';
	return `${path}${sep}profile_id=${activeProfile.id}`;
}

/** One of three mutually exclusive scopes GET /api/recommendations/* takes
 * — a single day (optionally one meal within it), a multi-day meal-plan
 * range, or a standalone recipe (recipe-detail page's "Improve this
 * recipe") — matching the backend's "give exactly one" validation in
 * routers/recommendations.py. */
export type RecommendationScope =
	| { kind: 'day'; entryDate: string; meal?: Meal; source?: 'diary' | 'meal_plan' }
	| { kind: 'range'; startDate: string; endDate: string }
	| { kind: 'recipe'; recipeId: number; servings?: number };

function scopeParams(scope: RecommendationScope): URLSearchParams {
	const params = new URLSearchParams();
	if (scope.kind === 'day') {
		params.set('entry_date', scope.entryDate);
		if (scope.meal) params.set('meal', scope.meal);
		if (scope.source) params.set('source', scope.source);
	} else if (scope.kind === 'range') {
		params.set('start_date', scope.startDate);
		params.set('end_date', scope.endDate);
		params.set('source', 'meal_plan');
	} else {
		params.set('recipe_id', String(scope.recipeId));
		if (scope.servings != null) params.set('servings', String(scope.servings));
	}
	return params;
}

export interface IngredientSuggestionOptions {
	maxAdditionalEnergy?: number;
	maxSuggestions?: number;
	priorityNutrients?: string[];
}

export interface RecipeSuggestionOptions {
	maxAdditionalEnergy?: number;
	maxSuggestions?: number;
	priorityNutrients?: string[];
	goal?: string;
}

export const api = {
	listFoods: (limit = 10, offset = 0) =>
		request<FoodList>(`/api/foods?limit=${limit}&offset=${offset}`),
	getFood: (id: number) => request<Food>(`/api/foods/${id}`),
	createFood: (food: FoodCreate) =>
		request<Food>('/api/foods', { method: 'POST', body: JSON.stringify(food) }),
	scoreFood: (id: number, method: 'diaas' | 'pdcaas') =>
		request<Score>(`/api/foods/${id}/score?method=${method}`),
	complementFood: (id: number, method: 'diaas' | 'pdcaas') =>
		request<Complement>(`/api/foods/${id}/complement?method=${method}`),
	getFoodByBarcode: (gtinUpc: string) => request<Food>(`/api/foods/barcode/${encodeURIComponent(gtinUpc)}`),
	searchFoodsByName: (q: string, limit = 15) =>
		request<Food[]>(`/api/foods/search-by-name?q=${encodeURIComponent(q)}&limit=${limit}`),
	getNutrients: (id: number) => request<NutrientAmount[]>(`/api/foods/${id}/nutrients`),
	getFoodProvenance: (id: number) => request<FoodProvenance>(`/api/foods/${id}/provenance`),
	getPhytate: (id: number) => request<Phytate>(`/api/foods/${id}/phytate`),
	listEvidenceNotes: () => request<EvidenceNoteSummary[]>('/api/evidence-notes'),
	listEvidenceNotesForFood: (foodId: number) =>
		request<EvidenceNoteSummary[]>(`/api/evidence-notes/for-food/${foodId}`),
	getEvidencePolicy: () => request<EvidencePolicy>('/api/evidence-notes/policy'),
	getEvidenceNote: (slug: string) =>
		request<EvidenceNote | WithdrawnEvidenceNote>(`/api/evidence-notes/${encodeURIComponent(slug)}`),

	register: (email: string, password: string) =>
		request<TokenResponse>('/api/auth/register', { method: 'POST', body: JSON.stringify({ email, password }) }),
	startDemo: () => request<TokenResponse>('/api/auth/demo', { method: 'POST' }),
	login: (email: string, password: string) =>
		request<TokenResponse>('/api/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) }),
	me: () => request<User>('/api/auth/me'),

	getAccount: () => request<User>('/api/account'),
	updateAccount: (body: AccountUpdate) =>
		request<User>('/api/account', { method: 'PUT', body: JSON.stringify(body) }),
	/** Changes the password and ends every other session; the returned
	 * token replaces this session's (see profile page). */
	changePassword: (currentPassword: string, newPassword: string) =>
		request<TokenResponse>('/api/account/password', {
			method: 'POST',
			body: JSON.stringify({ current_password: currentPassword, new_password: newPassword })
		}),
	/** Ends every session except this one; returns this session's new token. */
	signOutOtherSessions: () =>
		request<TokenResponse>('/api/account/sign-out-other-sessions', { method: 'POST' }),
	/** Everything stored about the account, as parsed JSON — the caller
	 * turns it into a file download (see profile page). */
	exportAccount: () => request<Record<string, unknown>>('/api/account/export'),
	/** Permanently deletes the account; the server asks for the password
	 * again. Resolves with no body (204). */
	deleteAccount: (password: string) =>
		request<void>('/api/account/delete', { method: 'POST', body: JSON.stringify({ password }) }),

	listProfiles: () => request<Profile[]>('/api/profiles'),
	createProfile: (profile: ProfileCreate) =>
		request<Profile>('/api/profiles', { method: 'POST', body: JSON.stringify(profile) }),
	getProfile: (id: number) => request<Profile>(`/api/profiles/${id}`),
	updateProfile: (id: number, profile: ProfileUpdate) =>
		request<Profile>(`/api/profiles/${id}`, { method: 'PUT', body: JSON.stringify(profile) }),
	deleteProfile: (id: number) => request<void>(`/api/profiles/${id}`, { method: 'DELETE' }),

	getDietaryVocabulary: () => request<DietaryVocabulary>('/api/profiles/dietary-vocabulary'),
	listDietaryConstraints: (profileId: number) =>
		request<DietaryConstraint[]>(`/api/profiles/${profileId}/dietary-constraints`),
	createDietaryConstraint: (profileId: number, constraint: DietaryConstraintCreate) =>
		request<DietaryConstraint>(`/api/profiles/${profileId}/dietary-constraints`, {
			method: 'POST',
			body: JSON.stringify(constraint)
		}),
	deleteDietaryConstraint: (profileId: number, id: number) =>
		request<void>(`/api/profiles/${profileId}/dietary-constraints/${id}`, { method: 'DELETE' }),

	// prompt 3.1 — a curated condition shortcut onto the same
	// dietary-constraints mechanism above (see backend
	// dietary_tags.CONDITIONS' docstring). 409 if already set; DELETE is a
	// no-op (204) if it was never set.
	addCondition: (profileId: number, conditionKey: string) =>
		request<DietaryConstraint>(`/api/profiles/${profileId}/conditions/${conditionKey}`, { method: 'POST' }),
	removeCondition: (profileId: number, conditionKey: string) =>
		request<void>(`/api/profiles/${profileId}/conditions/${conditionKey}`, { method: 'DELETE' }),

	// Explicit, revocable opt-in re-enabling recommendations for a profile
	// with a stored medical dietary constraint (hardening prompt 5) — see
	// docs/nutrient-gap-recommendations-hardening.md. Never implies
	// medical clearance; hard dietary exclusions/upper-limit safeguards
	// stay enforced regardless.
	getMedicalAcknowledgement: (profileId: number) =>
		request<MedicalAcknowledgement | null>(`/api/profiles/${profileId}/medical-acknowledgement`),
	acknowledgeMedicalConstraints: (profileId: number) =>
		request<MedicalAcknowledgement>(`/api/profiles/${profileId}/medical-acknowledgement`, { method: 'POST' }),
	revokeMedicalAcknowledgement: (profileId: number) =>
		request<void>(`/api/profiles/${profileId}/medical-acknowledgement`, { method: 'DELETE' }),

	// Meal categories: the built-in meals plus the account's own, shared by
	// all its profiles (backend app/meal_categories.py).
	listMealCategories: () => request<MealCategory[]>('/api/meal-categories'),
	createMealCategory: (name: string, baseMeal: BuiltinMeal) =>
		request<MealCategory>('/api/meal-categories', {
			method: 'POST',
			body: JSON.stringify({ name, base_meal: baseMeal })
		}),
	updateMealCategory: (id: number, changes: { name?: string; base_meal?: BuiltinMeal }) =>
		request<MealCategory>(`/api/meal-categories/${id}`, { method: 'PATCH', body: JSON.stringify(changes) }),
	reorderMealCategories: (keys: Meal[]) =>
		request<MealCategory[]>('/api/meal-categories/order', { method: 'PUT', body: JSON.stringify({ keys }) }),
	deleteMealCategory: (id: number, moveTo: Meal) =>
		request<{ moved_entries: number }>(
			`/api/meal-categories/${id}?move_to=${encodeURIComponent(moveTo)}`,
			{ method: 'DELETE' }
		),

	logWeight: (entry: WeightLogCreate) =>
		request<WeightLog>(withProfile('/api/weight-logs'), { method: 'POST', body: JSON.stringify(entry) }),
	listWeightLogs: (startDate: string, endDate: string) =>
		request<WeightLog[]>(withProfile(`/api/weight-logs?start_date=${startDate}&end_date=${endDate}`)),
	deleteWeightLog: (id: number) => request<void>(withProfile(`/api/weight-logs/${id}`), { method: 'DELETE' }),

	listRecipes: (tag?: string) => request<Recipe[]>(`/api/recipes${tag ? `?tag=${encodeURIComponent(tag)}` : ''}`),
	listSharedWithMe: () => request<Recipe[]>('/api/recipes/shared-with-me'),
	listPublicRecipes: (limit = 24, offset = 0) =>
		request<PaginatedRecipes>(`/api/recipes/public?limit=${limit}&offset=${offset}`),
	searchRecipesByName: (q: string, limit = 15) =>
		request<RecipeSearchResult[]>(`/api/recipes/search-by-name?q=${encodeURIComponent(q)}&limit=${limit}`),
	listMyTags: () => request<string[]>('/api/recipes/tags'),
	addTag: (recipeId: number, tag: string) =>
		request<Recipe>(`/api/recipes/${recipeId}/tags`, { method: 'POST', body: JSON.stringify({ tag }) }),
	removeTag: (recipeId: number, tag: string) =>
		request<Recipe>(`/api/recipes/${recipeId}/tags/${encodeURIComponent(tag)}`, { method: 'DELETE' }),
	getRecipe: (id: number) => request<Recipe>(`/api/recipes/${id}`),
	createRecipe: (recipe: RecipeCreate) =>
		request<Recipe>('/api/recipes', { method: 'POST', body: JSON.stringify(recipe) }),
	deleteRecipe: (id: number) => request<void>(`/api/recipes/${id}`, { method: 'DELETE' }),
	updateRecipe: (id: number, body: RecipeUpdate) =>
		request<Recipe>(`/api/recipes/${id}`, { method: 'PATCH', body: JSON.stringify(body) }),
	addIngredient: (recipeId: number, foodId: number, quantityG: number) =>
		request<Recipe>(`/api/recipes/${recipeId}/ingredients`, {
			method: 'POST',
			body: JSON.stringify({ food_id: foodId, quantity_g: quantityG })
		}),
	updateIngredient: (recipeId: number, ingredientId: number, quantityG: number) =>
		request<Recipe>(`/api/recipes/${recipeId}/ingredients/${ingredientId}`, {
			method: 'PATCH',
			body: JSON.stringify({ quantity_g: quantityG })
		}),
	removeIngredient: (recipeId: number, ingredientId: number) =>
		request<Recipe>(`/api/recipes/${recipeId}/ingredients/${ingredientId}`, { method: 'DELETE' }),
	copyRecipe: (id: number) => request<Recipe>(`/api/recipes/${id}/copy`, { method: 'POST' }),
	scoreRecipe: (id: number, method: 'diaas' | 'pdcaas') =>
		request<Score>(`/api/recipes/${id}/score?method=${method}`),
	getRecipeNutrients: (id: number) => request<NutrientAmount[]>(withProfile(`/api/recipes/${id}/nutrients`)),
	getRecipeNutrientGaps: (id: number, limit = 5) =>
		request<RecipeNutrientGap[]>(withProfile(`/api/recipes/${id}/nutrient-gaps?limit=${limit}`)),
	complementRecipe: (id: number, method: 'diaas' | 'pdcaas') =>
		request<Complement>(withProfile(`/api/recipes/${id}/complement?method=${method}`)),
	getIngredientSwaps: (id: number, limit = 3) =>
		request<OptimizationSuggestion[]>(withProfile(`/api/recipes/${id}/ingredient-swaps?limit=${limit}`)),
	getRecipeAbsorbedProtein: (id: number) =>
		request<AbsorbedProtein | null>(withProfile(`/api/recipes/${id}/absorbed-protein`)),
	getRecipeRobustness: (id: number) => request<Robustness | null>(`/api/recipes/${id}/robustness`),

	listShares: (recipeId: number) => request<RecipeShare[]>(`/api/recipes/${recipeId}/shares`),
	createShare: (recipeId: number, email: string) =>
		request<RecipeShare>(`/api/recipes/${recipeId}/shares`, { method: 'POST', body: JSON.stringify({ email }) }),
	deleteShare: (recipeId: number, shareId: number) =>
		request<void>(`/api/recipes/${recipeId}/shares/${shareId}`, { method: 'DELETE' }),

	getRatings: (recipeId: number) => request<RecipeRatingSummary>(`/api/recipes/${recipeId}/ratings`),
	rateRecipe: (recipeId: number, rating: number) =>
		request<RecipeRatingSummary>(`/api/recipes/${recipeId}/ratings`, {
			method: 'POST',
			body: JSON.stringify({ rating })
		}),
	deleteRating: (recipeId: number) =>
		request<RecipeRatingSummary>(`/api/recipes/${recipeId}/ratings`, { method: 'DELETE' }),

	listComments: (recipeId: number) => request<RecipeComment[]>(`/api/recipes/${recipeId}/comments`),
	createComment: (recipeId: number, body: string) =>
		request<RecipeComment>(`/api/recipes/${recipeId}/comments`, { method: 'POST', body: JSON.stringify({ body }) }),
	deleteComment: (recipeId: number, commentId: number) =>
		request<void>(`/api/recipes/${recipeId}/comments/${commentId}`, { method: 'DELETE' }),

	getDiaryDay: (entryDate: string) => request<DiarySummary>(withProfile(`/api/diary?entry_date=${entryDate}`)),
	addDiaryEntry: (entry: DiaryEntryCreate) =>
		request<DiaryEntry>(withProfile('/api/diary'), { method: 'POST', body: JSON.stringify(entry) }),
	deleteDiaryEntry: (id: number) => request<void>(withProfile(`/api/diary/${id}`), { method: 'DELETE' }),
	updateDiaryEntry: (id: number, body: DiaryEntryUpdate) =>
		request<DiaryEntry>(withProfile(`/api/diary/${id}`), { method: 'PATCH', body: JSON.stringify(body) }),
	/** Copies a whole day, or with `meal` just that meal (optionally into
	 * `targetMeal` on the target day). Additive: nothing is replaced. */
	copyDiaryDay: (sourceDate: string, targetDate: string, meal?: Meal, targetMeal?: Meal) => {
		let path = `/api/diary/copy-day?source_date=${sourceDate}&target_date=${targetDate}`;
		if (meal) path += `&meal=${meal}`;
		if (targetMeal) path += `&target_meal=${targetMeal}`;
		return request<DiaryEntry[]>(withProfile(path), { method: 'POST' });
	},
	findInDiary: (query: string) =>
		request<DiaryFindResult[]>(withProfile(`/api/diary/find?q=${encodeURIComponent(query)}`)),
	getDiaryTrends: (startDate: string, endDate: string, groupBy: TrendGroupBy) =>
		request<DiaryTrends>(
			withProfile(`/api/diary/trends?start_date=${startDate}&end_date=${endDate}&group_by=${groupBy}`)
		),
	getQuickAdd: () => request<QuickAdd>(withProfile('/api/diary/quick-add')),
	getGapSuggestions: (entryDate: string) =>
		request<GapSuggestion | null>(withProfile(`/api/diary/gap-suggestions?entry_date=${entryDate}`)),
	getDiarySnapshot: (entryDate: string) =>
		request<DiarySnapshot | null>(withProfile(`/api/diary/snapshot?entry_date=${entryDate}`)),
	createDiarySnapshot: (entryDate: string) =>
		request<DiarySnapshot>(withProfile(`/api/diary/snapshot?entry_date=${entryDate}`), { method: 'POST' }),
	getMealOptimization: (entryDate: string, meal: Meal, maxAdditionalCost?: number | null) =>
		request<MealOptimization | null>(
			withProfile(
				`/api/diary/meal-optimize?entry_date=${entryDate}&meal=${meal}` +
					(maxAdditionalCost != null ? `&max_additional_cost=${maxAdditionalCost}` : '')
			)
		),

	// "Improve this…" nutrient-gap recommendations (prompts 6-10). See
	// docs/nutrient-gap-recommendations.md — these never diagnose a
	// deficiency, only describe nutrients as below/near/within/above the
	// app's own target.
	getIngredientSuggestions: (scope: RecommendationScope, options: IngredientSuggestionOptions = {}) => {
		const params = scopeParams(scope);
		if (options.maxAdditionalEnergy != null) params.set('max_additional_energy', String(options.maxAdditionalEnergy));
		if (options.maxSuggestions != null) params.set('max_suggestions', String(options.maxSuggestions));
		if (options.priorityNutrients?.length) params.set('priority_nutrients', options.priorityNutrients.join(','));
		return request<IngredientSuggestions>(withProfile(`/api/recommendations/ingredients?${params}`));
	},
	getRecipeSuggestions: (scope: RecommendationScope, options: RecipeSuggestionOptions = {}) => {
		const params = scopeParams(scope);
		if (options.maxAdditionalEnergy != null) params.set('max_additional_energy', String(options.maxAdditionalEnergy));
		if (options.maxSuggestions != null) params.set('max_suggestions', String(options.maxSuggestions));
		if (options.priorityNutrients?.length) params.set('priority_nutrients', options.priorityNutrients.join(','));
		if (options.goal) params.set('goal', options.goal);
		return request<RecipeSuggestions>(withProfile(`/api/recommendations/recipes?${params}`));
	},
	getSubstitutionSuggestions: (
		entryId: number,
		source: 'diary' | 'meal_plan' = 'diary',
		options: { maxSuggestions?: number; priorityNutrients?: string[]; energyToleranceKcal?: number } = {}
	) => {
		const params = new URLSearchParams({ entry_id: String(entryId), source });
		if (options.maxSuggestions != null) params.set('max_suggestions', String(options.maxSuggestions));
		if (options.priorityNutrients?.length) params.set('priority_nutrients', options.priorityNutrients.join(','));
		if (options.energyToleranceKcal != null) params.set('energy_tolerance_kcal', String(options.energyToleranceKcal));
		return request<SubstitutionSuggestions>(withProfile(`/api/recommendations/substitutions?${params}`));
	},
	applySubstitution: (args: {
		entryId: number;
		source: 'diary' | 'meal_plan';
		expectedCurrentRecipeId: number;
		expectedVersion: number;
		replacementRecipeId: number;
		replacementServings: number;
	}) =>
		request<SubstitutionApplyResult>(withProfile('/api/recommendations/substitutions/apply'), {
			method: 'POST',
			body: JSON.stringify({
				entry_id: args.entryId,
				source: args.source,
				expected_current_recipe_id: args.expectedCurrentRecipeId,
				expected_version: args.expectedVersion,
				replacement_recipe_id: args.replacementRecipeId,
				replacement_servings: args.replacementServings
			})
		}),

	listDiaryMealTemplates: () => request<DiaryMealTemplate[]>(withProfile('/api/diary-meal-templates')),
	createDiaryMealTemplate: (name: string, entryDate: string, meal: Meal) =>
		request<DiaryMealTemplate>(withProfile('/api/diary-meal-templates'), {
			method: 'POST',
			body: JSON.stringify({ name, entry_date: entryDate, meal })
		}),
	getDiaryMealTemplate: (id: number) =>
		request<DiaryMealTemplateDetail>(withProfile(`/api/diary-meal-templates/${id}`)),
	deleteDiaryMealTemplate: (id: number) =>
		request<void>(withProfile(`/api/diary-meal-templates/${id}`), { method: 'DELETE' }),
	applyDiaryMealTemplate: (id: number, entryDate: string, meal: Meal) =>
		request<DiaryEntry[]>(
			withProfile(`/api/diary-meal-templates/${id}/apply?entry_date=${entryDate}&meal=${meal}`),
			{ method: 'POST' }
		),

	listMealPlanEntries: (startDate: string, endDate: string) =>
		request<MealPlanEntry[]>(withProfile(`/api/meal-plan?start_date=${startDate}&end_date=${endDate}`)),
	addMealPlanEntry: (entry: MealPlanEntryCreate) =>
		request<MealPlanEntry>(withProfile('/api/meal-plan'), { method: 'POST', body: JSON.stringify(entry) }),
	deleteMealPlanEntry: (id: number) => request<void>(withProfile(`/api/meal-plan/${id}`), { method: 'DELETE' }),
	markMealPlanEntryEaten: (id: number) =>
		request<DiaryEntry>(withProfile(`/api/meal-plan/${id}/mark-eaten`), { method: 'POST' }),
	getShoppingList: (startDate: string, endDate: string, profileIds?: number[]) =>
		request<ShoppingList>(
			withProfile(
				`/api/meal-plan/shopping-list?start_date=${startDate}&end_date=${endDate}` +
					(profileIds && profileIds.length > 0 ? `&profile_ids=${profileIds.join(',')}` : '')
			)
		),
	getPlanOptimization: (startDate: string, endDate: string, maxAdditionalCost?: number | null) =>
		request<PlanOptimization | null>(
			withProfile(
				`/api/meal-plan/optimize?start_date=${startDate}&end_date=${endDate}` +
					(maxAdditionalCost != null ? `&max_additional_cost=${maxAdditionalCost}` : '')
			)
		),

	listMealPlanTemplates: () => request<MealPlanTemplate[]>(withProfile('/api/meal-plan-templates')),
	createMealPlanTemplate: (name: string, startDate: string, endDate: string) =>
		request<MealPlanTemplate>(withProfile('/api/meal-plan-templates'), {
			method: 'POST',
			body: JSON.stringify({ name, start_date: startDate, end_date: endDate })
		}),
	getMealPlanTemplate: (id: number) =>
		request<MealPlanTemplateDetail>(withProfile(`/api/meal-plan-templates/${id}`)),
	deleteMealPlanTemplate: (id: number) =>
		request<void>(withProfile(`/api/meal-plan-templates/${id}`), { method: 'DELETE' }),
	applyMealPlanTemplate: (id: number, startDate: string) =>
		request<MealPlanEntry[]>(withProfile(`/api/meal-plan-templates/${id}/apply?start_date=${startDate}`), {
			method: 'POST'
		}),

	listFoodPrices: () => request<FoodPrice[]>('/api/food-prices'),
	setFoodPrice: (foodId: number, price: FoodPriceCreate) =>
		request<FoodPrice>(`/api/food-prices/${foodId}`, { method: 'PUT', body: JSON.stringify(price) }),
	deleteFoodPrice: (foodId: number) => request<void>(`/api/food-prices/${foodId}`, { method: 'DELETE' }),

	getFilterKeys: () => request<FilterKeysResponse>('/api/search/keys'),
	getNutrientSources: (nutrientKey: string, limit = 10) =>
		request<NutrientSources>(
			withProfile(`/api/search/nutrient-sources?nutrient_key=${encodeURIComponent(nutrientKey)}&limit=${limit}`)
		),
	searchFoods: (req: SearchRequest) =>
		request<Food[]>('/api/foods/search', { method: 'POST', body: JSON.stringify(req) }),
	searchRecipes: (req: SearchRequest) =>
		request<Recipe[]>(withProfile('/api/recipes/search'), { method: 'POST', body: JSON.stringify(req) }),

	listPresets: (scope: FilterScope) => request<SavedFilterPreset[]>(withProfile(`/api/presets?scope=${scope}`)),
	createPreset: (preset: SavedFilterPresetCreate) =>
		request<SavedFilterPreset>(withProfile('/api/presets'), { method: 'POST', body: JSON.stringify(preset) }),
	deletePreset: (id: number) => request<void>(withProfile(`/api/presets/${id}`), { method: 'DELETE' }),

	listCollections: () => request<Collection[]>('/api/collections'),
	createCollection: (name: string) =>
		request<Collection>('/api/collections', { method: 'POST', body: JSON.stringify({ name }) }),
	getCollection: (id: number) => request<CollectionDetail>(`/api/collections/${id}`),
	deleteCollection: (id: number) => request<void>(`/api/collections/${id}`, { method: 'DELETE' }),
	addRecipeToCollection: (collectionId: number, recipeId: number) =>
		request<CollectionDetail>(`/api/collections/${collectionId}/recipes`, {
			method: 'POST',
			body: JSON.stringify({ recipe_id: recipeId })
		}),
	removeRecipeFromCollection: (collectionId: number, recipeId: number) =>
		request<CollectionDetail>(`/api/collections/${collectionId}/recipes/${recipeId}`, { method: 'DELETE' }),

	inviteClinicianClient: (clientEmail: string, message?: string) =>
		request<ClinicianLink>('/api/clinician/invites', {
			method: 'POST',
			body: JSON.stringify({ client_email: clientEmail, message: message ?? null })
		}),
	listPendingClinicianInvites: () => request<ClinicianLink[]>('/api/clinician/invites/pending'),
	listSentClinicianInvites: () => request<ClinicianLink[]>('/api/clinician/invites/sent'),
	acceptClinicianInvite: (linkId: number) =>
		request<ClinicianLink>(`/api/clinician/invites/${linkId}/accept`, { method: 'POST' }),
	declineClinicianInvite: (linkId: number) =>
		request<ClinicianLink>(`/api/clinician/invites/${linkId}/decline`, { method: 'POST' }),
	cancelClinicianInvite: (linkId: number) =>
		request<ClinicianLink>(`/api/clinician/invites/${linkId}/cancel`, { method: 'POST' }),
	getClinicianInvitePreview: (token: string) =>
		request<ClinicianInvitePreview>(`/api/clinician/invites/by-token/${encodeURIComponent(token)}`),
	listClinicianClients: () => request<ClinicianLink[]>('/api/clinician/clients'),
	revokeClinicianClient: (clientUserId: number) =>
		request<void>(`/api/clinician/clients/${clientUserId}`, { method: 'DELETE' }),
	getClinicianClientSummary: (clientUserId: number, entryDate: string) =>
		request<ClinicianClientSummary>(`/api/clinician/clients/${clientUserId}/summary?entry_date=${entryDate}`),
	listClinicianNotes: (clientUserId: number) =>
		request<ClinicianNote[]>(`/api/clinician/clients/${clientUserId}/notes`),
	createClinicianNote: (clientUserId: number, noteText: string) =>
		request<ClinicianNote>(`/api/clinician/clients/${clientUserId}/notes`, {
			method: 'POST',
			body: JSON.stringify({ note_text: noteText })
		})
};
