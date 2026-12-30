import { api } from './api';
import type { BuiltinMeal, Meal, MealCategory } from './types';

const BUILTINS: MealCategory[] = [
	{ key: 'breakfast', name: 'Breakfast', base_meal: 'breakfast', builtin: true, id: null },
	{ key: 'lunch', name: 'Lunch', base_meal: 'lunch', builtin: true, id: null },
	{ key: 'dinner', name: 'Dinner', base_meal: 'dinner', builtin: true, id: null },
	{ key: 'snack', name: 'Snack', base_meal: 'snack', builtin: true, id: null }
];

let categories = $state<MealCategory[]>(BUILTINS);

/** The account's meals (built-in and custom) in display order, shared by
 * every page that lists or names meals. Starts as the four built-ins, so
 * a page renders straight away; `load()` replaces them with the account's
 * list. */
export const mealCategories = {
	get list(): MealCategory[] {
		return categories;
	},
	get keys(): Meal[] {
		return categories.map((c) => c.key);
	},
	/** "Breakfast", or a custom meal's name. A key no longer on the account
	 * (should not happen: deleting a meal moves its entries) shows as
	 * "Other meal" rather than a raw key. */
	label(key: string): string {
		return categories.find((c) => c.key === key)?.name ?? 'Other meal';
	},
	/** For running text: "today's breakfast", but "today's Pre-workout",
	 * since a custom name is shown as the user typed it. */
	phrase(key: string): string {
		const category = categories.find((c) => c.key === key);
		if (!category) return 'other meal';
		return category.builtin ? category.name.toLowerCase() : category.name;
	},
	baseMeal(key: string): BuiltinMeal | null {
		return categories.find((c) => c.key === key)?.base_meal ?? null;
	},
	set(list: MealCategory[]) {
		categories = list;
	},
	async load() {
		categories = await api.listMealCategories();
	},
	reset() {
		categories = BUILTINS;
	}
};
