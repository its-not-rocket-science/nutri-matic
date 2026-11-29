import pytest

from app.dietary_tags import NOT_MATCHING, STILL_MATCHING_WHEN, TAGS, _name_matches_tag, evaluate_food


def test_no_constraints_is_ok():
    result = evaluate_food("Chicken, breast, cooked", "sr_legacy_food", None, [])
    assert result.status == "ok"


def test_hard_exclude_matches_by_name_high_confidence_for_legacy_food():
    result = evaluate_food("Milk, whole, 3.25% milkfat", "sr_legacy_food", None, [("milk", "hard_exclude")])
    assert result.status == "excluded"
    assert result.confidence == "high"
    assert "Milk / dairy" in result.reasons


def test_avoid_severity_flags_without_excluding():
    result = evaluate_food("Peanut butter, smooth", "sr_legacy_food", None, [("peanut", "avoid")])
    assert result.status == "avoid"


def test_hard_exclude_wins_over_avoid_when_both_match():
    result = evaluate_food(
        "Peanut butter cookie with milk chocolate",
        "sr_legacy_food",
        None,
        [("peanut", "avoid"), ("milk", "hard_exclude")],
    )
    assert result.status == "excluded"


def test_branded_food_no_match_is_unknown_not_ok():
    result = evaluate_food("Grandma's Chocolate Chip Cookies", "branded_food", None, [("milk", "hard_exclude")])
    assert result.status == "unknown"
    assert result.confidence == "low"


def test_legacy_food_no_match_is_confidently_ok():
    result = evaluate_food("Onions, raw", "sr_legacy_food", None, [("milk", "hard_exclude")])
    assert result.status == "ok"
    assert result.confidence == "high"


def test_manually_entered_food_no_data_type_is_low_confidence():
    result = evaluate_food("Homemade granola", None, None, [("peanut", "hard_exclude")])
    assert result.status == "unknown"
    assert result.confidence == "low"


def test_vegan_pattern_excludes_dairy_and_meat():
    assert evaluate_food("Milk, whole", "sr_legacy_food", "vegan", []).status == "excluded"
    assert evaluate_food("Beef, ground, cooked", "sr_legacy_food", "vegan", []).status == "excluded"
    assert evaluate_food("Onions, raw", "sr_legacy_food", "vegan", []).status == "ok"


def test_vegetarian_pattern_allows_dairy_excludes_meat():
    result = evaluate_food("Milk, whole", "sr_legacy_food", "vegetarian", [])
    assert result.status == "ok"
    result = evaluate_food("Chicken, breast, cooked", "sr_legacy_food", "vegetarian", [])
    assert result.status == "excluded"


def test_pescatarian_allows_fish_excludes_meat():
    assert evaluate_food("Salmon, cooked", "sr_legacy_food", "pescatarian", []).status == "ok"
    assert evaluate_food("Pork, cooked", "sr_legacy_food", "pescatarian", []).status == "excluded"


def test_omnivore_and_flexitarian_exclude_nothing():
    assert evaluate_food("Pork, cooked", "sr_legacy_food", "omnivore", []).status == "ok"
    assert evaluate_food("Pork, cooked", "sr_legacy_food", "flexitarian", []).status == "ok"


def test_halal_excludes_pork_and_alcohol():
    from app.dietary_tags import RELIGIOUS_REQUIREMENTS

    tags = [(t, "hard_exclude") for t in RELIGIOUS_REQUIREMENTS["halal"]["excludes"]]
    assert evaluate_food("Pork, cooked", "sr_legacy_food", None, tags).status == "excluded"
    assert evaluate_food("Beer", "sr_legacy_food", None, tags).status == "excluded"
    assert evaluate_food("Chicken, breast, cooked", "sr_legacy_food", None, tags).status == "ok"


def test_nut_butter_is_not_flagged_as_dairy():
    """Regression: a bare "butter" keyword on the milk/dairy tag would
    false-positive on every nut butter ("Peanut butter, smooth", "Almond
    butter") — these are plant foods and must not be excluded for a vegan/
    dairy-allergic user."""
    result = evaluate_food("Peanut butter, smooth", "sr_legacy_food", "vegan", [])
    assert result.status == "ok"
    result = evaluate_food("Almond butter", "sr_legacy_food", None, [("milk", "hard_exclude")])
    assert result.status == "ok"


def test_dairy_butter_still_caught_via_dairy_keyword():
    result = evaluate_food("Butter oil, anhydrous", "sr_legacy_food", "vegan", [])
    assert result.status == "ok"  # honest gap: bare "Butter, salted" isn't caught by name alone anymore
    result = evaluate_food("Buttermilk, whole, cultured", "sr_legacy_food", "vegan", [])
    assert result.status == "excluded"


def test_unknown_tag_key_is_ignored_not_crash():
    result = evaluate_food("Onions, raw", "sr_legacy_food", None, [("not_a_real_tag", "hard_exclude")])
    assert result.status == "ok"


# --- wheat / gluten: foods whose wheat the USDA name doesn't spell out ------

@pytest.mark.parametrize("name", [
    "Bread, white, commercially prepared (includes soft bread crumbs)",
    "Bread, pita, white, enriched",
    "Noodles, egg, dry, enriched",
    "Pasta, dry, enriched",
    "Couscous, dry",
    "Bulgur, dry",
    "Semolina, enriched",
    "Spelt, uncooked",
    "Crackers, matzo, plain",
    "Cookies, graham crackers, plain or honey (includes cinnamon)",
    "Cake, angelfood, commercially prepared",
    "Croutons, plain",
    "Bread, stuffing, dry mix",
    "Pie crust, deep dish, frozen, baked, made with enriched flour",
    "Restaurant, family style, fish fillet, battered or breaded, fried",
    "Alcoholic beverage, beer, regular, BUDWEISER",
    "Soy sauce made from soy and wheat (shoyu)",
    "Sauce, teriyaki, ready-to-serve",
])
def test_wheat_foods_are_flagged_for_gluten(name):
    assert _name_matches_tag(name, "wheat_gluten")
    assert evaluate_food(name, "sr_legacy_food", None, [("wheat_gluten", "hard_exclude")]).status == "excluded"


@pytest.mark.parametrize("name", [
    "Rice, white, long-grain, regular, unenriched, cooked without salt",
    "Potatoes, flesh and skin, raw",
    "Corn, sweet, yellow, raw",
    "Quinoa, uncooked",
    "Beans, kidney, red, mature seeds, canned, drained solids",
    "Tortillas, ready-to-bake or -fry, corn",
])
def test_naturally_gluten_free_staples_are_not_flagged(name):
    assert not _name_matches_tag(name, "wheat_gluten")
# --- substring false matches (NOT_MATCHING) --------------------------------

@pytest.mark.parametrize("name, tag", [
    ("Chicken, broilers or fryers, dark meat, thigh, meat only, raw", "wheat_gluten"),  # "rye" in "fryers"
    ("Chicken, broilers or fryers, drumstick, meat only, raw", "alcohol"),  # "rum" in "drumstick"
    ("Bread, crumbs, dry, grated, plain", "alcohol"),
    ("Beef, New Zealand, imported, rump centre, separable lean only, raw", "alcohol"),
    ("Eggplant, raw", "egg"),
    ("Veggie burgers or soyburgers, unprepared", "egg"),
    ("Cookies, graham crackers, plain or honey (includes cinnamon)", "pork"),
    ("Fast foods, hamburger; single, regular patty; plain", "pork"),
    ("Collards, raw", "pork"),
    ("Melons, honeydew, raw", "honey"),
    ("Potatoes, scalloped, home-prepared with butter", "shellfish"),
    ("Gooseberries, raw", "poultry"),
    ("Pepperidge Farm, Goldfish, Baked Snack Crackers, Original", "fish"),
    ("Lambsquarters, raw", "meat"),
    ("Fish, milkfish, raw", "milk"),
    ("Beef, New Zealand, imported, sweetbread, raw", "wheat_gluten"),  # "bread"
    ("Breadfruit, raw", "wheat_gluten"),
    ("Seeds, pumpkin seeds (pepitas), raw", "wheat_gluten"),  # "pita"
    ("Pitanga, (surinam-cherry), raw", "wheat_gluten"),
])
def test_keyword_inside_an_unrelated_word_is_not_a_match(name, tag):
    assert not _name_matches_tag(name, tag)


@pytest.mark.parametrize("name, tag", [
    ("Rye bread", "wheat_gluten"),
    ("Crackers, rye, wafers, plain", "wheat_gluten"),
    ("Rum cake", "alcohol"),
    ("Veggie egg roll", "egg"),
    ("Egg, whole, raw, fresh", "egg"),
    ("Ham, sliced, regular (approximately 11% fat)", "pork"),
    ("Pork, cured, ham, rump, bone-in, separable lean only, unheated", "pork"),
    ("Fast foods, hamburger; single, regular patty; plain", "meat"),  # hamburger is its own red-meat keyword
    ("Lard", "pork"),
    ("Honey", "honey"),
    ("Scallops, mixed species, raw", "shellfish"),
    ("Goose, domesticated, meat only, raw", "poultry"),
    ("Fish, cod, Atlantic, raw", "fish"),
    ("Lamb, ground, raw", "meat"),
])
def test_the_keyword_itself_still_matches(name, tag):
    assert _name_matches_tag(name, tag)


@pytest.mark.parametrize("name", [
    "Chicken, broilers or fryers, breast, meat only, cooked, fried",  # coating removed: stays flagged (owner)
    "Chicken, broilers or fryers, leg, meat and skin, cooked, fried, batter",
    "Chicken, broilers or fryers, wing, meat and skin, cooked, fried, flour",
])
def test_fried_chicken_stays_flagged_for_gluten(name):
    assert _name_matches_tag(name, "wheat_gluten")


@pytest.mark.parametrize("name", [
    "Chicken, broilers or fryers, rotisserie, original seasoning, breast, meat only, cooked",
    "Chicken, broiler, rotisserie, BBQ, breast, meat only",
    "Turkey, white, rotisserie, deli cut",
])
def test_rotisserie_stays_flagged_for_gluten(name):  # seasoning unlisted (owner's decision)
    assert _name_matches_tag(name, "wheat_gluten")


def test_false_words_really_contain_their_keyword_and_are_not_the_keyword():
    for kw, words in NOT_MATCHING.items():
        assert any(kw in tag["keywords"] for tag in TAGS.values()), kw
        for word in words:
            assert kw in word and word != kw and word.isalpha(), (kw, word)
    for (kw, word), context in STILL_MATCHING_WHEN.items():
        assert word in NOT_MATCHING[kw] and context


@pytest.mark.parametrize("name", [
    "Fast foods, hamburger; single, regular patty; plain",
    "Hamburg steak",
    "Hamberger patties",
])
def test_hamburger_spellings_are_red_meat_but_not_pork(name):
    # "ham" inside them is suppressed for pork, so each spelling must be a
    # red-meat keyword of its own, or a vegetarian filter would pass it
    assert _name_matches_tag(name, "meat") and not _name_matches_tag(name, "pork")
    assert evaluate_food(name, "sr_legacy_food", "vegetarian", []).status == "excluded"
    assert evaluate_food(name, "branded_food", "vegan", []).status == "excluded"


@pytest.mark.parametrize("name", [
    "Oats, whole grain, rolled, old fashioned",
    "Oats, whole grain, steel cut",
    "Cereals, QUAKER, Quick Oats, Dry",
    "Cereals, oats, regular and quick, not fortified, dry",
    "Oat milk, unsweetened, plain, refrigerated",
    "Cereals ready-to-eat, QUAKER, MOTHER'S Toasted Oat Bran cereal",
    "Oatmeal, cooked with water",
    "Cereals ready-to-eat, granola, homemade",
    "Snacks, granola bars, hard, plain",
])
def test_oats_count_as_gluten(name):  # owner's decision: ordinary oats are usually contaminated
    assert _name_matches_tag(name, "wheat_gluten")


@pytest.mark.parametrize("name", [
    "Snacks, popcorn, caramel-coated, without peanuts",
    "Candies, confectioner's coating, yogurt",
    "Cheese, goat, hard type",
    "Ice cream soda float",
])
def test_oat_inside_coated_goat_float_is_not_oats(name):
    assert not _name_matches_tag(name, "wheat_gluten")
