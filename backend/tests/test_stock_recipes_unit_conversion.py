"""Count-to-gram conversion for stock-recipe ingredient lines."""

import pytest

from app.stock_recipes.ingredient_parser import parse_ingredient_line
from app.stock_recipes.unit_conversion import convert


def test_exact_mass_units_need_no_assumption():
    result = convert(250, "g", "rice")
    assert (result.grams, result.confidence, result.assumptions) == (250, "exact", None)


@pytest.mark.parametrize("name", ["chicken breasts", "chicken breast", "large chicken breasts", "chicken breast fillets"])
def test_a_raw_chicken_breast_weighs_150_g(name):
    result = convert(2, None, name)
    assert result.grams == 300 and result.confidence == "measured"
    assert result.assumptions == {"unit_weight_g": 150.0, "source": "ingredient_specific_table"}


@pytest.mark.parametrize("name, note", [
    ("chicken breasts", "cooked and sliced"),
    ("cooked chicken breasts", None),
    ("chicken breasts", "boiled"),
    ("chicken breasts", "grilled"),
    ("chicken breasts", "roasted"),
    ("grilled chicken breasts", None),
    ("chicken breasts", "baked"),
])
def test_a_cooked_chicken_breast_count_uses_the_cooked_yield(name, note):
    result = convert(2, None, name, note)
    assert result.grams == pytest.approx(219.0)  # 2 x 150 g x 0.73
    assert result.assumptions["raw_unit_weight_g"] == 150.0
    assert result.assumptions["cooked_yield"] == 0.73


@pytest.mark.parametrize("name, note", [
    ("chicken breasts", "cooked and sliced"),
    ("cooked chicken breasts", None),
    ("chicken breasts", "boiled"),
    ("chicken breasts", "grilled"),
    ("chicken breasts", "roasted"),
    ("grilled chicken breasts", None),
    ("chicken breasts", "raw"),
    ("chicken breasts", "sliced into strips"),
    ("large chicken breasts", "grilled"),
    ("small chicken breasts", "roasted"),
    ("large chicken breasts", "cooked"),
    ("large chicken breasts", None),
    ("chicken breasts", "baked"),
    ("chicken breasts", "fried"),
    ("chicken breasts", "poached"),
])
def test_the_weight_and_the_matched_food_agree_on_cooked(name, note):
    # A cooked weight only with the cooked food row, a raw weight only with
    # the raw one: mixing them misstates the chicken's nutrients.
    from app.stock_recipes.food_matching import normalise_ingredient_name, preparation_state

    state, _ = preparation_state(normalise_ingredient_name(name), note, name)
    weighed_cooked = "cooked_yield" in convert(2, None, name, note).assumptions
    assert weighed_cooked == (state == "cooked_boiled")


def test_a_preparation_note_without_cooking_keeps_the_raw_weight():
    note = "visible skin and fat removed, sliced into strips"
    assert convert(3, None, "chicken breasts", note).grams == 450


def test_foods_without_a_cooked_yield_ignore_the_note():
    assert convert(2, None, "chicken thighs", "cooked").grams == 240


def test_unknown_bare_counts_are_not_guessed():
    assert convert(3, None, "lengths of kombu") is None


def test_the_recipe_line_reaches_the_conversion_with_its_note():
    parsed = parse_ingredient_line("2 chicken breasts, cooked and sliced")
    result = convert(parsed.normalised_quantity, parsed.unit, parsed.name, parsed.prep_note)
    assert result.grams == pytest.approx(219.0)


@pytest.mark.parametrize("line, grams, food", [
    ("2 aubergines, sliced", 500, "Eggplant, raw"),
    ("10 fresh basil leaves", 5, "Basil, fresh"),
    ("12 cannelloni tubes", 96, "Pasta, dry, enriched"),
    ("6 lasagne sheets", 102, "Pasta, dry, enriched"),
    ("2 kipper fillets", 200, "Fish, herring, Atlantic, kippered"),
    ("2 lettuce leaves", 20, "Lettuce, green leaf, raw"),
    ("2 wholemeal wraps", 110, "Tortillas, ready-to-bake or -fry, whole wheat"),
    ("4 wholemeal buns", 240, "Rolls, hamburger or hot dog, whole wheat"),
    ("6 sheets filo pastry", 240, "Phyllo dough"),
])
def test_counted_items_have_a_weight_and_a_reviewed_food(line, grams, food):
    from app.stock_recipes.food_matching import _ALIAS_PATTERNS, _find_in_table, normalise_ingredient_name
    from app.stock_recipes.ingredient_aliases import ALIASES

    parsed = parse_ingredient_line(line)
    assert convert(parsed.normalised_quantity, parsed.unit, parsed.name, parsed.prep_note).grams == pytest.approx(grams)
    assert _find_in_table(normalise_ingredient_name(parsed.name), ALIASES, _ALIAS_PATTERNS).expected_food_name == food


def test_bun_does_not_weigh_a_bunch():
    assert convert(1, None, "bunch of coriander") is None


@pytest.mark.parametrize("line, grams", [
    ("1 tbsp fresh parsley, chopped", 3.8),
    ("2 tbsp fresh basil, chopped", 5.4),
    ("1 tbsp fresh coriander, chopped", 3.8),
    ("1 tbsp fresh ginger, grated", 6.0),
    ("1 tsp fresh thyme leaves", 0.8),
    ("1 tsp dried oregano", 1.0),
    ("1 tsp thyme", 1.0),
    ("1 tsp ground cumin", 2.1),
    ("1 tsp smoked paprika", 2.3),
    ("1 tsp turmeric", 3.0),
    ("1 tsp ground ginger", 1.8),
    ("1 tsp freshly ground black pepper", 2.3),
])
def test_herb_and_spice_spoons_use_the_usda_household_weights(line, grams):
    parsed = parse_ingredient_line(line)
    result = convert(parsed.normalised_quantity, parsed.unit, parsed.name, parsed.prep_note)
    assert result.grams == pytest.approx(grams, abs=0.06)
    assert result.assumptions["source"] == "density_table"


@pytest.mark.parametrize("name, density", [
    ("brown sugar", 0.93),  # longest keyword wins over "sugar"
    ("icing sugar", 0.56),
    ("rice vinegar", 1.0),  # vinegar, not rice
    ("cornflour", 0.53),  # a keyword may follow other letters
    ("olive oils", 0.92),
])
def test_the_longest_density_keyword_wins(name, density):
    assert convert(1, "tbsp", name).assumptions["density_g_per_ml"] == density


@pytest.mark.parametrize("name", ["boiling water", "buttermilk"])
def test_a_density_keyword_cannot_run_into_following_letters(name):
    assert convert(100, "ml", name).assumptions["source"] == "water_density_fallback"


@pytest.mark.parametrize("line, grams", [
    ("400 g tin kidney beans, drained", 240.0),
    ("2 x 400 g tins kidney beans, drained and rinsed", 480.0),
    ("1  400g tin kidney beans (approx. 240g, drained and rinsed)", 240.0),
    ("400 g tin chickpeas, drained", 240.0),
    ("160 g tin tuna, drained", 112.0),
    ("2 x 160 g tins tuna, drained", 224.0),
    ("400 g tin pineapple chunks, drained", 240.0),
    ("326 g tin sweetcorn, drained", 260.8),
    ("198 g tin sweet corn, drained", 158.4),
])
def test_a_drained_tin_is_weighed_drained(line, grams):
    parsed = parse_ingredient_line(line)
    result = convert(parsed.normalised_quantity, parsed.unit, parsed.name, parsed.prep_note)
    assert result.grams == pytest.approx(grams)
    assert result.assumptions["source"] == "drained_tin_table"


@pytest.mark.parametrize("line", [
    "100 g tin chickpeas, drained and mashed",  # not a tin size: already the drained amount
    "240 g chickpeas, drained",  # no tin
    "400 g tin chopped tomatoes",  # not drained
    "400 g tin black beans, drained",  # matches a solids-and-liquids row at full tin weight
])
def test_other_weighed_lines_stay_exact(line):
    parsed = parse_ingredient_line(line)
    result = convert(parsed.normalised_quantity, parsed.unit, parsed.name, parsed.prep_note)
    assert result.grams == parsed.normalised_quantity and result.confidence == "exact"


@pytest.mark.parametrize("line, food", [
    ("160 g tin tuna, drained", "Fish, tuna, light, canned in water, drained solids (Includes foods for USDA's Food Distribution Program)"),
    ("400 g tin pineapple chunks, drained", "Pineapple, canned, juice pack, drained"),
    ("400 g tin kidney beans, drained", "Beans, kidney, red, mature seeds, canned, drained solids"),
    ("400 g tin chickpeas, drained", "Chickpeas (garbanzo beans, bengal gram), mature seeds, canned, drained solids"),
])
def test_a_drained_tin_matches_a_drained_row(line, food):
    from app.stock_recipes.food_matching import _ALIAS_PATTERNS, _find_in_table, normalise_ingredient_name
    from app.stock_recipes.ingredient_aliases import ALIASES

    parsed = parse_ingredient_line(line)
    assert _find_in_table(normalise_ingredient_name(parsed.name), ALIASES, _ALIAS_PATTERNS).expected_food_name == food


@pytest.mark.parametrize("name", ["tuna steaks", "fresh tuna", "fresh pineapple chunks"])
def test_the_tinned_keys_take_only_the_whole_name(name):
    from app.stock_recipes.food_matching import _ALIAS_PATTERNS, _find_in_table, normalise_ingredient_name
    from app.stock_recipes.ingredient_aliases import ALIASES

    assert _find_in_table(normalise_ingredient_name(name), ALIASES, _ALIAS_PATTERNS) is None


@pytest.mark.parametrize("line", [
    "400 g tin chickpeas",
    "400 g tin chickpeas, drained",
    "400 g tin chickpeas, rinsed",
    "2 x 400 g tins kidney beans",
    "400 g tinned kidney beans, drained and rinsed",
    "400 g canned chickpeas",
    "326 g tin sweetcorn",
    "326 g tin sweetcorn, drained",
    "432 g tin pineapple chunks",
    "432 g tin pineapple chunks, drained",
])
def test_the_weight_and_the_matched_food_agree_on_drained(line):
    # The drained weight only with the drained row; the full tin only with
    # the row that includes the liquid.
    from app.stock_recipes.food_matching import normalise_ingredient_name, preparation_state

    parsed = parse_ingredient_line(line)
    state, _ = preparation_state(normalise_ingredient_name(parsed.name), parsed.prep_note, parsed.name)
    weighed_drained = (convert(parsed.normalised_quantity, parsed.unit, parsed.name, parsed.prep_note).assumptions
                       or {}).get("source") == "drained_tin_table"
    assert weighed_drained == (state == "canned_drained")


@pytest.mark.parametrize("line, grams", [
    ("2 tsp salt", 12.0),
    ("1 tsp sea salt", 6.0),
    ("1 tsp garlic salt", 6.0),
    ("1 tbsp sesame seeds", 9.0),
    ("1 tbsp toasted sesame seeds", 9.0),
    ("1 tbsp mixed seeds", 9.0),
    ("1 tsp chia seeds", 3.4),
    ("1 tbsp granola", 7.65),
])
def test_seed_salt_and_granola_spoons_use_their_density(line, grams):
    parsed = parse_ingredient_line(line)
    result = convert(parsed.normalised_quantity, parsed.unit, parsed.name, parsed.prep_note)
    assert result.grams == pytest.approx(grams)
    assert result.assumptions["source"] == "density_table"


@pytest.mark.parametrize("name", ["low-salt soy sauce", "salted caramel sauce", "salt-free stock"])
def test_salt_inside_a_longer_name_is_not_salt(name):
    assert convert(1, "tbsp", name).assumptions["density_g_per_ml"] != 1.2


def test_garlic_salt_matches_salt_not_raw_garlic():
    from app.stock_recipes.food_matching import _ALIAS_PATTERNS, _find_in_table
    from app.stock_recipes.ingredient_aliases import ALIASES

    target = _find_in_table("garlic salt", ALIASES, _ALIAS_PATTERNS)
    assert (target.fdc_id, target.relationship.value) == (173468, "category_proxy")
