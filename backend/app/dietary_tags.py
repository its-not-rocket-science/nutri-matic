"""Controlled vocabulary and matching logic for dietary constraints
(allergies, intolerances, religious requirements, dietary patterns) —
Phase 3's "hard exclusions, soft preferences, unknown suitability" model.

THE HONEST LIMIT OF THIS MODULE, UP FRONT: USDA FoodData Central does not
publish structured allergen or ingredient-category data for any food in
this app — not for Foundation/SR Legacy foods, and (despite branded
products having a real ingredients list on the physical label) not in a
structured, machine-readable form in the branded_food.csv export either.
There is no dataset to look allergens up in.

So this module does the only honest thing available: it matches a food's
*name* against keyword lists for each tag. That is a real signal, but a
limited one, and its reliability varies sharply by dataset:

- Foundation/SR Legacy foods: USDA's own description essentially *is* the
  ingredient ("Milk, whole, 3.25% milkfat"). A name match here is a direct,
  fairly trustworthy signal — tagged "high" confidence below.
- Branded foods: the product name is marketing copy, not an ingredients
  list ("Grandma's Chocolate Chip Cookies" contains milk and egg; the name
  says neither). A name match here is a much weaker signal, and a *miss*
  proves nothing — tagged "low" confidence, and a food with active hard
  exclusions that doesn't match anything by name is still reported
  "unknown", never silently "ok".

This is why medical considerations and free-text preferences are never
auto-enforced (see models.DietaryConstraint's docstring) — there's no
vocabulary to check them against at all, and pretending otherwise would be
actively unsafe for something like an allergy. Nothing in this app should
be read as a substitute for reading the actual label.
"""

from dataclasses import dataclass, field
from typing import Literal

Severity = Literal["hard_exclude", "avoid"]
Confidence = Literal["high", "low"]
SuitabilityStatus = Literal["ok", "avoid", "excluded", "unknown"]

# category -> {label, keywords}. Keys are stored on DietaryConstraint.tag and
# referenced by DIETARY_PATTERNS / RELIGIOUS_REQUIREMENTS below. Keyword
# lists are deliberately simple substring matches (see module docstring for
# why nothing fancier would be more honest) — lowercase, no regex.
TAGS: dict[str, dict] = {
    "peanut": {"label": "Peanut", "keywords": ["peanut"]},
    "tree_nut": {
        "label": "Tree nuts",
        "keywords": [
            "almond", "cashew", "walnut", "pecan", "pistachio", "hazelnut",
            "macadamia", "brazil nut", "pine nut",
        ],
    },
    "milk": {
        "label": "Milk / dairy",
        # deliberately no bare "butter": nut butters ("Peanut butter,
        # smooth", "Almond butter") vastly outnumber dishes where dairy
        # butter is the reason it's in the name, and a false "contains
        # dairy" on every nut butter would be a much worse failure than
        # missing a plain "Butter, salted" entry (still caught via "dairy"/
        # "buttermilk"/"butterfat" below, just not the bare word)
        "keywords": [
            "milk", "cheese", "buttermilk", "butterfat", "cream", "yogurt", "yoghurt", "whey", "casein", "dairy",
        ],
    },
    "egg": {"label": "Egg", "keywords": ["egg"]},
    "soy": {"label": "Soy", "keywords": ["soy", "soya", "tofu", "edamame"]},
    # Grains, then foods whose wheat the name doesn't say. USDA writes
    # "Bread, white", "Noodles, egg", "Couscous, dry", so the grain words
    # alone missed most wheat foods (55 of 81 SR "Bread, ..." rows). These
    # err towards flagging: rice noodles, rice crackers, rice cakes,
    # tamari and gluten-free breads match too, which for a coeliac hard
    # exclusion is the safe failure. Not listed: "bran" (matches "brand"),
    # "cereal" (rice and corn cereals), "tortilla" (corn tortillas; flour
    # tortillas match "flour"), "pie" (matches "puppies", "krispies"; pie
    # crusts match "pie crust"). "flour" also flags rice, corn and nut
    # flours, the safe direction.
    "wheat_gluten": {"label": "Wheat / gluten", "keywords": [
        "wheat", "gluten", "barley", "rye", "malt", "flour", "batter",
        # Oats (owner's decision, 2026-11-29): ordinary oats are usually
        # contaminated with wheat or barley, and in the UK may only be
        # labelled gluten-free when specially produced. Most coeliacs
        # tolerate certified gluten-free oats, but names rarely say so (and
        # "gluten free oats" matches "gluten" anyway), so oats count, and
        # so do the oat foods whose name doesn't say oat ("Cereals
        # ready-to-eat, granola, homemade"). "flapjack" is an oat bar in
        # the UK and a pancake in the US: wheat or oats, gluten either way.
        "oat", "granola", "muesli", "flapjack", "porridge",
        "spelt", "durum", "semolina", "couscous", "bulgur", "farina", "farro", "einkorn", "kamut", "triticale",
        "seitan",
        "bread", "dough", "bagel", "croissant", "muffin", "crumpet", "scone", "brioche", "baguette", "ciabatta",
        "focaccia", "pita", "naan", "chapati", "roti", "matzo", "matzah", "crouton", "panko", "stuffing",
        "pasta", "spaghetti", "macaroni", "noodle", "lasagna", "lasagne", "ravioli", "tortellini", "gnocchi",
        "orzo", "vermicelli", "fettuccine", "linguine", "rigatoni", "penne", "rotini", "fusilli", "udon", "ramen",
        "soba", "dumpling",
        "cracker", "biscuit", "cookie", "wafer", "graham", "pretzel", "cake", "pastry", "pie crust", "doughnut",
        "donut", "waffle", "pizza",
        "beer", "soy sauce", "shoyu", "teriyaki", "gravy",
    ]},
    "fish": {
        "label": "Fish",
        "keywords": ["fish", "salmon", "tuna", "cod", "anchov", "sardine", "halibut", "trout", "tilapia"],
    },
    "shellfish": {
        "label": "Shellfish",
        "keywords": ["shrimp", "prawn", "crab", "lobster", "clam", "oyster", "scallop", "mussel", "shellfish"],
    },
    "sesame": {"label": "Sesame", "keywords": ["sesame", "tahini"]},
    "meat": {
        "label": "Red meat",
        # "hamburg" (covering "hamburger(s)") and "hamberger" are listed
        # themselves: "ham" inside them is a false match for pork
        # (NOT_MATCHING below), but a hamburger or Hamburg steak is still
        # red meat
        "keywords": ["beef", "pork", "lamb", "veal", "bacon", "ham", "hamburg", "hamberger", "sausage", "venison", "goat"],
    },
    "poultry": {"label": "Poultry", "keywords": ["chicken", "turkey", "duck", "goose", "poultry"]},
    "pork": {"label": "Pork", "keywords": ["pork", "bacon", "ham", "prosciutto", "lard", "pepperoni"]},
    "alcohol": {"label": "Alcohol", "keywords": ["beer", "wine", "liquor", "rum", "vodka", "whiskey", "whisky"]},
    "gelatin": {"label": "Gelatin", "keywords": ["gelatin", "gelatine"]},
    "honey": {"label": "Honey", "keywords": ["honey"]},
}

# Whole words in which a keyword appears but means something else: "rye"
# in "fryers" (USDA's "Chicken, broilers or fryers"), "rum" in
# "drumstick", "egg" in "veggie" and "eggplant", "ham" in "graham". A
# keyword hit is ignored only when the whole word containing it (a run of
# letters) is listed here for that keyword; anywhere else it still
# matches, so "Veggie egg roll" still contains egg and "Ham, sliced"
# still contains ham. Built from every distinct word in the catalogue
# that contains a keyword (2026-11-29), listing only words that plainly
# don't contain the tagged ingredient. Ambiguous ones are deliberately
# left matching: a false "contains" is the safe failure here, a false
# "doesn't contain" is not. So brand names, "buckwheat" (buckwheat
# products often contain wheat), plant milks ("almondmilk") and
# "glutenfree" all still match.
NOT_MATCHING: dict[str, frozenset[str]] = {
    "egg": frozenset({
        "veggie", "veggies", "veggi", "vegge", "veggio", "veggiez", "veggic", "veggieburger", "veggieburgers",
        "veggiburger", "veggimeals", "veggimornin", "veggiccine", "veggieland", "veggietales", "veryveggie",
        "goveggies", "beanveggiechili", "veggiemilk",
        "eggplant", "eggplants",
        "reggiano", "reggianno", "reggano", "reggio", "pareggio", "seggiano", "taleggio", "reggie", "reggae",
    }),
    "rye": frozenset({"fryers", "fryer", "koryeo"}),  # but see STILL_MATCHING_WHEN
    "malt": frozenset({"schmaltz", "guatemalteca", "guatemalteco", "amaltheia"}),
    "rum": frozenset({
        "crumb", "crumbs", "crumbed", "crumble", "crumbles", "crumbled", "crumbling", "crumbly", "crumbler",
        "crumblers", "crums", "breadcrumb", "breadcrumbs", "breadcrums", "breadcrumps", "crumpets",
        "drum", "drums", "drumstick", "drumsticks", "drummettes", "drummette", "drumettes", "drummies",
        "drummets", "durum", "rump", "scrumptious", "spectrum", "serum", "instruments", "trump", "trumps",
        "trumpet", "trumpets", "rumble", "grumpy",
    }),
    "wine": frozenset({"swine", "brandywine", "browine", "browines", "winesburg"}),
    "liquor": frozenset({"liquorice"}),
    "beer": frozenset({
        "strawbeery", "strawbeerry", "bluebeery", "blubeerry", "raspbeery", "raspbeeries",
    }),
    "ham": frozenset({
        "graham", "grahams", "grahamz", "grahamfuls", "grahamless", "cinnagraham",
        "hamburger", "hamburgers", "hamburg", "hamberger",
        "champagne", "champignon", "champignons", "champion", "chamomile", "shamrock", "bechamel",
        "muhammara", "muhamarra", "whatchamacallit",
        "hampton", "northampton", "southampton", "hampshire", "champlain", "chatham", "durham", "durhams",
        "birmingham", "gotham", "brigham", "pelham", "burnham", "oldham", "fordham", "abraham",
        "bahama", "bahamas", "northamerica",
    }),
    "lard": frozenset({"collard", "collards", "mallard", "ballard", "ballards", "willard", "pollard", "poulard", "sellards"}),
    "lamb": frozenset({
        "lambsquarters", "lambertz", "lamberton", "lamberti", "lambweston", "lambic", "flambee", "charalambides",
    }),
    "veal": frozenset({"reveal"}),
    "goose": frozenset({"gooseberry", "gooseberries"}),
    "honey": frozenset({
        "honeydew", "honeycrisp", "honeysuckle", "honeywell", "mahoney", "mahoneys", "shoneys", "phoney",
        "honeycutt",
    }),
    "cod": frozenset({
        "code", "codes", "codon", "codito", "coditos", "codos", "chocodile", "chocodate", "chocodates",
        "chocodream", "chocodamia", "crocodile", "crocodiles", "picode", "tacodeli", "muscoda",
    }),
    "tuna": frozenset({"fortuna", "furtuna", "betunados", "aceitunas"}),
    "fish": frozenset({"goldfish", "fisher"}),
    "salmon": frozenset({"salmonberries"}),
    "crab": frozenset({"scrabble", "crabapple", "crabapples", "crabtree", "craberries"}),
    "scallop": frozenset({"scalloped", "escalloped"}),
    "mussel": frozenset({"musselman"}),
    "milk": frozenset({"milkfish"}),
    "cheese": frozenset({"headcheese"}),
    "pecan": frozenset({"pecanwood"}),
    # wheat/gluten food words (spanakopita, yakisoba, crabcakes and the like
    # really are wheat and still match)
    "bread": frozenset({"sweetbread", "sweetbreads", "breadfruit", "breadnut", "unbreaded"}),
    "pita": frozenset({
        "pepita", "pepitas", "capital", "capitan", "hospitality", "pitaya", "pitahaya", "pitanga", "papita",
        "papitas", "arepitas", "lupita",
    }),
    # not "rotisserie": USDA's rotisserie chicken and turkey rows are all
    # seasoned or BBQ, with the seasoning unlisted, so for coeliac (a hard
    # exclusion) they stay flagged as possible wheat (owner's decision,
    # 2026-11-29), like fried chicken
    "roti": frozenset({"rotisystems", "protien"}),
    "ramen": frozenset({"sacramento", "nutrament"}),
    "naan": frozenset({"canaan"}),
    "scone": frozenset({"cascone"}),
    "flour": frozenset({"flourish"}),
    "batter": frozenset({"battery", "anybattery"}),
    "granola": frozenset({"ungranola"}),  # a grain-free brand
    # oat groats, brands like "Grandy Oats" and "WOATS" still match
    "oat": frozenset({
        "coat", "coats", "coated", "coateed", "coatng", "coating", "coatings", "coatedseasoned", "uncoated",
        "chocolatecoating", "petticoat", "barnicoat", "coates", "quetzalcoatl",
        "goat", "goats", "gooats", "freshgoat", "simplygoat", "vingoat",
        "float", "floats", "afloat", "boat", "boats", "boatin", "showboat", "steamboat", "airboat", "riverboat",
        "bloater", "debloat", "throat",
        "roatsed", "toatsed", "toatadas", "chocoate", "chocoloate",
    }),
}

# (keyword, false word) -> text that, also present in the name, makes the
# hit count after all. USDA's "Chicken, broilers or fryers, ..., meat
# only, cooked, fried" rows are fried chicken with the coating removed;
# for coeliac (a hard exclusion) they stay flagged, as they always were
# (owner's decision, 2026-11-29).
STILL_MATCHING_WHEN: dict[tuple[str, str], str] = {
    ("rye", "fryers"): "fried",
    ("rye", "fryer"): "fried",
}

# Allergy/intolerance tags offered in the profile UI — a subset of TAGS
# (excludes the animal-product categories, which are pattern/religious
# implementation detail, not something a user picks directly as an allergy).
ALLERGEN_TAGS = [
    "peanut", "tree_nut", "milk", "egg", "soy", "wheat_gluten", "fish", "shellfish", "sesame",
]

DIETARY_PATTERNS: dict[str, dict] = {
    "vegan": {
        "label": "Vegan",
        "excludes": ["meat", "poultry", "pork", "fish", "shellfish", "milk", "egg", "honey", "gelatin"],
    },
    "vegetarian": {
        "label": "Vegetarian",
        "excludes": ["meat", "poultry", "pork", "fish", "shellfish", "gelatin"],
    },
    "pescatarian": {
        "label": "Pescatarian",
        "excludes": ["meat", "poultry", "pork", "gelatin"],
    },
    "flexitarian": {"label": "Flexitarian (mostly plant-based)", "excludes": []},
    "omnivore": {"label": "Omnivore / no pattern", "excludes": []},
}

# Real religious dietary law involves more than ingredient exclusion (halal
# and kosher both require a specific slaughter method; kosher also requires
# meat/dairy separation; Jain practice excludes root vegetables) — none of
# that is verifiable from a food name, so these map only to the
# ingredient-level subset that *can* be checked, and the UI must say so.
RELIGIOUS_REQUIREMENTS: dict[str, dict] = {
    "halal": {"label": "Halal", "excludes": ["pork", "alcohol", "gelatin"]},
    "kosher": {"label": "Kosher", "excludes": ["pork", "shellfish"]},
    "hindu_vegetarian": {
        "label": "Hindu vegetarian",
        "excludes": ["meat", "poultry", "pork", "fish", "shellfish", "egg", "gelatin"],
    },
    "jain": {
        "label": "Jain",
        "excludes": ["meat", "poultry", "pork", "fish", "shellfish", "egg", "gelatin"],
    },
}

# Prompt 3.1: a starter set of health/dietary conditions, deliberately
# reusing DietaryConstraint/dietary_filter.py exactly as-is rather than
# building a parallel system — category and tag are the SAME fields an
# allergy/intolerance row already uses; there is no new table, column, or
# filtering codepath here. "maps_to_tag" is the TAGS key (above) the
# condition should exclude/downweight the same way an allergy does, with
# "default_severity" as the sensible starting point (a user can still
# change the severity of the row this creates, same as any other
# constraint). A condition with maps_to_tag=None has no defensible
# food-name-keyword exclusion list at all — creating one would be exactly
# the kind of unenforced, unverifiable medical claim dietary_tags.py's own
# module docstring warns against, so it's stored as a plain informational
# `category="medical"` note instead (never filtered), same as any other
# free-text medical entry.
CONDITIONS: dict[str, dict] = {
    "lactose_intolerance": {
        "label": "Lactose intolerance",
        "maps_to_tag": "milk",
        # "avoid", not "hard_exclude": tolerance is commonly dose-dependent
        # (small amounts, lactase-treated products) rather than an
        # absolute exclusion — a user who needs it stricter can still
        # raise the severity on the constraint this creates.
        "default_severity": "avoid",
    },
    "gluten_intolerance": {
        "label": "Gluten intolerance / coeliac disease",
        "maps_to_tag": "wheat_gluten",
        # "hard_exclude": coeliac disease requires strict avoidance —
        # even trace amounts matter medically, so this defaults to the
        # stricter severity rather than lactose intolerance's "avoid".
        "default_severity": "hard_exclude",
    },
    "type_2_diabetes": {"label": "Type 2 diabetes", "maps_to_tag": None, "default_severity": None},
    "hypertension": {"label": "Hypertension / high blood pressure", "maps_to_tag": None, "default_severity": None},
    "high_cholesterol": {"label": "High cholesterol", "maps_to_tag": None, "default_severity": None},
    "ibs": {"label": "IBS (irritable bowel syndrome)", "maps_to_tag": None, "default_severity": None},
    "kidney_disease": {"label": "Kidney disease", "maps_to_tag": None, "default_severity": None},
}


@dataclass
class Suitability:
    status: SuitabilityStatus
    confidence: Confidence
    reasons: list[str] = field(default_factory=list)


def match_confidence(data_type: str | None) -> Confidence:
    return "high" if data_type in ("foundation_food", "sr_legacy_food") else "low"


def _keyword_in(name_lower: str, kw: str) -> bool:
    """Substring match, except inside a whole word NOT_MATCHING lists for
    this keyword."""
    false_words = NOT_MATCHING.get(kw)
    if not false_words:
        return kw in name_lower
    start = name_lower.find(kw)
    while start != -1:
        left = start
        while left > 0 and name_lower[left - 1].isalpha():
            left -= 1
        right = start + len(kw)
        while right < len(name_lower) and name_lower[right].isalpha():
            right += 1
        word = name_lower[left:right]
        if word not in false_words:
            return True
        context = STILL_MATCHING_WHEN.get((kw, word))
        if context is not None and context in name_lower:
            return True
        start = name_lower.find(kw, start + 1)
    return False


def _name_matches_tag(name: str, tag_key: str) -> bool:
    tag = TAGS.get(tag_key)
    if tag is None:
        return False
    name_lower = name.lower()
    return any(_keyword_in(name_lower, kw) for kw in tag["keywords"])


def evaluate_food(
    name: str,
    data_type: str | None,
    dietary_pattern: str | None,
    constraint_tags: list[tuple[str, str]],
) -> Suitability:
    """constraint_tags is a list of (tag_key, severity) pairs — typically
    from a user's DietaryConstraint rows. Pattern-implied exclusions are
    folded in automatically; callers don't need to expand dietary_pattern
    themselves."""
    tags_to_check: list[tuple[str, str]] = list(constraint_tags)
    if dietary_pattern and dietary_pattern in DIETARY_PATTERNS:
        tags_to_check.extend((t, "hard_exclude") for t in DIETARY_PATTERNS[dietary_pattern]["excludes"])

    if not tags_to_check:
        return Suitability(status="ok", confidence="high")

    confidence = match_confidence(data_type)
    worst: SuitabilityStatus = "ok"
    reasons: list[str] = []
    matched_any = False

    for tag_key, severity in tags_to_check:
        if tag_key not in TAGS or not _name_matches_tag(name, tag_key):
            continue
        matched_any = True
        reasons.append(TAGS[tag_key]["label"])
        if severity == "hard_exclude":
            worst = "excluded"
        elif severity == "avoid" and worst != "excluded":
            worst = "avoid"

    if matched_any:
        return Suitability(status=worst, confidence=confidence, reasons=reasons)

    # No keyword hit. For a branded product that's weak evidence at best —
    # report unknown rather than implying it's been checked and passed.
    if confidence == "low":
        return Suitability(status="unknown", confidence=confidence)
    return Suitability(status="ok", confidence=confidence)
