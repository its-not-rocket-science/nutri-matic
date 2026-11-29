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
    ("chicken breasts", "sliced into strips"),
])
def test_the_weight_and_the_matched_food_agree_on_cooked(name, note):
    # A cooked weight only with the cooked food row, a raw weight only with
    # the raw one: mixing them misstates the chicken's nutrients.
    from app.stock_recipes.food_matching import normalise_ingredient_name, preparation_state

    state, _ = preparation_state(normalise_ingredient_name(name), note)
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
