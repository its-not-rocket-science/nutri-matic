<script lang="ts">
	import { goto } from '$app/navigation';
	import { onMount } from 'svelte';
	import { activeProfile } from '#lib/activeProfile.svelte.ts';
	import { api } from '#lib/api.ts';
	import { auth } from '#lib/auth.svelte.ts';
	import { browserDefaultCurrency, CURRENCY_OPTIONS } from '#lib/currency.ts';
	import { GOAL_OPTIONS, type Goal } from '#lib/goals.ts';
	import { mealCategories } from '#lib/mealCategories.svelte.ts';
	import type {
		Condition,
		DietaryConstraint,
		BuiltinMeal,
		DietaryVocabulary,
		Meal,
		MealCategory,
		MedicalAcknowledgement,
		Profile,
		ProfileUpdate
	} from '#lib/types.ts';

	let currency: string | null = $state(null);
	let accountError: string | null = $state(null);
	let savingAccount = $state(false);

	let currentPassword = $state('');
	let newPassword = $state('');
	let confirmPassword = $state('');
	let changingPassword = $state(false);
	let passwordError: string | null = $state(null);
	let passwordMessage: string | null = $state(null);
	let signingOutOthers = $state(false);
	let sessionsError: string | null = $state(null);
	let sessionsMessage: string | null = $state(null);

	let exporting = $state(false);
	let exportError: string | null = $state(null);
	let showDelete = $state(false);
	let deletePassword = $state('');
	let deletingAccount = $state(false);
	let deleteError: string | null = $state(null);

	let profiles: Profile[] = $state([]);
	let selectedId: number | null = $state(null);
	const selected = $derived(profiles.find((p) => p.id === selectedId) ?? null);

	let name = $state('');
	let sex: Profile['sex'] = $state(null);
	let birthYear: number | null = $state(null);
	let activityLevel: Profile['activity_level'] = $state(null);
	let isPregnant = $state(false);
	let isLactating = $state(false);
	let weightKg: number | null = $state(null);
	let heightCm: number | null = $state(null);
	let dietaryPattern: string | null = $state(null);
	// Ordered by priority (index 0 = most important) — prompt 2.1. Toggling
	// a checkbox appends to the end (newly picked = lowest priority so far)
	// or removes; there's no separate reorder UI yet, so re-checking a
	// goal after unchecking it moves it to the back of the line again.
	let goals: Goal[] = $state([]);

	function toggleGoal(g: Goal, checked: boolean) {
		if (checked) {
			if (!goals.includes(g)) goals = [...goals, g];
		} else {
			goals = goals.filter((x) => x !== g);
		}
	}
	let error: string | null = $state(null);
	let loading = $state(true);
	let saving = $state(false);
	let saved = $state(false);
	let deleting = $state(false);

	let addingProfile = $state(false);
	let newProfileName = $state('');
	let creatingProfile = $state(false);

	let vocabulary: DietaryVocabulary | null = $state(null);
	let constraints: DietaryConstraint[] = $state([]);
	let constraintsError: string | null = $state(null);
	// The active "I understand, show general suggestions anyway"
	// confirmation for the selected profile, given from the suggestions
	// panel (ImproveThis.svelte). Shown here so it can be withdrawn.
	let medicalAcknowledgement: MedicalAcknowledgement | null = $state(null);
	let withdrawingAcknowledgement = $state(false);

	const allergies = $derived(constraints.filter((c) => c.category === 'allergy' || c.category === 'intolerance'));
	const religious = $derived(constraints.filter((c) => c.category === 'religious'));
	const medical = $derived(constraints.filter((c) => c.category === 'medical'));
	const preferences = $derived(constraints.filter((c) => c.category === 'preference'));

	function tagLabel(tag: string | null): string {
		if (!tag || !vocabulary) return tag ?? '';
		return (
			vocabulary.allergen_tags.find((t) => t.key === tag)?.label ??
			vocabulary.religious_requirements.find((t) => t.key === tag)?.label ??
			tag
		);
	}

	// Allergy/intolerance form state
	let newAllergyTag = $state('');
	let newAllergyCategory: 'allergy' | 'intolerance' = $state('allergy');
	let newAllergySeverity: 'hard_exclude' | 'avoid' = $state('hard_exclude');
	let addingAllergy = $state(false);

	// Religious requirement form state
	let newReligiousTag = $state('');
	let addingReligious = $state(false);

	// Medical / preference free-text form state
	let newMedicalNote = $state('');
	let addingMedical = $state(false);
	let newPreferenceNote = $state('');
	let addingPreference = $state(false);

	function loadFormFromProfile(profile: Profile) {
		name = profile.name;
		sex = profile.sex;
		birthYear = profile.birth_year;
		activityLevel = profile.activity_level;
		isPregnant = profile.is_pregnant;
		isLactating = profile.is_lactating;
		weightKg = profile.weight_kg;
		heightCm = profile.height_cm;
		dietaryPattern = profile.dietary_pattern;
		goals = profile.goals as Goal[];
	}

	async function loadConstraints(profileId: number) {
		constraintsError = null;
		try {
			const [list, acknowledgement] = await Promise.all([
				api.listDietaryConstraints(profileId),
				api.getMedicalAcknowledgement(profileId)
			]);
			// The user may have switched profiles while this was loading;
			// a late response must not overwrite the newer profile's data.
			if (selectedId !== profileId) return;
			constraints = list;
			medicalAcknowledgement = acknowledgement;
		} catch (e) {
			if (selectedId !== profileId) return;
			constraintsError = e instanceof Error ? e.message : String(e);
		}
	}

	async function withdrawMedicalAcknowledgement() {
		// Withdraw the confirmation that is on screen, for the profile it
		// belongs to, never whichever profile happens to be selected now.
		const shown = medicalAcknowledgement;
		if (shown === null) return;
		withdrawingAcknowledgement = true;
		constraintsError = null;
		try {
			await api.revokeMedicalAcknowledgement(shown.profile_id);
			if (selectedId === shown.profile_id) await loadConstraints(shown.profile_id);
		} catch (e) {
			constraintsError = e instanceof Error ? e.message : String(e);
		} finally {
			withdrawingAcknowledgement = false;
		}
	}

	// --- meals (account-wide: shared by every profile) ---
	const BASE_MEAL_OPTIONS: { value: BuiltinMeal; label: string }[] = [
		{ value: 'breakfast', label: 'Breakfast' },
		{ value: 'lunch', label: 'Lunch' },
		{ value: 'dinner', label: 'Dinner' },
		{ value: 'snack', label: 'Snack' }
	];
	let mealsError: string | null = $state(null);
	let mealsBusy = $state(false);
	let newMealName = $state('');
	let newMealBase: BuiltinMeal = $state('snack');
	let renamingMealId: number | null = $state(null);
	let renameValue = $state('');
	let deletingMeal: MealCategory | null = $state(null);
	let deleteMoveTo: Meal | '' = $state('');

	async function runMealAction(action: () => Promise<void>) {
		mealsError = null;
		mealsBusy = true;
		try {
			await action();
		} catch (e) {
			mealsError = e instanceof Error ? e.message : String(e);
			// the list may have changed elsewhere; show what is stored now
			await mealCategories.load().catch(() => {});
		} finally {
			mealsBusy = false;
		}
	}

	function addMeal(e: SubmitEvent) {
		e.preventDefault();
		const name = newMealName.trim();
		if (!name) return;
		return runMealAction(async () => {
			await api.createMealCategory(name, newMealBase);
			newMealName = '';
			await mealCategories.load();
		});
	}

	function moveMeal(index: number, direction: -1 | 1) {
		const keys = [...mealCategories.keys];
		const other = index + direction;
		if (other < 0 || other >= keys.length) return;
		[keys[index], keys[other]] = [keys[other], keys[index]];
		return runMealAction(async () => {
			mealCategories.set(await api.reorderMealCategories(keys));
		});
	}

	function startRename(category: MealCategory) {
		renamingMealId = category.id;
		renameValue = category.name;
	}

	function saveRename(e: SubmitEvent, category: MealCategory) {
		e.preventDefault();
		if (category.id === null) return;
		const id = category.id;
		return runMealAction(async () => {
			await api.updateMealCategory(id, { name: renameValue });
			renamingMealId = null;
			await mealCategories.load();
		});
	}

	function changeBaseMeal(category: MealCategory, baseMeal: BuiltinMeal) {
		if (category.id === null) return;
		const id = category.id;
		return runMealAction(async () => {
			await api.updateMealCategory(id, { base_meal: baseMeal });
			await mealCategories.load();
		});
	}

	function startDelete(category: MealCategory) {
		deletingMeal = category;
		deleteMoveTo = '';
	}

	function confirmDelete(e: SubmitEvent) {
		e.preventDefault();
		const category = deletingMeal;
		if (!category || category.id === null || !deleteMoveTo) return;
		const id = category.id;
		const moveTo = deleteMoveTo;
		return runMealAction(async () => {
			await api.deleteMealCategory(id, moveTo);
			deletingMeal = null;
			await mealCategories.load();
		});
	}

	function formatAcknowledgedOn(iso: string): string {
		return new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'long', year: 'numeric' });
	}

	async function selectProfile(id: number) {
		selectedId = id;
		saved = false;
		error = null;
		const profile = profiles.find((p) => p.id === id);
		if (profile) loadFormFromProfile(profile);
		// Hide the previous profile's confirmation straight away, so its
		// withdraw button can't be pressed while this profile loads.
		medicalAcknowledgement = null;
		await loadConstraints(id);
	}

	onMount(async () => {
		if (!auth.isLoggedIn) {
			await goto('/login');
			return;
		}
		try {
			const [account, profileList, vocab] = await Promise.all([
				api.getAccount(),
				api.listProfiles(),
				api.getDietaryVocabulary(),
				mealCategories.load().catch((e) => {
					mealsError = e instanceof Error ? e.message : String(e);
				})
			]);
			currency = account.currency;
			profiles = profileList;
			activeProfile.setProfiles(profileList);
			vocabulary = vocab;
			const owner = profileList.find((p) => p.is_account_owner);
			await selectProfile((owner ?? profileList[0]).id);
		} catch (e) {
			error = e instanceof Error ? e.message : String(e);
		} finally {
			loading = false;
		}
	});

	async function handleAccountSubmit(e: SubmitEvent) {
		e.preventDefault();
		accountError = null;
		savingAccount = true;
		try {
			await api.updateAccount({ currency });
		} catch (e) {
			accountError = e instanceof Error ? e.message : String(e);
		} finally {
			savingAccount = false;
		}
	}

	async function handleChangePassword(e: SubmitEvent) {
		e.preventDefault();
		passwordError = null;
		passwordMessage = null;
		if (newPassword !== confirmPassword) {
			passwordError = "The new passwords don't match.";
			return;
		}
		changingPassword = true;
		try {
			const { access_token } = await api.changePassword(currentPassword, newPassword);
			auth.setToken(access_token);
			currentPassword = '';
			newPassword = '';
			confirmPassword = '';
			passwordMessage = 'Password changed. Any other devices have been signed out.';
		} catch (e) {
			passwordError = e instanceof Error ? e.message : String(e);
		} finally {
			changingPassword = false;
		}
	}

	async function handleSignOutOthers() {
		sessionsError = null;
		sessionsMessage = null;
		signingOutOthers = true;
		try {
			const { access_token } = await api.signOutOtherSessions();
			auth.setToken(access_token);
			sessionsMessage = 'Every other device has been signed out.';
		} catch (e) {
			sessionsError = e instanceof Error ? e.message : String(e);
		} finally {
			signingOutOthers = false;
		}
	}

	async function handleExport() {
		exportError = null;
		exporting = true;
		try {
			const data = await api.exportAccount();
			const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
			const url = URL.createObjectURL(blob);
			const link = document.createElement('a');
			link.href = url;
			link.download = `nutri-matic-export-${new Date().toISOString().slice(0, 10)}.json`;
			document.body.appendChild(link);
			link.click();
			link.remove();
			URL.revokeObjectURL(url);
		} catch (e) {
			exportError = e instanceof Error ? e.message : String(e);
		} finally {
			exporting = false;
		}
	}

	async function handleDeleteAccount(e: SubmitEvent) {
		e.preventDefault();
		deleteError = null;
		deletingAccount = true;
		try {
			await api.deleteAccount(deletePassword);
			deletePassword = '';
			auth.logout();
			await goto('/');
		} catch (e) {
			deleteError = e instanceof Error ? e.message : String(e);
		} finally {
			deletingAccount = false;
		}
	}

	async function handleSubmit(e: SubmitEvent) {
		e.preventDefault();
		if (selectedId === null) return;
		error = null;
		saved = false;
		saving = true;
		try {
			const body: ProfileUpdate = {
				name,
				sex,
				birth_year: birthYear,
				activity_level: activityLevel,
				is_pregnant: isPregnant,
				is_lactating: isLactating,
				weight_kg: weightKg,
				height_cm: heightCm,
				dietary_pattern: dietaryPattern,
				goals
			};
			const updated = await api.updateProfile(selectedId, body);
			profiles = profiles.map((p) => (p.id === updated.id ? updated : p));
			activeProfile.setProfiles(profiles);
			saved = true;
		} catch (e) {
			error = e instanceof Error ? e.message : String(e);
		} finally {
			saving = false;
		}
	}

	async function handleAddProfile(e: SubmitEvent) {
		e.preventDefault();
		if (!newProfileName.trim()) return;
		creatingProfile = true;
		error = null;
		try {
			const created = await api.createProfile({
				name: newProfileName.trim(),
				sex: null,
				birth_year: null,
				activity_level: null,
				is_pregnant: false,
				is_lactating: false,
				weight_kg: null,
				height_cm: null,
				dietary_pattern: null,
				goals: []
			});
			profiles = [...profiles, created];
			activeProfile.setProfiles(profiles);
			newProfileName = '';
			addingProfile = false;
			await selectProfile(created.id);
		} catch (e) {
			error = e instanceof Error ? e.message : String(e);
		} finally {
			creatingProfile = false;
		}
	}

	async function handleDeleteProfile() {
		if (selectedId === null || selected?.is_account_owner) return;
		if (!confirm(`Delete "${selected?.name}" and everything logged for them?`)) return;
		deleting = true;
		error = null;
		try {
			await api.deleteProfile(selectedId);
			profiles = profiles.filter((p) => p.id !== selectedId);
			activeProfile.setProfiles(profiles);
			const owner = profiles.find((p) => p.is_account_owner);
			await selectProfile((owner ?? profiles[0]).id);
		} catch (e) {
			error = e instanceof Error ? e.message : String(e);
		} finally {
			deleting = false;
		}
	}

	// prompt 3.1 — a condition is a curated shortcut onto the same
	// DietaryConstraint rows the allergy/intolerance/medical sections below
	// already manage directly; matching an existing row to a condition
	// mirrors exactly what the backend's own dedup check does (category+tag
	// for a tag-mapped condition, category=medical+note for an
	// informational one — see dietary_tags.CONDITIONS' docstring).
	let togglingConditionKey: string | null = $state(null);

	function isConditionSet(condition: Condition): boolean {
		return constraints.some((c) =>
			condition.maps_to_tag !== null
				? c.category === 'intolerance' && c.tag === condition.maps_to_tag
				: c.category === 'medical' && c.note === condition.label
		);
	}

	async function toggleCondition(condition: Condition, checked: boolean) {
		if (selectedId === null) return;
		togglingConditionKey = condition.key;
		constraintsError = null;
		try {
			if (checked) {
				await api.addCondition(selectedId, condition.key);
			} else {
				await api.removeCondition(selectedId, condition.key);
			}
			await loadConstraints(selectedId);
		} catch (e) {
			constraintsError = e instanceof Error ? e.message : String(e);
		} finally {
			togglingConditionKey = null;
		}
	}

	async function addAllergy(e: SubmitEvent) {
		e.preventDefault();
		if (!newAllergyTag || selectedId === null) return;
		addingAllergy = true;
		constraintsError = null;
		try {
			await api.createDietaryConstraint(selectedId, {
				category: newAllergyCategory,
				tag: newAllergyTag,
				severity: newAllergySeverity,
				note: null
			});
			newAllergyTag = '';
			await loadConstraints(selectedId);
		} catch (e) {
			constraintsError = e instanceof Error ? e.message : String(e);
		} finally {
			addingAllergy = false;
		}
	}

	async function addReligious(e: SubmitEvent) {
		e.preventDefault();
		if (!newReligiousTag || selectedId === null) return;
		addingReligious = true;
		constraintsError = null;
		try {
			await api.createDietaryConstraint(selectedId, {
				category: 'religious',
				tag: newReligiousTag,
				severity: 'hard_exclude',
				note: null
			});
			newReligiousTag = '';
			await loadConstraints(selectedId);
		} catch (e) {
			constraintsError = e instanceof Error ? e.message : String(e);
		} finally {
			addingReligious = false;
		}
	}

	async function addMedical(e: SubmitEvent) {
		e.preventDefault();
		if (!newMedicalNote.trim() || selectedId === null) return;
		addingMedical = true;
		constraintsError = null;
		try {
			await api.createDietaryConstraint(selectedId, {
				category: 'medical',
				tag: null,
				severity: null,
				note: newMedicalNote
			});
			newMedicalNote = '';
			await loadConstraints(selectedId);
		} catch (e) {
			constraintsError = e instanceof Error ? e.message : String(e);
		} finally {
			addingMedical = false;
		}
	}

	async function addPreference(e: SubmitEvent) {
		e.preventDefault();
		if (!newPreferenceNote.trim() || selectedId === null) return;
		addingPreference = true;
		constraintsError = null;
		try {
			await api.createDietaryConstraint(selectedId, {
				category: 'preference',
				tag: null,
				severity: null,
				note: newPreferenceNote
			});
			newPreferenceNote = '';
			await loadConstraints(selectedId);
		} catch (e) {
			constraintsError = e instanceof Error ? e.message : String(e);
		} finally {
			addingPreference = false;
		}
	}

	async function removeConstraint(id: number) {
		if (selectedId === null) return;
		constraintsError = null;
		try {
			await api.deleteDietaryConstraint(selectedId, id);
			await loadConstraints(selectedId);
		} catch (e) {
			constraintsError = e instanceof Error ? e.message : String(e);
		}
	}
</script>

<h1>Profile</h1>
<p><a href="/">&larr; Back</a></p>

{#if loading}
	<p class="muted">Calibrating…</p>
{:else}
	<form class="card account-form" onsubmit={handleAccountSubmit}>
		<h2>Account</h2>
		<p class="muted">{auth.user?.email ?? ''}</p>
		<div class="field">
			<label for="currency">Currency</label>
			<select id="currency" bind:value={currency}>
				<option value={null}>Auto — match my browser ({browserDefaultCurrency()})</option>
				{#each CURRENCY_OPTIONS as c (c.code)}
					<option value={c.code}>{c.label}</option>
				{/each}
			</select>
			<p class="muted field-note">
				Used for food prices, shopping list totals, and the optimiser's cost estimates — shared
				across every profile on this account.
			</p>
		</div>
		{#if accountError}
			<p class="error">{accountError}</p>
		{/if}
		<button type="submit" class="btn btn-secondary" disabled={savingAccount}>
			{savingAccount ? 'Saving…' : 'Save currency'}
		</button>
	</form>

	<section class="card security-section">
		<h2>Password and sessions</h2>
		<form onsubmit={handleChangePassword}>
			<h3>Change password</h3>
			<div class="field">
				<label for="current-password">Current password</label>
				<input
					id="current-password"
					type="password"
					autocomplete="current-password"
					required
					bind:value={currentPassword}
				/>
			</div>
			<div class="field">
				<label for="new-password">New password</label>
				<input
					id="new-password"
					type="password"
					autocomplete="new-password"
					minlength="8"
					required
					bind:value={newPassword}
				/>
				<p class="muted field-note">At least 8 characters.</p>
			</div>
			<div class="field">
				<label for="confirm-password">New password again</label>
				<input
					id="confirm-password"
					type="password"
					autocomplete="new-password"
					minlength="8"
					required
					bind:value={confirmPassword}
				/>
			</div>
			{#if passwordError}
				<p class="error">{passwordError}</p>
			{/if}
			{#if passwordMessage}
				<p class="success-text" role="status">{passwordMessage}</p>
			{/if}
			<button type="submit" class="btn btn-secondary" disabled={changingPassword}>
				{changingPassword ? 'Changing…' : 'Change password'}
			</button>
		</form>

		<div class="sessions">
			<h3>Other devices</h3>
			<p class="muted">
				Signs out everywhere you're logged in except here, for example after losing a phone.
				API keys keep working; revoke those separately.
			</p>
			{#if sessionsError}
				<p class="error">{sessionsError}</p>
			{/if}
			{#if sessionsMessage}
				<p class="success-text" role="status">{sessionsMessage}</p>
			{/if}
			<button type="button" class="btn btn-secondary" onclick={handleSignOutOthers} disabled={signingOutOthers}>
				{signingOutOthers ? 'Signing out…' : 'Sign out other devices'}
			</button>
		</div>
	</section>

	<section class="card data-section">
		<h2>Your data</h2>
		<p class="muted">
			Download a copy of everything stored about your account, as a JSON file: profiles, diary,
			meal plans, recipes, collections, weight log and settings.
		</p>
		{#if exportError}
			<p class="error">{exportError}</p>
		{/if}
		<button type="button" class="btn btn-secondary" onclick={handleExport} disabled={exporting}>
			{exporting ? 'Preparing…' : 'Download my data'}
		</button>

		{#if !showDelete}
			<p class="delete-toggle">
				<button type="button" class="btn btn-secondary" onclick={() => (showDelete = true)}>
					Delete my account…
				</button>
			</p>
		{:else}
			<form class="delete-form" onsubmit={handleDeleteAccount}>
				<h3>Delete my account</h3>
				<p>
					This permanently deletes your account, every household profile, and all your diary,
					meal plans, recipes, collections and settings. It can't be undone. Download your data
					first if you want a copy.
				</p>
				<p class="muted">
					If you shared a recipe and someone logged it, their entry keeps its ingredients and
					amounts but loses the recipe's name.
				</p>
				<div class="field">
					<label for="delete-password">Enter your password to confirm</label>
					<input
						id="delete-password"
						type="password"
						autocomplete="current-password"
						required
						bind:value={deletePassword}
					/>
				</div>
				{#if deleteError}
					<p class="error">{deleteError}</p>
				{/if}
				<div class="form-actions">
					<button type="submit" class="btn btn-danger" disabled={deletingAccount || !deletePassword}>
						{deletingAccount ? 'Deleting…' : 'Delete my account permanently'}
					</button>
					<button
						type="button"
						class="btn btn-secondary"
						onclick={() => {
							showDelete = false;
							deletePassword = '';
							deleteError = null;
						}}
					>
						Cancel
					</button>
				</div>
			</form>
		{/if}
	</section>

	<section class="card meals-section">
		<h2>Meals</h2>
		<p class="muted field-note">
			The meals your diary and meal plan are split into, in this order, for everyone on this account.
			Add your own, such as "Pre-workout", and say which built-in meal it is like, so suggestions fit.
			Built-in meals can be moved but not renamed or deleted.
		</p>
		{#if mealsError}
			<p class="error">{mealsError}</p>
		{/if}
		<ul class="meal-list">
			{#each mealCategories.list as category, index (category.key)}
				<li>
					{#if renamingMealId !== null && renamingMealId === category.id}
						<form class="inline-form" onsubmit={(e) => saveRename(e, category)}>
							<input type="text" bind:value={renameValue} maxlength="40" aria-label="New name for {category.name}" />
							<button type="submit" class="btn btn-secondary" disabled={mealsBusy || !renameValue.trim()}>Save</button>
							<button type="button" class="btn" onclick={() => (renamingMealId = null)}>Cancel</button>
						</form>
					{:else}
						<span class="meal-name">{category.name}</span>
					{/if}
					<span class="meal-actions">
						{#if !category.builtin}
							<label class="muted">
								like
								<select
									value={category.base_meal}
									disabled={mealsBusy}
									aria-label="Which built-in meal {category.name} is like"
									onchange={(e) => changeBaseMeal(category, e.currentTarget.value as BuiltinMeal)}
								>
									{#each BASE_MEAL_OPTIONS as option (option.value)}
										<option value={option.value}>{option.label}</option>
									{/each}
								</select>
							</label>
							<button type="button" class="btn" disabled={mealsBusy} onclick={() => startRename(category)}>Rename</button>
							<button type="button" class="btn btn-danger" disabled={mealsBusy} onclick={() => startDelete(category)}>
								Delete
							</button>
						{/if}
						<button
							type="button"
							class="btn"
							disabled={mealsBusy || index === 0}
							aria-label="Move {category.name} up"
							onclick={() => moveMeal(index, -1)}>↑</button
						>
						<button
							type="button"
							class="btn"
							disabled={mealsBusy || index === mealCategories.list.length - 1}
							aria-label="Move {category.name} down"
							onclick={() => moveMeal(index, 1)}>↓</button
						>
					</span>
				</li>
				{#if deletingMeal && deletingMeal.key === category.key}
					<li class="meal-delete">
						<form class="inline-form" onsubmit={confirmDelete}>
							<label>
								Move its diary, plan and template entries to
								<select bind:value={deleteMoveTo} required>
									<option value="" disabled>choose a meal</option>
									{#each mealCategories.list.filter((c) => c.key !== category.key) as other (other.key)}
										<option value={other.key}>{other.name}</option>
									{/each}
								</select>
							</label>
							<button type="submit" class="btn btn-danger" disabled={mealsBusy || !deleteMoveTo}>
								Delete {category.name}
							</button>
							<button type="button" class="btn" onclick={() => (deletingMeal = null)}>Cancel</button>
						</form>
					</li>
				{/if}
			{/each}
		</ul>
		<form class="inline-form" onsubmit={addMeal}>
			<input type="text" bind:value={newMealName} maxlength="40" placeholder="e.g. Pre-workout" aria-label="New meal name" />
			<label class="muted">
				like
				<select bind:value={newMealBase} aria-label="Which built-in meal the new meal is like">
					{#each BASE_MEAL_OPTIONS as option (option.value)}
						<option value={option.value}>{option.label}</option>
					{/each}
				</select>
			</label>
			<button type="submit" class="btn btn-secondary" disabled={mealsBusy || !newMealName.trim()}>Add meal</button>
		</form>
	</section>

	<section class="card profile-switcher">
		<h2>Household</h2>
		<p class="muted field-note">
			Each person gets their own bio, dietary requirements, diary, weight log, and meal plan —
			nobody but you needs a login of their own. Recipes and collections stay shared across
			everyone on this account.
		</p>
		<div class="profile-pills">
			{#each profiles as p (p.id)}
				<button
					type="button"
					class="profile-pill"
					class:active={p.id === selectedId}
					onclick={() => selectProfile(p.id)}
				>
					{p.name}
					{#if p.is_account_owner}<span class="muted">(you)</span>{/if}
				</button>
			{/each}
			{#if addingProfile}
				<form class="inline-form add-profile-form" onsubmit={handleAddProfile}>
					<input
						type="text"
						bind:value={newProfileName}
						placeholder="Name"
						aria-label="New family member's name"
					/>
					<button type="submit" class="btn btn-secondary" disabled={creatingProfile || !newProfileName.trim()}>
						{creatingProfile ? 'Adding…' : 'Add'}
					</button>
					<button type="button" class="btn btn-secondary" onclick={() => (addingProfile = false)}>Cancel</button>
				</form>
			{:else}
				<button type="button" class="btn btn-secondary" onclick={() => (addingProfile = true)}>
					+ Add family member
				</button>
			{/if}
		</div>
	</section>

	{#if selected}
		<form class="card profile-form" onsubmit={handleSubmit}>
			<h2>{selected.name}'s details</h2>
			<div class="field">
				<label for="name">Name</label>
				<input id="name" type="text" bind:value={name} required />
			</div>

			<div class="field">
				<label for="sex">Sex</label>
				<select id="sex" bind:value={sex}>
					<option value={null}>Not set</option>
					<option value="female">Female</option>
					<option value="male">Male</option>
				</select>
			</div>

			<div class="field">
				<label for="birth-year">Birth year</label>
				<input id="birth-year" type="number" min="1900" max="2026" bind:value={birthYear} />
			</div>

			<div class="field">
				<label for="activity-level">Activity level</label>
				<select id="activity-level" bind:value={activityLevel}>
					<option value={null}>Not set</option>
					<option value="sedentary">Sedentary</option>
					<option value="light">Lightly active</option>
					<option value="moderate">Moderately active</option>
					<option value="active">Active</option>
					<option value="very_active">Very active</option>
				</select>
			</div>

			<label class="checkbox field">
				<input type="checkbox" bind:checked={isPregnant} />
				Pregnant
			</label>
			<label class="checkbox field">
				<input type="checkbox" bind:checked={isLactating} />
				Lactating
			</label>

			<div class="field">
				<label for="weight">Weight (kg)</label>
				<input id="weight" type="number" step="any" min="0" bind:value={weightKg} />
			</div>
			<div class="field">
				<label for="height">Height (cm)</label>
				<input id="height" type="number" step="any" min="0" bind:value={heightCm} />
			</div>

			<p class="muted">
				Sex and pregnancy/lactation status are used to select the right reference values when
				checking this person's diary against nutrient targets. Weight, height, sex, birth year, and
				activity level together are used to calculate their daily calorie target (Mifflin-St Jeor) —
				all five are needed for that; anything missing just means no calorie target shows up.
			</p>

			<fieldset class="field goals-field">
				<legend>Goals</legend>
				<p class="muted">
					Pick as many as apply — check order sets priority (first checked matters most when goals
					pull in different directions).
				</p>
				{#each GOAL_OPTIONS as g (g.value)}
					{@const rank = goals.indexOf(g.value)}
					<label class="goal-checkbox">
						<input
							type="checkbox"
							checked={goals.includes(g.value)}
							onchange={(e) => toggleGoal(g.value, e.currentTarget.checked)}
						/>
						{g.label}
						{#if rank !== -1}
							<span class="muted">(priority {rank + 1})</span>
						{/if}
					</label>
				{/each}
			</fieldset>

			{#if vocabulary}
				<div class="field">
					<label for="dietary-pattern">Dietary pattern</label>
					<select id="dietary-pattern" bind:value={dietaryPattern}>
						<option value={null}>Not set</option>
						{#each vocabulary.dietary_patterns as p (p.key)}
							<option value={p.key}>{p.label}</option>
						{/each}
					</select>
					<p class="muted field-note">
						Why this exists: this pattern is applied as a hard exclusion everywhere foods are
						suggested for this profile — search, recipes, meal planning, the optimiser — so a
						vegan profile never gets shown meat, dairy, or egg. It's checked against each food's
						name (see the allergies section below for why that's not the same as a verified
						ingredient list).
					</p>
				</div>
			{/if}

			{#if error}
				<p class="error">{error}</p>
			{/if}
			{#if saved}
				<p class="success-text">Saved. The instrument has updated its records.</p>
			{/if}

			<div class="form-actions">
				<button type="submit" class="btn btn-primary" disabled={saving}>
					{saving ? 'Saving…' : 'Save'}
				</button>
				{#if !selected.is_account_owner}
					<button type="button" class="btn btn-danger" onclick={handleDeleteProfile} disabled={deleting}>
						{deleting ? 'Deleting…' : 'Delete profile'}
					</button>
				{/if}
			</div>
		</form>

		{#if constraintsError}
			<p class="error">{constraintsError}</p>
		{/if}

		{#if vocabulary}
			<section class="card constraint-section">
				<h2>Health conditions</h2>
				<p class="muted field-note">
					Why this exists: a shortcut for common conditions, onto the exact same mechanism as
					allergies/intolerances below. Lactose intolerance flags dairy as "avoid" (tolerance is
					often dose-dependent); gluten intolerance/coeliac disease hard-excludes wheat/gluten
					(coeliac disease needs strict avoidance). The rest (type 2 diabetes, hypertension, high
					cholesterol, IBS, kidney disease) have no food-name-based exclusion list this app can
					defend, so they're stored for reference only and never auto-filter anything — but
					checking one of these <strong>does</strong> immediately turn off gap-suggestions,
					meal-optimize, and recipe recommendations everywhere on this profile, the same built-in
					safety guardrail any other stored medical consideration triggers (this app doesn't know
					your prescribed diet's requirements and won't guess). Re-enable them from a suggestion
					panel's own prompt once you've reviewed the disclosure there. This is dietary filtering
					assistance, not medical advice.
				</p>
				<ul class="condition-list">
					{#each vocabulary.conditions as condition (condition.key)}
						<li>
							<label class="condition-checkbox">
								<input
									type="checkbox"
									checked={isConditionSet(condition)}
									disabled={togglingConditionKey === condition.key}
									onchange={(e) => toggleCondition(condition, e.currentTarget.checked)}
								/>
								{condition.label}
								{#if condition.maps_to_tag === null}
									<span class="muted">(reference only — disables recommendations until acknowledged)</span>
								{/if}
							</label>
						</li>
					{/each}
				</ul>
			</section>
		{/if}

		<section class="card constraint-section">
			<h2>Allergies &amp; intolerances</h2>
			<p class="muted field-note">
				Why this exists: an allergy is checked as a <strong>hard exclusion</strong> — matching foods
				are removed from search, recipe, and meal-plan results outright, not just flagged. An
				intolerance defaults the same way, but you can mark it "avoid" instead if you'd rather see
				it flagged than hidden. <strong>Important:</strong> this is a name-based match against USDA's
				food descriptions, not a verified ingredients list — reliable for plain ingredients ("Milk,
				whole"), much less so for packaged products, where the product name often doesn't mention
				every allergen. Always check the actual label. This app cannot replace that.
			</p>
			{#if allergies.length > 0}
				<ul class="constraint-list">
					{#each allergies as c (c.id)}
						<li>
							<span>
								{tagLabel(c.tag)}
								<span class="badge {c.severity === 'hard_exclude' ? 'badge-limiting' : 'badge-estimated'}">
									{c.severity === 'hard_exclude' ? 'excluded' : 'avoid'}
								</span>
								<span class="muted">({c.category})</span>
							</span>
							<button type="button" class="btn btn-danger" onclick={() => removeConstraint(c.id)}>Remove</button>
						</li>
					{/each}
				</ul>
			{/if}
			{#if vocabulary}
				<form class="inline-form" onsubmit={addAllergy}>
					<select bind:value={newAllergyCategory} aria-label="Category">
						<option value="allergy">Allergy</option>
						<option value="intolerance">Intolerance</option>
					</select>
					<select bind:value={newAllergyTag} aria-label="Ingredient">
						<option value="">Choose an ingredient…</option>
						{#each vocabulary.allergen_tags as t (t.key)}
							<option value={t.key}>{t.label}</option>
						{/each}
					</select>
					<select bind:value={newAllergySeverity} aria-label="Severity">
						<option value="hard_exclude">Hard exclude</option>
						<option value="avoid">Avoid (flag only)</option>
					</select>
					<button type="submit" class="btn btn-secondary" disabled={addingAllergy || !newAllergyTag}>
						{addingAllergy ? 'Adding…' : 'Add'}
					</button>
				</form>
			{/if}
		</section>

		<section class="card constraint-section">
			<h2>Religious requirements</h2>
			<p class="muted field-note">
				Why this exists: applied as a hard exclusion, the same as allergies. Real religious dietary
				law involves more than ingredient exclusion — halal and kosher both require a specific
				slaughter method, kosher requires meat/dairy separation, and Jain practice excludes root
				vegetables — none of which can be checked from a food's name. This only enforces the
				ingredient-level subset that's actually checkable; treat it as a starting filter, not a
				certification.
			</p>
			{#if religious.length > 0}
				<ul class="constraint-list">
					{#each religious as c (c.id)}
						<li>
							<span>{tagLabel(c.tag)} <span class="badge badge-limiting">excluded</span></span>
							<button type="button" class="btn btn-danger" onclick={() => removeConstraint(c.id)}>Remove</button>
						</li>
					{/each}
				</ul>
			{/if}
			{#if vocabulary}
				<form class="inline-form" onsubmit={addReligious}>
					<select bind:value={newReligiousTag} aria-label="Requirement">
						<option value="">Choose a requirement…</option>
						{#each vocabulary.religious_requirements as p (p.key)}
							<option value={p.key}>{p.label}</option>
						{/each}
					</select>
					<button type="submit" class="btn btn-secondary" disabled={addingReligious || !newReligiousTag}>
						{addingReligious ? 'Adding…' : 'Add'}
					</button>
				</form>
			{/if}
		</section>

		<section class="card constraint-section">
			<h2>Medical considerations</h2>
			<p class="muted field-note">
				Why this exists: purely for reference — shown back here, never used to filter or exclude
				anything automatically. A condition like "diabetes" or "kidney disease" implies dietary
				rules too individual and clinically-specific for this app to enforce safely; guessing would
				be worse than not trying. If a condition needs a real dietary restriction, add it as an
				allergy/intolerance above using whichever ingredient it actually maps to.
			</p>
			{#if medical.length > 0}
				<ul class="constraint-list">
					{#each medical as c (c.id)}
						<li>
							<span>{c.note}</span>
							<button type="button" class="btn btn-danger" onclick={() => removeConstraint(c.id)}>Remove</button>
						</li>
					{/each}
				</ul>
			{/if}
			{#if medicalAcknowledgement}
				<div class="medical-acknowledgement">
					<p>
						On {formatAcknowledgedOn(medicalAcknowledgement.acknowledged_at)} you confirmed that you understand
						general suggestions don't take this profile's medical conditions into account, so suggestions are
						shown anyway. Withdraw this and suggestions stop until you confirm again.
					</p>
					<button
						type="button"
						class="btn btn-secondary"
						onclick={withdrawMedicalAcknowledgement}
						disabled={withdrawingAcknowledgement}
					>
						{withdrawingAcknowledgement ? 'Withdrawing…' : 'Withdraw this confirmation'}
					</button>
				</div>
			{/if}
			<form class="inline-form" onsubmit={addMedical}>
				<input type="text" bind:value={newMedicalNote} placeholder="e.g. Type 2 diabetes" aria-label="Medical note" />
				<button type="submit" class="btn btn-secondary" disabled={addingMedical || !newMedicalNote.trim()}>
					{addingMedical ? 'Adding…' : 'Add'}
				</button>
			</form>
		</section>

		<section class="card constraint-section">
			<h2>Preferences</h2>
			<p class="muted field-note">
				Why this exists: a place for taste preferences that aren't allergies or requirements ("not a
				fan of cilantro", "trying to cut back on sugar") — informational only, shown on this
				profile, never auto-filtered. For anything you actually want removed from search and recipe
				results, use the allergies/intolerances section above with severity "avoid" instead.
			</p>
			{#if preferences.length > 0}
				<ul class="constraint-list">
					{#each preferences as c (c.id)}
						<li>
							<span>{c.note}</span>
							<button type="button" class="btn btn-danger" onclick={() => removeConstraint(c.id)}>Remove</button>
						</li>
					{/each}
				</ul>
			{/if}
			<form class="inline-form" onsubmit={addPreference}>
				<input
					type="text"
					bind:value={newPreferenceNote}
					placeholder="e.g. Not keen on cilantro"
					aria-label="Preference note"
				/>
				<button type="submit" class="btn btn-secondary" disabled={addingPreference || !newPreferenceNote.trim()}>
					{addingPreference ? 'Adding…' : 'Add'}
				</button>
			</form>
		</section>
	{/if}
{/if}

<style>
	.account-form,
	.profile-form {
		max-width: 32rem;
		margin-bottom: var(--space-5);
	}
	.data-section,
	.security-section {
		max-width: 32rem;
		margin-bottom: var(--space-5);
	}
	.sessions {
		margin-top: var(--space-4);
		padding-top: var(--space-4);
		border-top: 1px solid var(--color-border);
	}
	.delete-toggle {
		margin-top: var(--space-4);
	}
	.delete-form {
		margin-top: var(--space-4);
		padding-top: var(--space-4);
		border-top: 1px solid var(--color-border);
	}
	.profile-switcher {
		max-width: 40rem;
		margin-bottom: var(--space-5);
	}
	.goals-field {
		border: none;
		padding: 0;
		margin: 0 0 var(--space-4);
	}
	.goals-field legend {
		font-weight: 600;
		padding: 0;
	}
	.goal-checkbox {
		display: flex;
		align-items: center;
		gap: var(--space-2);
		padding: var(--space-1) 0;
	}
	.profile-pills {
		display: flex;
		flex-wrap: wrap;
		gap: var(--space-2);
		margin-top: var(--space-3);
	}
	.profile-pill {
		padding: var(--space-2) var(--space-3);
		border-radius: var(--radius-full);
		border: 1px solid var(--color-border);
		background: var(--color-surface);
		color: var(--color-text);
		display: flex;
		align-items: center;
		gap: var(--space-1);
	}
	.profile-pill.active {
		border-color: var(--color-primary);
		background: var(--color-primary-subtle);
		color: var(--color-primary);
		font-weight: var(--font-weight-medium);
	}
	.add-profile-form {
		margin-top: 0;
	}
	.form-actions {
		display: flex;
		gap: var(--space-3);
		align-items: center;
	}
	.checkbox {
		display: flex;
		flex-direction: row;
		align-items: center;
		gap: var(--space-2);
	}
	.field-note {
		margin-top: var(--space-1);
	}
	.constraint-section {
		max-width: 40rem;
		margin-bottom: var(--space-4);
	}
	.constraint-list {
		list-style: none;
		padding: 0;
		margin: var(--space-3) 0;
	}
	.constraint-list li {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: var(--space-2);
		padding: var(--space-2) 0;
		border-bottom: 1px solid var(--color-border);
	}
	.constraint-list li:last-child {
		border-bottom: none;
	}
	.meals-section {
		max-width: 40rem;
		margin-bottom: var(--space-4);
	}
	.meal-list {
		list-style: none;
		padding: 0;
		margin: var(--space-3) 0;
	}
	.meal-list li {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		justify-content: space-between;
		gap: var(--space-2);
		padding: var(--space-2) 0;
		border-bottom: 1px solid var(--color-border);
	}
	.meal-list li:last-child {
		border-bottom: none;
	}
	.meal-actions {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: var(--space-2);
	}
	.meal-delete {
		background: var(--color-surface-muted, transparent);
	}
	.medical-acknowledgement {
		margin: var(--space-3) 0;
		padding: var(--space-3);
		border: 1px solid var(--color-border);
		border-radius: var(--radius-md, 6px);
	}
	.medical-acknowledgement p {
		margin: 0 0 var(--space-2);
	}
	.condition-list {
		list-style: none;
		padding: 0;
		margin: var(--space-3) 0;
	}
	.condition-checkbox {
		display: flex;
		align-items: center;
		gap: var(--space-2);
		padding: var(--space-1) 0;
	}
	.inline-form {
		display: flex;
		flex-wrap: wrap;
		gap: var(--space-2);
		margin-top: var(--space-3);
	}
	.inline-form select,
	.inline-form input {
		width: auto;
		flex: 1 1 10rem;
	}
</style>
