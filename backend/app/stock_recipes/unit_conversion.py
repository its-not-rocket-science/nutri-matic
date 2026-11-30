"""Converts a parsed ingredient's quantity+unit to grams.

Nothing in the rest of the app does household-unit conversion — every
existing RecipeIngredient is already in grams (built one food at a time
through the recipe editor, where the user types a gram amount directly).
This module exists purely for the stock-recipe importer, and every
non-exact conversion is provenance-tracked: convert() always returns a
`confidence` tier and, for anything beyond an exact mass unit, a
`conversion_assumptions` dict recording exactly what was assumed — nothing
here is silently guessed.

Confidence tiers:
    "exact"     — g/kg/oz/lb: no assumption made, this is just unit maths.
    "measured"  — a standard volume-to-mass conversion (tsp/tbsp/cup -> ml,
                  then a density either looked up for this specific
                  ingredient or falling back to water's) or a specific
                  ingredient+count unit-weight (e.g. "egg" -> 50g) drawn
                  from commonly published reference figures.
    "estimated" — a generic, not-ingredient-specific unit-weight (e.g. an
                  unrecognised "tin" defaulting to 400g) — the kind of
                  broad approximation prompt section 7 asks to flag as an
                  estimate rather than conceal.

A bare count with no recognisable ingredient-specific or generic weight
(e.g. "3 lengths of X" for an ingredient never seen before) returns None —
never a fabricated number. That ingredient line is then unresolved for
mass, not silently dropped or guessed at (see food_matching.py /
pipeline.py for how an unresolved-for-mass line is handled).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .ingredient_aliases import STATE_WORDS

MASS_UNIT_GRAMS: dict[str, float] = {"g": 1.0, "kg": 1000.0, "oz": 28.3495, "lb": 453.592}
VOLUME_UNIT_ML: dict[str, float] = {"ml": 1.0, "l": 1000.0, "tsp": 5.0, "tbsp": 15.0, "cup": 240.0}

# grams per ml, by ingredient-name keyword — deliberately small and only
# for genuinely different-density staples; anything not listed falls back
# to water's density (1.0 g/ml), which is a reasonable approximation for
# most liquids used by the tsp/tbsp/cup (stock, milk, vinegar, sauces) but
# a poor one for e.g. flour or sugar, which is exactly why those are listed.
DENSITY_G_PER_ML: dict[str, float] = {
    "flour": 0.53,
    "sugar": 0.85,
    "brown sugar": 0.93,
    "icing sugar": 0.56,
    "oil": 0.92,
    "honey": 1.42,
    "butter": 0.96,
    "rice": 0.85,
    "oats": 0.41,
    "grated cheese": 0.4,
    "breadcrumbs": 0.44,
    "cocoa": 0.53,
    "vinegar": 1.0,  # so "rice vinegar" isn't weighed as rice
    # Herbs and spices, from the USDA SR Legacy household measures
    # (food_portion.csv) of the row named in each comment: grams per tsp / 5,
    # or per tbsp / 15. Signed off 2026-11-29.
    "fresh basil": 0.18,  # Basil, fresh: 2 tbsp chopped 5.3 g
    "fresh parsley": 0.25,  # Parsley, fresh: 1 tbsp 3.8 g
    "fresh coriander": 0.25,  # chopped parsley's figure; USDA has loose leaves only
    "fresh dill": 0.25,  # chopped parsley's figure; USDA has sprigs only
    "fresh thyme": 0.16,  # Thyme, fresh: 1 tsp 0.8 g (keeps it off dried thyme)
    "fresh ginger": 0.4,  # Ginger root, raw: 1 tsp 2 g
    "dried basil": 0.14,  # Spices, basil, dried: 1 tsp leaves 0.7 g
    "dried oregano": 0.2,  # Spices, oregano, dried: 1 tsp leaves 1 g
    "dried thyme": 0.2,  # Spices, thyme, dried: 1 tsp leaves 1 g
    "thyme": 0.2,  # a spoon of plain "thyme" is dried
    "dried rosemary": 0.24,  # Spices, rosemary, dried: 1 tsp 1.2 g
    "mixed herbs": 0.2,  # no USDA row; dried thyme and oregano leaves
    "herbes de provence": 0.2,  # no USDA row; dried thyme and oregano leaves
    "cumin": 0.42,  # Spices, cumin seed: 1 tsp 2.1 g
    "paprika": 0.46,  # Spices, paprika: 1 tsp 2.3 g
    "turmeric": 0.6,  # Spices, turmeric, ground: 1 tsp 3 g
    "chilli powder": 0.54,  # Spices, chili powder: 1 tsp 2.7 g
    "chili powder": 0.54,
    "chilli flakes": 0.36,  # Spices, pepper, red or cayenne: 1 tsp 1.8 g
    "curry powder": 0.4,  # Spices, curry powder: 1 tsp 2 g
    "garam masala": 0.4,  # no USDA row; curry powder's figure
    "coriander": 0.36,  # Spices, coriander seed (ground): 1 tsp 1.8 g
    "ground ginger": 0.36,  # Spices, ginger, ground: 1 tsp 1.8 g
    "mustard powder": 0.4,  # Spices, mustard seed, ground: 1 tsp 2 g
    "black pepper": 0.46,  # Spices, pepper, black: 1 tsp ground 2.3 g
    "garlic granules": 0.62,  # Spices, garlic powder: 1 tsp 3.1 g
    # Seeds and granola, signed off 2026-11-30.
    "sesame seeds": 0.6,  # Seeds, sesame seeds, whole, dried: 1 tbsp 9 g
    "mixed seeds": 0.6,  # no USDA row; sunflower, pumpkin, sesame, flax kernels 0.54-0.69
    "chia seeds": 0.68,  # no USDA spoon measure; Seeds, flaxseed: 1 tsp whole 3.4 g
    "granola": 0.51,  # Cereals ready-to-eat, granola, homemade: 1 cup 122 g
}

# Densities for an exact ingredient name only. "salt" inside a longer name
# is usually something else ("low-salt soy sauce", "salted butter"), so it
# never matches as a keyword. Signed off 2026-11-30.
DENSITY_WHOLE_NAME_G_PER_ML: dict[str, float] = {
    "salt": 1.2,  # Salt, table: 1 tsp 6 g
    "table salt": 1.2,
    "sea salt": 1.2,
    "garlic salt": 1.2,  # no USDA row; mostly salt, so salt's figure
}

# grams for one unit of a specific ingredient — checked before the generic
# COUNT_UNIT_GRAMS_DEFAULT fallback below. Figures are ordinary published
# reference averages (e.g. USDA/FSA portion-size tables), not from any one
# recipe. Keys are (ingredient-name keyword, unit) — unit is None for a
# bare count ("1 onion", "2 eggs").
INGREDIENT_UNIT_WEIGHTS: dict[tuple[str, str | None], float] = {
    ("onion", None): 110.0,
    ("shallot", None): 40.0,
    ("garlic", "clove"): 5.0,
    ("garlic", "bulb"): 50.0,
    ("egg", None): 50.0,
    ("lemon", None): 60.0,
    ("lime", None): 45.0,
    ("carrot", None): 60.0,
    ("potato", None): 150.0,
    ("tomato", None): 100.0,
    ("courgette", None): 200.0,
    ("pepper", None): 120.0,
    ("chilli", None): 15.0,
    ("chili", None): 15.0,
    ("avocado", None): 150.0,
    ("banana", None): 120.0,
    ("apple", None): 130.0,
    ("celery stick", None): 40.0,
    ("spring onion", None): 15.0,
    ("bay leaf", None): 0.2,
    ("stock cube", None): 10.0,
    ("bread", "slice"): 35.0,
    ("bacon", "slice"): 25.0,
    ("cheese", "slice"): 20.0,
    ("chopped tomatoes", "tin"): 400.0,
    ("plum tomatoes", "tin"): 400.0,
    ("tomatoes", "tin"): 400.0,
    ("beans", "tin"): 400.0,
    ("chickpeas", "tin"): 400.0,
    ("lentils", "tin"): 400.0,
    ("coconut milk", "tin"): 400.0,
    ("tuna", "tin"): 145.0,
    ("sweetcorn", "tin"): 300.0,
    ("butter", "knob"): 15.0,
    ("ginger", "knob"): 15.0,
    # found missing while running the real pipeline against a full FDC
    # catalog — these all matched a real Food fine but had no bare-count
    # weight to convert to grams
    ("leek", None): 150.0,
    ("cucumber", None): 300.0,
    ("bagel", None): 90.0,
    ("crumpet", None): 45.0,
    ("bread roll", None): 60.0,
    ("pitta", None): 65.0,
    ("falafel", None): 20.0,
    ("lettuce leaf", None): 10.0,
    ("chicken thigh", None): 120.0,
    # a raw skinless fillet, a typical UK supermarket size (owner decision,
    # 2026-11-29); "large" is not scaled, as for every entry here
    ("chicken breast", None): 150.0,
    # signed off 2026-11-29; per item as sold (raw, or dried for pasta)
    ("aubergine", None): 250.0,
    ("basil leaf", None): 0.5,
    ("basil leaves", None): 0.5,
    ("cannelloni", None): 8.0,
    ("lasagne sheet", None): 17.0,
    ("kipper", None): 100.0,
    ("lettuce leaves", None): 10.0,
    ("wrap", None): 55.0,  # as a tortilla
    ("buns", None): 60.0,  # as a bread roll; not "bun", which "bunch" contains
    ("wholemeal bun", None): 60.0,
    ("filo pastry", None): 40.0,  # one sheet
    ("beef sirloin steak", None): 200.0,
    ("sirloin steak", None): 200.0,
    ("salmon fillet", None): 150.0,
    ("white fish fillet", None): 150.0,
    ("fish fillet", None): 150.0,
    ("pork chop", None): 180.0,
    ("vegetarian sausage", None): 55.0,
    ("sausage", None): 55.0,
    ("mushroom", None): 15.0,
    ("rasher", None): 25.0,
    ("tortilla wrap", None): 55.0,
    ("tortilla", None): 55.0,
    ("butternut squash", None): 1000.0,
    ("cauliflower", None): 600.0,
    ("orange", None): 130.0,
    ("olive", None): 4.0,
    ("anchovy fillet", None): 4.0,
    ("english muffin", None): 60.0,
    ("muffin", None): 60.0,
    # the unit ends up folded into the name rather than parsed separately
    # for "N garlic cloves" (unit-noun after the ingredient, not before —
    # the parser only strips a *leading* unit token)
    ("garlic cloves", None): 5.0,
    ("stock pot", None): 24.0,  # concentrated jelly stock pot (e.g. Knorr), not a stock cube
}

# Weight of the cooked food per gram raw, for a count the recipe line says
# is cooked ("2 chicken breasts, cooked and sliced"): the unit weights above
# are raw. Grilled or roasted skinless chicken breast loses about a quarter
# of its weight as water.
COOKED_YIELD: dict[str, float] = {
    "chicken breast": 0.73,
}
# A count is weighed cooked exactly when food matching picks the cooked row
# (food_matching.preparation_state), so the weight and the food always
# agree: "2 large chicken breasts, grilled" is both, "2 chicken breasts" neither.


def _matched_cooked(ingredient_name: str, preparation: str | None) -> bool:
    from .food_matching import normalise_ingredient_name, preparation_state

    state, _ = preparation_state(normalise_ingredient_name(ingredient_name), preparation, ingredient_name)
    return state == "cooked_boiled"

# Drained weight per gram of tin, for a tin line the recipe drains ("400 g
# tin kidney beans, drained"). These foods match a drained-solids row, so
# the weight must be the drained contents, not the tin. Fractions are the
# drained weights UK tins declare on the label (signed off 2026-11-30).
# Only a whole number of a standard tin size counts as a tin weight; any
# other stated weight ("100 g tin chickpeas, drained") is taken as the
# drained amount already. Beans with no SR drained row (black, cannellini,
# butter, black-eyed, mixed) match a solids-and-liquids row, so their full
# tin weight is already the right one and they aren't listed.
DRAINED_YIELD: dict[str, tuple[float, tuple[float, ...]]] = {
    "kidney beans": (0.6, (400.0,)),  # 400 g tin, 240 g drained
    "chickpeas": (0.6, (400.0,)),  # 400 g tin, 240 g drained
    "tuna": (0.7, (160.0, 145.0)),  # 160 g tin, 112 g drained
    "pineapple": (0.6, (432.0, 400.0, 227.0)),  # 432 g tin, 260 g drained
    "sweetcorn": (0.8, (326.0, 340.0, 198.0)),  # 326 g tin, 260 g drained
    "sweet corn": (0.8, (326.0, 340.0, 198.0)),
}
# The words food matching reads as a tin and as drained (STATE_WORDS), so a
# tin weighed drained always gets the drained row, and an undrained tin the
# row with its liquid at the full tin weight.
_TIN_WORDS = frozenset(dict(STATE_WORDS)["canned_with_liquid"])
_DRAINED_WORDS = frozenset(dict(STATE_WORDS)["canned_drained"])
_MAX_TINS = 6


def _drained_tin(grams: float, ingredient_name: str, preparation: str | None) -> tuple[float, float] | None:
    """(tin_weight_g, drained_fraction) when the line weighs drained tins."""
    name_words = set(re.findall(r"[a-z]+", ingredient_name.lower()))
    said = name_words | set(re.findall(r"[a-z]+", (preparation or "").lower()))
    if not name_words & _TIN_WORDS or not said & _DRAINED_WORDS:
        return None
    name = ingredient_name.lower()
    for keyword, (fraction, sizes) in DRAINED_YIELD.items():
        if keyword not in name:
            continue
        for size in sizes:
            tins = grams / size
            if 1 <= tins <= _MAX_TINS and abs(tins - round(tins)) < 1e-9:
                return size, fraction
    return None

# generic fallbacks when no ingredient-specific figure above applies —
# broad category averages, always reported with confidence="estimated".
COUNT_UNIT_GRAMS_DEFAULT: dict[str, float] = {
    "tin": 400.0,
    "jar": 350.0,
    "packet": 150.0,
    "clove": 5.0,
    "slice": 30.0,
    "sprig": 2.0,
    "bunch": 75.0,
    "handful": 30.0,
    "pinch": 0.4,
    "stick": 113.0,
    "block": 250.0,
    "head": 600.0,
    "bulb": 50.0,
    "knob": 15.0,
    "dash": 0.6,
    "splash": 5.0,
    "piece": 50.0,
}


@dataclass
class ConversionResult:
    grams: float
    confidence: str  # "exact" | "measured" | "estimated"
    assumptions: dict | None  # None for confidence == "exact"


_DENSITY_PATTERNS = [
    (re.compile(re.escape(keyword) + r"s?(?![a-z])"), DENSITY_G_PER_ML[keyword])
    for keyword in sorted(DENSITY_G_PER_ML, key=len, reverse=True)
]


def _density_for(ingredient_name: str) -> tuple[float, bool]:
    """The longest keyword in the name wins ("brown sugar" over "sugar").
    A keyword can't run into following letters, so "oil" isn't "boiling";
    it may follow them, so "cornflour" is still flour."""
    name = ingredient_name.lower()
    whole = " ".join(re.findall(r"[a-z]+", name))
    if whole in DENSITY_WHOLE_NAME_G_PER_ML:
        return DENSITY_WHOLE_NAME_G_PER_ML[whole], True
    for pattern, density in _DENSITY_PATTERNS:
        if pattern.search(name):
            return density, True
    return 1.0, False  # water's density — a labelled assumption, not a guess


def _ingredient_unit_weight(ingredient_name: str, unit: str | None) -> tuple[str, float] | None:
    """(keyword, grams) for the longest matching keyword, or None."""
    name = ingredient_name.lower()
    best: tuple[str, float] | None = None
    for (keyword, kw_unit), grams in INGREDIENT_UNIT_WEIGHTS.items():
        if kw_unit != unit or keyword not in name:
            continue
        if best is None or len(keyword) > len(best[0]):
            best = (keyword, grams)
    return best


def convert(
    quantity: float, unit: str | None, ingredient_name: str, preparation: str | None = None,
) -> ConversionResult | None:
    """Converts `quantity` `unit`s of `ingredient_name` to grams. Returns
    None if there's no honest way to do so (a bare count with no known
    ingredient-specific or generic unit-weight) — never a fabricated
    figure. `preparation` is the line's preparation note: a count it says
    is cooked uses the cooked weight where COOKED_YIELD has one, and a
    drained tin uses its drained weight where DRAINED_YIELD has one."""
    if unit in MASS_UNIT_GRAMS:
        grams = quantity * MASS_UNIT_GRAMS[unit]
        drained = _drained_tin(grams, ingredient_name, preparation)
        if drained is not None:
            tin_g, fraction = drained
            return ConversionResult(
                round(grams * fraction, 1), "measured",
                {"tin_weight_g": tin_g, "tins": round(grams / tin_g), "drained_fraction": fraction,
                 "source": "drained_tin_table"},
            )
        return ConversionResult(grams, "exact", None)

    if unit in VOLUME_UNIT_ML:
        ml = quantity * VOLUME_UNIT_ML[unit]
        density, ingredient_specific = _density_for(ingredient_name)
        grams = ml * density
        return ConversionResult(
            grams,
            "measured" if ingredient_specific else "estimated",
            {
                "unit_weight_g": VOLUME_UNIT_ML[unit] * density,
                "source": "density_table" if ingredient_specific else "water_density_fallback",
                "density_g_per_ml": density,
            },
        )

    specific = _ingredient_unit_weight(ingredient_name, unit)
    if specific is not None:
        keyword, each = specific
        if keyword in COOKED_YIELD and _matched_cooked(ingredient_name, preparation):
            raw_each = each
            each = round(raw_each * COOKED_YIELD[keyword], 1)
            return ConversionResult(
                quantity * each, "measured",
                {"unit_weight_g": each, "source": "ingredient_specific_table",
                 "raw_unit_weight_g": raw_each, "cooked_yield": COOKED_YIELD[keyword]},
            )
        return ConversionResult(
            quantity * each, "measured",
            {"unit_weight_g": each, "source": "ingredient_specific_table"},
        )

    if unit is not None and unit in COUNT_UNIT_GRAMS_DEFAULT:
        each = COUNT_UNIT_GRAMS_DEFAULT[unit]
        return ConversionResult(
            quantity * each, "estimated",
            {"unit_weight_g": each, "source": "generic_count_default"},
        )

    # a bare count ("2 onions") with no ingredient-specific weight known —
    # honest failure, not a guess
    return None
