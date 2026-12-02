"""Recipe aliases agree with the owner-reviewed canonical foods file."""

import csv
from collections import defaultdict

from app.canonical_foods.csv_schema import CSV_PATH, load_file
import pytest

from app.stock_recipes.food_matching import _ALIAS_PATTERNS, _find_in_table, normalise_ingredient_name
from app.stock_recipes.ingredient_aliases import ALIASES, CANONICAL_PINS, STATE_PINS, VARIANT_PINS, validate_alias_schema

# Aliases whose pin reuses the canonical of a base phrase that is itself
# a canonical alias.
BASE_PHRASE = {
    "cloves garlic": "garlic",
    "tin chopped tomatoes": "chopped tomatoes",
    "tins chopped tomatoes": "chopped tomatoes",
    "salt and pepper": "salt",
    "bran flakes cereal": "bran flakes",
}
def _anchors() -> dict[str, set[tuple[int, str]]]:
    out: dict[str, set[tuple[int, str]]] = defaultdict(set)
    with open(CSV_PATH, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if row["alias_locale"] in ("*", "en-GB"):
                out[row["alias"]].add((int(row["anchor_fdc_id"]), row["anchor_fdc_name"]))
    return out


def test_the_canonical_csv_is_the_reviewed_one():
    assert load_file()  # raises on an unsigned or invalid row


def test_every_canonical_alias_in_the_recipe_table_is_pinned_to_its_anchor():
    anchors = _anchors()
    for key in ALIASES:
        phrase = BASE_PHRASE.get(key, key)
        if phrase not in anchors:
            continue
        assert key in CANONICAL_PINS, f"{key!r} is a canonical alias but is not pinned"
        assert CANONICAL_PINS[key] in anchors[phrase], (
            f"{key!r} pins {CANONICAL_PINS[key]}, not one of the reviewed anchors {sorted(anchors[phrase])}")


def test_pins_are_applied_and_only_to_known_entries():
    anchors = _anchors()
    for key, (fdc_id, name) in {**CANONICAL_PINS, **VARIANT_PINS}.items():
        assert ALIASES[key].fdc_id == fdc_id and ALIASES[key].expected_food_name == name
    assert all(BASE_PHRASE.get(key, key) in anchors for key in CANONICAL_PINS)
    assert not set(CANONICAL_PINS) & set(VARIANT_PINS)
    assert not validate_alias_schema()


def test_multi_state_aliases_pin_the_state_their_phrase_names():
    # no state on the line: the en-GB canonical default (uncooked weight)
    assert CANONICAL_PINS["white rice"][1] == "Rice, white, long-grain, regular, raw, unenriched"
    assert CANONICAL_PINS["brown rice"][1].startswith("Rice, brown, long-grain, raw")
    assert CANONICAL_PINS["spaghetti"][1] == "Pasta, dry, enriched"
    assert CANONICAL_PINS["chickpeas"][1].endswith("canned, drained solids")
    assert CANONICAL_PINS["tomato puree"][1].startswith("Tomato products, canned, paste")


def test_the_previously_wrong_resolutions():
    assert CANONICAL_PINS["fish sauce"] == (174531, "Sauce, fish, ready-to-serve")
    assert "thigh, meat only" in CANONICAL_PINS["chicken thigh"][1]
    assert CANONICAL_PINS["white bread"][1].startswith("Bread, white")
    assert CANONICAL_PINS["pitta"][1] == "Bread, pita, white, enriched"
    assert CANONICAL_PINS["vegetable stock"][1] == "Soup, vegetable broth, ready to serve"
    assert CANONICAL_PINS["olive oil"][1].startswith("Oil, olive")
    assert CANONICAL_PINS["mozzarella"][1].startswith("Cheese, mozzarella")


@pytest.mark.parametrize("name, fdc_id", [
    ("5% fat beef mince", 171790),  # not the bare "beef mince" pin (20% fat)
    ("fat free greek yogurt", 170894),  # not whole-milk Greek yogurt
    ("fat free natural yogurt", 170887),
    ("reduced fat cheddar cheese", 171292),
    ("wholemeal pitta breads", 174916),  # not white pitta
    ("pitta breads", 174915),
    ("coconut milk", 170173),  # not cow's milk
    ("dried egg noodles", 169731),  # not egg
    ("green peppers", 170427),  # not black pepper
    ("beef stock cubes", 171560),  # dry bouillon, not liquid stock
    ("low-salt vegetable stock", 171583),
])
def test_qualified_variants_have_their_own_pin(name, fdc_id):
    assert _find_in_table(name, ALIASES, _ALIAS_PATTERNS).fdc_id == fdc_id


@pytest.mark.parametrize("name, fdc_id", [
    ("large eggs", 171287),
    ("freshly ground black pepper", 170931),
    ("cauliflower florets", 169986),
    ("dried spaghetti", 169736),
])
def test_size_and_form_words_keep_the_pin(name, fdc_id):
    assert _find_in_table(name, ALIASES, _ALIAS_PATTERNS).fdc_id == fdc_id


@pytest.mark.parametrize("name", ["garlic butter", "garlic bread", "cayenne pepper", "beef stock pot"])
def test_other_extra_words_drop_the_pin_and_use_the_search_phrase(name):
    target = _find_in_table(name, ALIASES, _ALIAS_PATTERNS)
    assert target.fdc_id is None and target.food_id is None and target.expected_food_name is None
    assert target.search_phrase


def test_bare_rice_is_uncooked_white_rice_and_matches_only_the_whole_name():
    assert _find_in_table("rice", ALIASES, _ALIAS_PATTERNS).fdc_id == 169756  # was "Rice bran, crude"
    for name in ("rice vinegar", "pudding rice"):
        assert _find_in_table(name, ALIASES, _ALIAS_PATTERNS) is None
    assert _find_in_table("rice noodles", ALIASES, _ALIAS_PATTERNS).fdc_id == 169742  # its own key


@pytest.mark.parametrize("name, fdc_id", [
    ("pasta", 169736), ("small pasta", 169736), ("dried pasta", 169736),
    ("lentils", 172420), ("dried lentils", 172420),
])
def test_pasta_and_lentils_keep_their_pin_with_size_and_form_words(name, fdc_id):
    assert _find_in_table(name, ALIASES, _ALIAS_PATTERNS).fdc_id == fdc_id


@pytest.mark.parametrize("name, fdc_id", [
    ("spinach", 168462), ("cabbage", 169975), ("bulgur wheat", 170688), ("quinoa", 168874),
    ("rice noodles", 169742), ("chicken breast", 171077), ("potatoes", 170026),
])
def test_cooked_form_keys_default_to_raw_or_dry(name, fdc_id):
    assert _find_in_table(name, ALIASES, _ALIAS_PATTERNS).fdc_id == fdc_id


@pytest.mark.parametrize("name", ["baby spinach", "red cabbage", "savoy cabbage", "quinoa flakes", "fresh rice noodles"])
def test_cooked_form_keys_do_not_take_names_with_other_words(name):
    target = _find_in_table(name, ALIASES, _ALIAS_PATTERNS)
    assert target is None or target.search_phrase not in {
        "spinach raw", "cabbage raw", "quinoa uncooked", "rice noodles dry"}


@pytest.mark.parametrize("name", [
    "pasta sauce", "wholewheat pasta", "gluten free pasta", "tomato pasta bake", "fresh pasta", "fresh lentils",
    "lentils in water", "brown lentils", "fresh lasagne sheets", "fresh cannelloni tubes", "fresh cannelloni",
])
def test_pasta_and_lentils_do_not_take_names_with_other_words(name):
    # Left to the canonical and fuzzy tiers, not plain dried pasta/lentils.
    # Fresh lasagne sheets and cannelloni are fresh pasta, not the dried row.
    assert _find_in_table(name, ALIASES, _ALIAS_PATTERNS) is None


def test_bare_potato_is_a_raw_potato_and_matches_only_the_whole_name():
    for name in ("potato", "potatoes"):
        assert _find_in_table(name, ALIASES, _ALIAS_PATTERNS).fdc_id == 170026  # was "Potato flour"
    for name in ("sweet potato", "potato flour", "new potatoes"):
        assert _find_in_table(name, ALIASES, _ALIAS_PATTERNS) is None


@pytest.mark.parametrize("name, expected", [
    ("water", True), ("Boiling water", True), ("ice cubes", True),
    ("watercress", False), ("coconut water", False), ("watermelon", False),
])
def test_water_adds_no_nutrients(name, expected):
    from app.stock_recipes.food_matching import adds_no_nutrients

    assert adds_no_nutrients(name) is expected


# --- preparation state on the recipe line (STATE_PINS) ---------------------

def test_state_pins_are_reviewed_anchors_and_include_the_default():
    anchors = _anchors()
    for key, variants in STATE_PINS.items():
        assert key in ALIASES and ALIASES[key].fdc_id is not None, key
        assert (ALIASES[key].fdc_id, ALIASES[key].expected_food_name) in variants.values(), key  # default is a state
        phrase = {"green lentils": "lentils", "puy lentils": "lentils"}.get(key, key)
        for pin in variants.values():
            assert pin in anchors[phrase] | anchors.get(key, set()), (key, pin)


@pytest.mark.parametrize("name, note, state", [
    ("rice", "cooked", "cooked_boiled"),
    ("rice", None, None),  # the alias's own pin: uncooked
    ("basmati rice", "rinsed", None),  # rinsing doesn't cook it
    ("cooked brown rice", None, "cooked_boiled"),
    ("pasta", "cooked", "cooked_boiled"),
    ("green lentils", "cooked", "cooked_boiled"),
    ("chickpeas", "drained and rinsed", "canned_drained"),
    ("kidney beans", "cooked", "cooked_boiled"),
    ("black beans", "drained", "canned_with_liquid"),  # the only reviewed tinned row
    ("lentils", "cooked and drained", "cooked_boiled"),  # cooked wins over drained
    ("dried egg noodles", None, None),  # no state variants
    ("onion", "chopped", None),
    ("potatoes", "cooked and mashed", "cooked_boiled"),
    ("potatoes", "peeled and diced", None),  # raw default
    ("chicken breasts", "cooked and sliced", "cooked_boiled"),
    ("spinach", "cooked and chopped", "cooked_boiled"),
    ("cabbage", "cooked and chopped", "cooked_boiled"),
    ("bulgur wheat", "cooked", "cooked_boiled"),
    ("quinoa", "cooked", "cooked_boiled"),
    ("rice noodles", "cooked", "cooked_boiled"),
    ("cooked rice noodles", None, "cooked_boiled"),
    # a tin the line doesn't drain is the whole contents (signed off 2026-11-30)
    ("tin chickpeas", None, "canned_with_liquid"),
    ("tins kidney beans", None, "canned_with_liquid"),
    ("tinned chickpeas", None, "canned_with_liquid"),
    ("canned kidney beans", None, "canned_with_liquid"),
    ("tin chickpeas", "drained", "canned_drained"),
    ("tin kidney beans", "rinsed", "canned_drained"),
    ("chickpeas", None, None),  # a weighed amount: the drained default
    ("tin black beans", "drained", "canned_with_liquid"),  # black beans' only tinned row
    ("tin sweetcorn", None, "canned_with_liquid"),
    ("tin sweetcorn", "drained", "canned_drained"),
    ("sweetcorn", None, None),  # a weighed amount: the drained default
    ("tin pineapple chunks", None, "canned_with_liquid"),
    ("tinned pineapple chunks", "drained", "canned_drained"),
    # grilled/roasted are cooked only for chicken breast, whose cooked anchor
    # is grilled (signed off 2026-11-30)
    ("chicken breasts", "grilled", "cooked_boiled"),
    ("chicken breast", "roasted", "cooked_boiled"),
    ("grilled chicken breasts", None, "cooked_boiled"),
    ("potatoes", "roasted", None),  # the cooked potato anchor is boiled
    ("roasted potatoes", None, None),
    ("rice", "grilled", None),
    ("chicken breasts", "baked", "cooked_boiled"),
    ("baked chicken breast", None, "cooked_boiled"),
    ("potatoes", "baked", None),  # the cooked potato anchor is boiled
    ("baked potatoes", None, None),
    ("chicken breasts", "fried", None),  # no reviewed fried anchor
    ("chicken breasts", "poached", None),  # no reviewed poached anchor
    ("baked beans", None, None),  # a food name, not a cooking method
    # size words don't change the food, so they don't stop the state
    ("large chicken breasts", "grilled", "cooked_boiled"),
    ("small chicken breasts", "cooked", "cooked_boiled"),
    ("medium cooked chicken breasts", None, "cooked_boiled"),
    ("large chicken breasts", None, None),
    ("large potatoes", "cooked", "cooked_boiled"),
])
def test_preparation_state(name, note, state):
    from app.stock_recipes.food_matching import normalise_ingredient_name, preparation_state

    assert preparation_state(normalise_ingredient_name(name), note, name)[0] == state


@pytest.mark.parametrize("name", [
    "frozen sweetcorn", "baby sweetcorn", "fresh pineapple chunks",
    # "fresh" is a form word, but not for a key whose default is a tin
    "fresh sweetcorn", "fresh sweet corn", "fresh chickpeas", "fresh butter beans", "fresh chopped tomatoes",
])
def test_the_tinned_keys_do_not_take_fresh_or_other_forms(name):
    target = _find_in_table(normalise_ingredient_name(name), ALIASES, _ALIAS_PATTERNS)
    assert target is None or "canned" not in (target.expected_food_name or "")


def test_a_lead_word_that_is_not_a_state_for_the_food_leaves_the_name_whole():
    from app.stock_recipes.food_matching import preparation_state

    # before grilled/roasted were state words anywhere, "roasted potatoes"
    # went to the canonical and fuzzy tiers whole; it still does
    assert preparation_state("roasted potatoes", None) == (None, "roasted potatoes")


def test_a_size_word_without_a_state_leaves_the_name_whole():
    from app.stock_recipes.food_matching import preparation_state

    assert preparation_state("large chicken breasts", None) == (None, "large chicken breasts")
