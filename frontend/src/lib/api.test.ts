import { beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('$app/navigation', () => ({ goto: vi.fn() }));

import { api, HttpError, isAuthFailure, NetworkError } from './api';

describe('api.listFoods', () => {
	beforeEach(() => {
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => ({
				ok: true,
				status: 200,
				json: async () => ({ items: [], total: 0, limit: 10, offset: 0, has_more: false })
			}))
		);
	});

	it('defaults to a small bounded page instead of the full catalog', async () => {
		await api.listFoods();
		const url = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls[0][0] as string;
		expect(url).toContain('limit=10');
		expect(url).toContain('offset=0');
	});

	it('passes through explicit limit/offset', async () => {
		await api.listFoods(50, 100);
		const url = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls[0][0] as string;
		expect(url).toContain('limit=50');
		expect(url).toContain('offset=100');
	});
});

describe('api.listPublicRecipes (public-launch hardening prompt 7)', () => {
	beforeEach(() => {
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => ({
				ok: true,
				status: 200,
				json: async () => ({ items: [], total: 0, limit: 24, offset: 0 })
			}))
		);
	});

	it('defaults to a small bounded page instead of the full stock-recipe catalogue', async () => {
		await api.listPublicRecipes();
		const url = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls[0][0] as string;
		expect(url).toContain('limit=24');
		expect(url).toContain('offset=0');
	});

	it('passes through explicit limit/offset for a later page', async () => {
		await api.listPublicRecipes(24, 48);
		const url = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls[0][0] as string;
		expect(url).toContain('limit=24');
		expect(url).toContain('offset=48');
	});
});

describe('api.searchRecipesByName (prompt 1.1 — search the full recipe catalogue, not just the caller\'s own)', () => {
	beforeEach(() => {
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => ({ ok: true, status: 200, json: async () => [] }))
		);
	});

	it('hits the search-by-name endpoint, not GET /api/recipes', async () => {
		await api.searchRecipesByName('chickpea');
		const url = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls[0][0] as string;
		expect(url).toContain('/api/recipes/search-by-name');
		expect(url).toContain('q=chickpea');
		expect(url).toContain('limit=15');
	});

	it('passes through an explicit limit', async () => {
		await api.searchRecipesByName('lentil', 5);
		const url = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls[0][0] as string;
		expect(url).toContain('limit=5');
	});

	it('url-encodes the query', async () => {
		await api.searchRecipesByName('mac & cheese');
		const url = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls[0][0] as string;
		expect(url).toContain(`q=${encodeURIComponent('mac & cheese')}`);
	});
});

describe('api.getIngredientSuggestions', () => {
	beforeEach(() => {
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => ({ ok: true, status: 200, json: async () => ({ suggestions: [] }) }))
		);
	});

	function calledUrl() {
		return (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls[0][0] as string;
	}

	it('builds a day scope with entry_date, meal and source', async () => {
		await api.getIngredientSuggestions({ kind: 'day', entryDate: '2026-01-01', meal: 'lunch', source: 'meal_plan' });
		const url = calledUrl();
		expect(url).toContain('entry_date=2026-01-01');
		expect(url).toContain('meal=lunch');
		expect(url).toContain('source=meal_plan');
		expect(url).not.toContain('start_date');
		expect(url).not.toContain('recipe_id');
	});

	it('builds a multi-day range scope forced to source=meal_plan', async () => {
		await api.getIngredientSuggestions({ kind: 'range', startDate: '2026-01-01', endDate: '2026-01-07' });
		const url = calledUrl();
		expect(url).toContain('start_date=2026-01-01');
		expect(url).toContain('end_date=2026-01-07');
		expect(url).toContain('source=meal_plan');
		expect(url).not.toContain('entry_date');
	});

	it('builds a recipe scope with recipe_id and servings', async () => {
		await api.getIngredientSuggestions({ kind: 'recipe', recipeId: 42, servings: 2 });
		const url = calledUrl();
		expect(url).toContain('recipe_id=42');
		expect(url).toContain('servings=2');
		expect(url).not.toContain('entry_date');
	});

	it('joins priority nutrients with commas and passes through energy/count caps', async () => {
		await api.getIngredientSuggestions(
			{ kind: 'day', entryDate: '2026-01-01' },
			{ maxAdditionalEnergy: 200, maxSuggestions: 3, priorityNutrients: ['iron', 'folate'] }
		);
		const url = calledUrl();
		expect(url).toContain('max_additional_energy=200');
		expect(url).toContain('max_suggestions=3');
		expect(url).toContain('priority_nutrients=iron%2Cfolate');
	});
});

describe('api.getRecipeSuggestions', () => {
	beforeEach(() => {
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => ({ ok: true, status: 200, json: async () => ({ suggestions: [] }) }))
		);
	});

	it('passes a goal through to the query string', async () => {
		await api.getRecipeSuggestions({ kind: 'day', entryDate: '2026-01-01' }, { goal: 'fibre' });
		const url = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls[0][0] as string;
		expect(url).toContain('goal=fibre');
	});
});

describe('api.getSubstitutionSuggestions', () => {
	beforeEach(() => {
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => ({
				ok: true,
				status: 200,
				json: async () => ({ current_recipe_id: 1, current_recipe_name: 'x', suggestions: [] })
			}))
		);
	});

	it('defaults to source=diary and passes entry_id', async () => {
		await api.getSubstitutionSuggestions(7);
		const url = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls[0][0] as string;
		expect(url).toContain('entry_id=7');
		expect(url).toContain('source=diary');
	});
});

describe('api.applySubstitution (hardening prompt 6, production-hardening prompt 3)', () => {
	beforeEach(() => {
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => ({
				ok: true,
				status: 200,
				json: async () => ({
					entry_id: 7,
					source: 'diary',
					recipe_id: 42,
					recipe_name: 'Lentil Bowl',
					quantity_servings: 2
				})
			}))
		);
	});

	it('posts a single request with snake_case fields, not a delete-then-recreate pair', async () => {
		await api.applySubstitution({
			entryId: 7,
			source: 'diary',
			expectedCurrentRecipeId: 1,
			expectedVersion: 3,
			replacementRecipeId: 42,
			replacementServings: 2
		});
		const mock = fetch as unknown as ReturnType<typeof vi.fn>;
		expect(mock.mock.calls.length).toBe(1);
		const [url, options] = mock.mock.calls[0];
		expect(url).toContain('/api/recommendations/substitutions/apply');
		expect(options.method).toBe('POST');
		expect(JSON.parse(options.body)).toEqual({
			entry_id: 7,
			source: 'diary',
			expected_current_recipe_id: 1,
			expected_version: 3,
			replacement_recipe_id: 42,
			replacement_servings: 2
		});
	});
});

describe('api medical acknowledgement (hardening prompt 5)', () => {
	function lastCall() {
		const mock = fetch as unknown as ReturnType<typeof vi.fn>;
		return mock.mock.calls[mock.mock.calls.length - 1];
	}

	beforeEach(() => {
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => ({
				ok: true,
				status: 200,
				json: async () => ({ id: 1, profile_id: 5, policy_version: 1, acknowledged_at: '2026-01-01T00:00:00Z', revoked_at: null })
			}))
		);
	});

	it('getMedicalAcknowledgement calls the status endpoint for the given profile', async () => {
		await api.getMedicalAcknowledgement(5);
		const [url] = lastCall();
		expect(url).toContain('/api/profiles/5/medical-acknowledgement');
	});

	it('acknowledgeMedicalConstraints POSTs to the acknowledgement endpoint', async () => {
		await api.acknowledgeMedicalConstraints(5);
		const [url, options] = lastCall();
		expect(url).toContain('/api/profiles/5/medical-acknowledgement');
		expect(options.method).toBe('POST');
	});

	it('revokeMedicalAcknowledgement DELETEs the acknowledgement endpoint', async () => {
		await api.revokeMedicalAcknowledgement(5);
		const [url, options] = lastCall();
		expect(url).toContain('/api/profiles/5/medical-acknowledgement');
		expect(options.method).toBe('DELETE');
	});
});

describe('meal categories', () => {
	function lastCall() {
		const mock = fetch as unknown as ReturnType<typeof vi.fn>;
		return mock.mock.calls[mock.mock.calls.length - 1];
	}

	beforeEach(() => {
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => ({ ok: true, status: 200, json: async () => [] }))
		);
	});

	it('creates a custom meal with its base meal', async () => {
		await api.createMealCategory('Pre-workout', 'snack');
		const [url, options] = lastCall();
		expect(url).toContain('/api/meal-categories');
		expect(options.method).toBe('POST');
		expect(JSON.parse(options.body)).toEqual({ name: 'Pre-workout', base_meal: 'snack' });
	});

	it('saves a new order as the full list of keys', async () => {
		await api.reorderMealCategories(['snack', 'custom-1', 'breakfast', 'lunch', 'dinner']);
		const [url, options] = lastCall();
		expect(url).toContain('/api/meal-categories/order');
		expect(options.method).toBe('PUT');
		expect(JSON.parse(options.body)).toEqual({ keys: ['snack', 'custom-1', 'breakfast', 'lunch', 'dinner'] });
	});

	it('deletes a custom meal, saying where its entries move', async () => {
		await api.deleteMealCategory(3, 'custom-1');
		const [url, options] = lastCall();
		expect(url).toContain('/api/meal-categories/3?move_to=custom-1');
		expect(options.method).toBe('DELETE');
	});
});

describe('account export and deletion (privacy audit step 6)', () => {
	beforeEach(() => {
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => ({ ok: true, status: 204, json: async () => ({}) }))
		);
	});

	it('exportAccount GETs the export endpoint', async () => {
		(fetch as unknown as ReturnType<typeof vi.fn>).mockResolvedValueOnce({
			ok: true,
			status: 200,
			json: async () => ({ format_version: 1 })
		});
		const data = await api.exportAccount();
		const [url, options] = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
		expect(url).toContain('/api/account/export');
		expect(options.method).toBeUndefined();
		expect(data).toEqual({ format_version: 1 });
	});

	it('changePassword POSTs both passwords in the body', async () => {
		(fetch as unknown as ReturnType<typeof vi.fn>).mockResolvedValueOnce({
			ok: true,
			status: 200,
			json: async () => ({ access_token: 'fresh' })
		});
		const res = await api.changePassword('old-pass', 'new-pass-123');
		const [url, options] = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
		expect(url).toMatch(/\/api\/account\/password$/);
		expect(options.method).toBe('POST');
		expect(JSON.parse(options.body)).toEqual({ current_password: 'old-pass', new_password: 'new-pass-123' });
		expect(res.access_token).toBe('fresh');
	});

	it('signOutOtherSessions POSTs to its endpoint', async () => {
		(fetch as unknown as ReturnType<typeof vi.fn>).mockResolvedValueOnce({
			ok: true,
			status: 200,
			json: async () => ({ access_token: 'fresh' })
		});
		await api.signOutOtherSessions();
		const [url, options] = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
		expect(url).toMatch(/\/api\/account\/sign-out-other-sessions$/);
		expect(options.method).toBe('POST');
	});

	it('deleteAccount POSTs the password in the body, never the URL', async () => {
		await api.deleteAccount('secret-pass');
		const [url, options] = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
		expect(url).toMatch(/\/api\/account\/delete$/);
		expect(options.method).toBe('POST');
		expect(JSON.parse(options.body)).toEqual({ password: 'secret-pass' });
	});
});

describe('diary edit, copy-a-meal and find', () => {
	beforeEach(() => {
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => ({ ok: true, status: 200, json: async () => [] }))
		);
	});

	it('updateDiaryEntry PATCHes the entry with the expected version', async () => {
		await api.updateDiaryEntry(7, { expected_version: 2, quantity_g: 80, meal: 'lunch' });
		const [url, options] = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
		expect(url).toContain('/api/diary/7');
		expect(options.method).toBe('PATCH');
		expect(JSON.parse(options.body)).toEqual({ expected_version: 2, quantity_g: 80, meal: 'lunch' });
	});

	it('copyDiaryDay adds meal and target_meal only when given', async () => {
		await api.copyDiaryDay('2026-12-01', '2026-12-02');
		await api.copyDiaryDay('2026-12-01', '2026-12-02', 'dinner', 'lunch');
		const calls = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls;
		expect(calls[0][0]).not.toContain('meal=');
		expect(calls[1][0]).toContain('&meal=dinner&target_meal=lunch');
	});

	it('findInDiary url-encodes the query', async () => {
		await api.findInDiary('100% juice');
		const url = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls[0][0] as string;
		expect(url).toContain('/api/diary/find?q=100%25%20juice');
	});
});

describe('network failures', () => {
	it('throws NetworkError (not a plain Error) when fetch rejects', async () => {
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => {
				throw new TypeError('Failed to fetch');
			})
		);
		await expect(api.me()).rejects.toBeInstanceOf(NetworkError);
	});

	it('does not treat an HTTP error as a NetworkError', async () => {
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => ({ ok: false, status: 500, json: async () => ({ detail: 'boom' }) }))
		);
		const err = await api.me().catch((e) => e);
		expect(err).not.toBeInstanceOf(NetworkError);
		expect(err.message).toBe('boom');
	});
});

describe('isAuthFailure (session check logs out on 401 only)', () => {
	const fail = (status: number) =>
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => ({ ok: false, status, json: async () => ({}) }))
		);

	it('is true for a 401', async () => {
		const { auth } = await import('./auth.svelte');
		auth.setToken('expired');
		fail(401);
		const err = await api.me().catch((e) => e);
		expect(err).toBeInstanceOf(HttpError);
		expect(err.status).toBe(401);
		expect(isAuthFailure(err)).toBe(true);
	});

	it.each([403, 500, 502, 503])('is false for HTTP %i', async (status) => {
		fail(status);
		const err = await api.me().catch((e) => e);
		expect(err).toBeInstanceOf(HttpError);
		expect(err.status).toBe(status);
		expect(isAuthFailure(err)).toBe(false);
	});

	it('is false for a network error', async () => {
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => {
				throw new TypeError('Failed to fetch');
			})
		);
		expect(isAuthFailure(await api.me().catch((e) => e))).toBe(false);
	});

	it('is false for non-HTTP errors', () => {
		expect(isAuthFailure(new Error('boom'))).toBe(false);
		expect(isAuthFailure(new NetworkError('offline'))).toBe(false);
	});
});
