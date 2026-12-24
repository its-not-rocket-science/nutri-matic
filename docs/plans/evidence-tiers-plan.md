# Evidence tiers and claim check: investigation and plan

Status: **plan only.** No application code, schema, migrations or data are
changed by this document. It answers the brief "evidence tiers and claim
check" (2026-12-02): help people move away from unqualified "influencer"
nutrition narratives, without the app becoming a source of medical advice
or of new unqualified claims itself.

Two linked ideas are in scope:

1. **Claim check.** For a common nutrition claim ("seed oils are toxic"),
   show what the evidence says, how strong it is, where experts agree and
   disagree, and links to the primary sources.
2. **Evidence tiers.** Label nutrition content as **Established**
   (guideline-backed), **Emerging** (promising human data, not conclusive)
   or **Speculative** (mostly mechanistic, animal or small-trial data). The
   speculative layer is visibly separate from the app's established-intake
   gap analysis and recommendations, and never feeds them.

How this document was produced: every repo statement below comes from
reading the named file on `main` at `c9b32b8`. The regulatory section
cites pages that were fetched and read on 2026-12-02, and any page that
could not be read is marked as such. No video, transcript or article text
was fetched, and none is copied here. PhyFoodComp review files were not
read.

---

## 1. Findings

### 1.1 What evidence-style text the app already shows

The app already carries a lot of careful, sourced explanatory text. It
lives in five kinds of places, each with its own conventions.

| Where | What it says | How it is sourced |
|---|---|---|
| `frontend/src/routes/methodology/+page.svelte` | Long-form "Data & methodology" page with sections on food data, provenance and confidence, protein quality, DRVs, bioavailability, phytate, energy, goals, food chemistry, budget, and "What this app doesn't do" (`#limitations`). | Prose citations, plus links back to the code's own source notes. It already explains *why* a feature does not exist when the science is thin. One example: no anti-inflammatory goal, because USDA withdrew its ORAC database in 2012, citing no evidence that lab antioxidant capacity translates to an effect in the body. |
| `backend/app/nutrients.py` (DRV matrix) | The daily reference values behind every gap. | Per-nutrient `drv_source` text and a `drv_confidence` of `"confirmed"` (checked against a live or primary source) or `"secondary_source"` (the default: widely reproduced, not re-verified). Upper limits have `upper_limit_source` and `upper_limit_confidence`. The module docstring states the source order: UK RNI, then EFSA PRI/AI, then US RDA/AI. |
| `backend/app/digestibility_reference.py` | DIAAS/PDCAAS coefficients. | Two tiers, `MEASURED_*` (a cited study) and `CATEGORY_FALLBACK` (a coarse estimate, flagged `"estimated"` in the UI). Its provenance note says plainly when a figure is "corroborated by secondary sources, not independently verified against the primary document". |
| `backend/app/recommendation_safety.py` | `SafetyWarningCode` and `WARNING_MESSAGES`, attached to every recommendation response. | Wording rules: never "deficient", never "treats/prevents", never a supplement, never above an upper limit. Recommendations are disabled outright for under-18s and for unacknowledged medical constraints. The messages repeat "general nutritional information, not medical advice". |
| `frontend/src/routes/foods/[id]/+page.svelte` (phytate card) and `backend/app/routers/phytate.py` | The phytate card explains the effect on iron, zinc and calcium absorption, says phytate "isn't simply a toxin to avoid", and calls molar ratios "contextual indicators … not predictions of any one person's actual absorption". | Cites `source_dataset_citation` and links to `/methodology#phytate`. Each observation carries `is_estimate`. The endpoint is gated by `source_licence_policy.require_surface(..., SURFACE_PERSONAL_FREE_INTERNAL_API)`. |
| `backend/app/dietary_tags.py` (allergen, gluten and pattern flags) | Recipe and food suitability flags. | The docstring states the honest limit (FDC has no structured allergen data, so it matches on names) and the rule: "a food … that doesn't match anything by name is still reported 'unknown', never silently 'ok'", and "Nothing in this app should be read as a substitute for reading the actual label." |
| Stock recipes `educational_note` (`backend/app/stock_recipes/seed_data/manifest.json`, shown as "Adapted for analysis" in `recipes/[id]/+page.svelte`) | 8 recipes carry a short teaching note (for example complementary protein). | Free text in a reviewed manifest. |
| Today dashboard gap suggestion (`frontend/src/routes/+page.svelte` ~l.215, `GET /api/diary/gap-suggestions` in `backend/app/routers/diary.py`) | "Try: *food* for *nutrient*", based on the lowest %DRV of the day. | Pure arithmetic on the DRV matrix. Guarded by the same `assess_eligibility` as `/api/recommendations/*`. |

### 1.2 Evidence-review conventions already in use (reuse, don't reinvent)

From `docs/phytate-evidence-review.md` and the modules above:

1. **Say what kind of claim a figure is, and how sure we are.** Examples:
   `drv_confidence` ("confirmed" or "secondary_source"), `is_estimate`,
   and the `MEASURED` versus `CATEGORY_FALLBACK` split. An evidence tier
   is the same idea applied to a statement instead of a number.
2. **Annotated, load-bearing citations, "not a link dump"**
   (phytate review §4). Each citation says what it is used for, with a
   full reference and DOI where one exists.
3. **Honest provenance.** If a primary source could not be read, say so
   ("blocked or unreadable … corroborated by secondary sources"). Never
   imply verification that did not happen.
4. **Record decisions verbatim, with date and channel** (phytate review
   §1: "record the answer verbatim … before changing any licence policy
   flag"). The same applies to reviewer sign-offs on claims.
5. **Neutral terminology rule** (phytate review preamble). It describes
   phytate's effect on bioavailability, "not an 'anti-nutrient'", because
   one-sided framing is inaccurate. This is exactly the anti-influencer
   stance the feature needs.
6. **Absence is "unknown", never "safe"** (`dietary_tags.py`).
7. **Reviewed content files with CI validation.**
   - `app/canonical_foods/canonical_foods_en_gb.csv` carries a `reviewer`
     and `review_date` on every row.
   - `load_file()` refuses unsigned rows unless explicitly allowed
     (`tests/test_canonical_foods.py`).
   - A data migration is pinned to the file's sha256
     (`test_newest_data_migration_pins_the_current_file`).
   - Git history is the audit trail.
8. **Structural guarantees enforced by tests rather than by convention.**
   - `source_licence_policy.require_surface` makes a prohibited surface
     impossible to serve.
   - Several tests parse module ASTs to check imports and boundaries
     (`tests/test_canonical_foods.py`, `test_fdc_staples.py`,
     `test_ingredient_aliases_schema.py`).
   - `test_import_reviewed_phytate_mappings.py::test_module_never_imports_fuzzy_food_matching`
     checks an import boundary.
9. **Methodology versioning** (`backend/app/methodology.py`): a version
   string is bumped whenever output for the same input would change.

### 1.3 Analytics today

There is no third-party analytics or error tracking. Sentry was removed on
2026-11-15 (`docs/monitoring.md`). The backend emits structured stdlib
logs, and there are health and readiness endpoints and an uptime check.
This shapes §8: any measurement must be built in-house, and the default
is to collect nothing.

### 1.4 What does *not* exist yet

- No claim, myth or evidence-note content type, API or page.
- No generic "evidence tier" concept: tiers today are per-number confidence
  flags, not statements about bodies of evidence.
- No reviewer with nutrition or dietetic qualifications is recorded
  anywhere. All sign-offs in the repo are by the owner, who is not a
  nutrition professional (brief).

---

## 2. Where evidence content would appear

| Surface (file / endpoint) | Fit | Risk of confusing it with the established gap analysis |
|---|---|---|
| **Standalone claims pages**, new `/evidence` (index) and `/evidence/[slug]` | **Best first home.** The reader asked to read about a claim, and the page carries its own tier, sources and caveats. | **Low.** It is separate from the diary and Today. It needs a site-wide footer line and a link from `/methodology`. |
| **Methodology page** (`/methodology`) | Link out from the existing "What this app doesn't do" and goal sections, which already discuss science gaps. | **Low.** The page is already explanatory. |
| **Food detail** (`/foods/[id]`, `GET /api/foods/{id}`) | Good for *Established* or *Emerging* notes tied to a food or nutrient, for example "Phytate and minerals: what we know", next to the existing phytate card. | **Medium.** It sits beside nutrient bars. It needs a visually distinct "Evidence note" block, and Speculative notes are shown here only as a collapsed link, never inline. |
| **Search results** (`/search`, `search_foods_by_name_hits`) | Weak. A "Related evidence note" link on a canonical row at most. | **Medium-high.** It could read as an endorsement of the food. Defer. |
| **Today dashboard gap suggestion** (`+page.svelte`, `/api/diary/gap-suggestions`) | At most an Established note on *the nutrient* ("About vitamin D"), linked rather than inline. | **High.** This is the established-intake surface. **No Emerging or Speculative content here, ever.** |
| **Recommendation cards** (`RecommendationCard.svelte`, `/api/recommendations/*`) | None. | **High.** **Never attach.** Recommendations already carry `SafetyWarningCode`s, and adding claims would blur them. |
| **Recipe pages** (`recipes/[id]`) | Possible later: an Established note on a recipe's `educational_note` theme. | Medium. Defer. |
| **Public API** (`routers/public_api.py`) | No. Third parties would strip our caveats. | High. Out of scope. |

### 2.1 How the design guarantees the speculative layer never feeds gaps or recommendations

"Never feeds" must be structural, not a convention:

1. **Separate package with no numbers.** Evidence notes live in their own
   content files and loader (for example `backend/app/evidence_notes/`).
   A note has no numeric field a calculation could consume: no target, no
   weight, no score modifier. A note may *name* a nutrient key or a
   canonical food key as a plain string, for linking only.
2. **One-way import boundary, enforced by an AST test** (the pattern in
   §1.2.8):
   - None of these may import `evidence_notes`:
     - `nutrient_gap_analysis`, `nutrient_targets`, `nutrients`;
     - `scoring`, `optimizer`, `complement`;
     - every `recommend_*` module, `recommendation_scoring`,
       `recommendation_safety`;
     - `goal_nutrient_priorities`;
     - `routers/diary.py` (gap suggestions) and `routers/recommendations.py`.
   - The test fails the build if any of them does.
3. **No schema coupling.** No tier column on `foods`, `food_nutrients`,
   DRV data or any recommendation table. Notes are not stored in the
   database at all in the recommended design (§3), so there is nothing a
   query could join to.
4. **Separate API routes.** Notes are served only by their own read-only
   router (`/api/evidence-notes/*`) or prerendered pages. No existing
   response schema gains an evidence field. The optional food-page link is
   resolved by the frontend calling the notes route separately.
5. **Methodology tests.** A regression test asserts that gap suggestions
   and recommendation scores are identical with the notes loader stubbed
   out or holding extra Speculative notes.
6. **UI separation.**
   - A dedicated `EvidenceNote.svelte` component, with tier badge and border
     styling no other component uses.
   - Speculative content always sits under a "What's being studied" heading
     on the claim page.
   - Never inside `RecommendationCard`, `NutrientBars` or the Today gap card.

---

## 3. Data model and storage options

### 3.1 The claim record

| Field | Notes |
|---|---|
| `slug`, `title` | `title` is the claim as people say it, in quotes ("Seed oils are toxic"). |
| `claim_statement` | One neutral sentence: what is claimed, by whom typically, without loaded words. |
| `verdict_plain` | 2–4 sentences, plain language, our own words. Written only after source review. |
| `tier` | `established`, `emerging` or `speculative`. A claim can also carry a *mixed* breakdown (below). |
| `evidence_breakdown` | A list of `{design, direction, certainty, note}`. `design` is one of: `guideline`, `systematic_review_meta_analysis`, `rct`, `cohort`, `case_control`, `mechanistic`, `animal`, `in_vitro`. `certainty` uses GRADE's four levels where a review has graded it, otherwise `not_graded`. |
| `agreement` | Where expert bodies agree, and where they disagree (named bodies, not "experts say"). |
| `known` / `not_known` | Short bullet lists. "Not known" is mandatory and may not be empty. |
| `populations` | Caveats: pregnancy, children, older adults, kidney disease, medication interactions and so on, each phrased as "talk to a health professional". |
| `cost_of_being_wrong` | `low` (for example, eating more vegetables), `moderate`, or `higher` (supplements, cutting out food groups, megadoses), with one sentence why. |
| `sources` | **Primary only** (see §5): `{type, citation, doi_or_url, accessed, used_for}`. At least one is required. |
| `further_viewing` | Kept **separate** from `sources`: `{title, url, creator, vetted_on, vetted_by, vetting_notes}`. Optional. Never counts as evidence. |
| `related` | Nutrient keys or canonical food keys (strings, for linking only). |
| `reviewer`, `review_date`, `next_review_date` | `next_review_date` is required. Default: Established 24 months, Emerging 12 months, Speculative 6–12 months. |
| `specialist_reviewer` | Name, credential (for example RD, HCPC number; or RNutr, AfN), date. **Null until a qualified reviewer exists** (§4). |
| `status` | `draft`, `published` or `withdrawn`. |
| `changelog` | Dated entries: what changed and why. |

### 3.2 Storage options

| Option | Pros | Cons |
|---|---|---|
| **A. Reviewed content files in the repo** (one Markdown file per claim, with YAML front-matter for the structured fields), validated in CI and loaded at startup or build | Reuses the canonical-foods pattern (§1.2.7). Pull-request review *is* the editorial workflow. Git history is the correction log. No schema or migration. CI can enforce the required fields, `next_review_date`, a source-domain allowlist and the separation of `further_viewing`. Can be prerendered as static pages. | Editing needs Git (a reviewer would comment on a PR, or send text the owner commits). Not suited to hundreds of claims. |
| **B. Database-authored** (new tables plus an admin UI) | Editable without Git, and it scales. | Needs a migration, an admin UI, authentication roles and an audit table. It puts content in the same database as the gap data, which weakens the §2.1 separation story. It is a big build before any value. |
| **C. Headless CMS** | Editorial workflow out of the box. | New vendor, cost, and another place that holds content and credentials (and a data processor under UK GDPR). Content drifts from the code's review and CI. Overkill for 8–30 claims. |

**Recommendation: option A.** It is the smallest thing that delivers value,
and it inherits review-on-every-change and a permanent audit trail. It
keeps notes physically out of the database, which makes the "never feeds
gaps" guarantee easy to prove. Move to B only if the catalogue grows past
roughly 50 claims or a non-Git reviewer must edit directly. The content
schema should be designed so files can later be loaded into tables
unchanged.

---

## 4. Review and governance

Content that tells people what evidence says is higher-risk than a data
feature: a wrong verdict is a published health statement. The owner is
not a nutrition professional (brief), and **no qualified reviewer exists
today.** The workflow below is designed so the feature can ship safely
with that gap, and so the gap is visible rather than hidden.

### 4.1 Roles

- **Author.** Drafts the claim record from primary sources (the owner, or
  Claude under instruction). Never signs off their own draft as a
  specialist.
- **Editorial sign-off (owner).** Checks sources, tone, source policy and
  that every statement maps to a cited source. This is what `reviewer`
  records today.
- **Specialist sign-off (open question, §10).** Ideally a registered
  dietitian (RD, regulated by the HCPC) or a registered nutritionist
  (RNutr, on the Association for Nutrition's voluntary register).
  - Their name, credential and date go in `specialist_reviewer`.
  - Until one exists, every page says so: "Reviewed for sources and
    wording by the Nutri-Matic team. Not yet reviewed by a registered
    dietitian or nutritionist."
  - How a reviewer could be engaged (paid per claim, honorary, or an
    advisory arrangement) is an open question with conflict-of-interest
    and liability aspects. A written agreement is needed first.

### 4.2 Gates

| Tier | Can publish with editorial sign-off only? |
|---|---|
| Established, low cost-of-being-wrong (restates a SACN, NHS or WHO position) | Yes, clearly labelled as not specialist-reviewed (owner decision, §10 Q1). |
| Emerging | Yes, clearly labelled as not specialist-reviewed (owner decision, §10 Q2). This plan had recommended waiting for specialist sign-off. |
| Speculative | Yes, clearly labelled as not specialist-reviewed (owner decision, §10 Q2). On the claim page under "What's being studied"; on food pages only as a collapsed link to the claim page (PR 4). |
| Any claim touching supplements, pregnancy, children or medical conditions, or with `cost_of_being_wrong: higher` | **No.** Specialist sign-off required. |

### 4.3 Corrections, staleness and evidence changes

- **Corrections** are made by pull request, never silently.
  - Each correction adds a dated `changelog` entry ("Corrected: …,
    because …").
  - A substantive correction also shows a visible "Updated on *date*"
    line on the page.
  - A public "Report a problem with this note" link sends email; no
    account or tracking is needed. Implemented as a `mailto:` link to
    `EVIDENCE_CORRECTIONS_EMAIL`, hidden while that is unset; the
    handling steps are in `backend/app/evidence_notes/notes/README.md`.
- **Staleness.** CI checks `next_review_date`.
  - Past due: CI warns. The page shows "Review overdue since *date*", and
    the note drops out of food-page links.
  - Overdue by more than 6 months: the build fails unless the note is
    re-reviewed or set to `withdrawn`. A withdrawn note keeps its URL
    with a short "withdrawn, because …" page, so links don't break.
- **When evidence changes** (a new SACN report, Cochrane update or major
  RCT), anyone can open an issue that cites the new source.
  - The note is marked "Under review" (a status flag) until it is
    re-reviewed.
  - A tier change is always a changelog entry, with the reason.
- **Version stamp.** An `EVIDENCE_NOTES_VERSION`, in the style of
  `methodology.py`, is bumped on any tier or verdict change.

---

## 5. Source policy (draft)

### 5.1 Acceptable as evidence (`sources`)

In rough order of weight:

1. **Guideline and advisory bodies:**
   - SACN reports and position statements
     (https://www.gov.uk/government/groups/scientific-advisory-committee-on-nutrition,
     which works to a published evidence-evaluation framework);
   - NHS and OHID public guidance;
   - NICE guidelines;
   - EFSA scientific opinions, including Dietary Reference Values;
   - WHO guidelines;
   - US Dietary Guidelines / NASEM DRIs as a secondary comparator;
   - NIH Office of Dietary Supplements fact sheets (https://ods.od.nih.gov/;
     the page refused automated fetching on 2026-12-02, so it is cited
     here but not verified).
2. **Systematic reviews and meta-analyses**, Cochrane first. Prefer reviews
   that grade certainty with GRADE (https://www.gradeworkinggroup.org/: high,
   moderate, low, very low). Do not relabel a non-GRADE review as GRADE.
3. **Individual RCTs**, then **prospective cohorts**, cited only for what
   they are and never as proof of cause.
4. **Mechanistic, animal and in-vitro studies**, allowed **only** in the
   Speculative section and labelled by design ("in mice", "in cells").

**Not evidence:** video channels, podcasts, popular-science articles,
newsletters, creators, press releases, company white papers, preprints
(may be mentioned as "not yet peer-reviewed" in Speculative only), and
anything behind a sales funnel.

### 5.2 How to cite

- Full reference, plus a DOI or a stable URL, plus the accessed date, plus
  a one-line `used_for` ("source for the 10 µg/day UK RNI").
  This follows phytate review §4.
- Cite the primary document, not a news write-up of it. If the primary
  cannot be read, say so in the note (§1.2.3) and treat the statement as
  unverified.
- Quote at most a short phrase, and only from guideline bodies. Everything
  else is our own words.

### 5.3 Creators and media ("further viewing")

- A creator, channel or article is a **pointer**. It may appear only in
  `further_viewing`, only after vetting (§5.5), and labelled: "Further
  viewing: not a source of evidence; we link it because it explains this
  topic clearly."
- One link per note at most, and never on Speculative-only notes (a
  creator promoting speculative science is exactly the narrative this
  feature exists to qualify).
- Re-vet at every `next_review_date`. If a creator starts selling a
  product related to the claim, remove the link.

### 5.4 Never copy

- No video transcripts, captions, screenshots or downloaded media.
- No article text beyond the title and a link.
- No scraping of YouTube or any platform, and no automated transcript
  tools.
- No paywalled text.
- No PhyFoodComp values or review files on these pages: PhyFoodComp stays
  on the personal surface (`source_licence_policy`). Claim pages are
  public, so phytate notes cite the published literature (for example
  Hotz & Brown 2004, as in phytate review §4) and link to the
  personal-surface food page rather than embedding its data.

### 5.5 Vetting checklist for a creator or channel (before any link)

Record the answers in the note's `vetting_notes`, with date and vetter.

1. **Qualifications.** What relevant credentials does the creator have,
   and are they verifiable on a public register (HCPC, AfN, GMC, or a
   university page)? Note when the credential is outside nutrition.
2. **Commercial ties.** Do they sell supplements, diets, courses, testing
   kits or coaching, or have sponsors or affiliate links related to the
   topic? Any direct tie to the claim means do not link.
3. **Sourcing.** Does the specific piece cite primary studies, and do
   spot-checks of 2–3 citations show they say what is claimed?
4. **Calibration.** Do they separate human, animal and mechanistic
   evidence, and say what is uncertain? Do they correct errors publicly?
5. **Track record.** Any regulator rulings (ASA rulings are searchable),
   retractions, or a pattern of fear-based or miracle claims?
6. **Fit.** Does the piece agree with the note's verdict, or does it
   clearly mark where it goes further?
7. **Stability.** Is it a stable, non-paywalled URL? Is it free of
   aggressive sales overlays?

**Candidates named in the brief, not vetted and not endorsed:**
- YouTube `pHS_CD73VOY`;
- YouTube `NgfTit87RYU`;
- the channels `@LouisaNicola` and `@Viva-Longevity`;
- the New Scientist article "the overlooked longevity nutrients that may
  add years to your life" (newscientist.com/article/2598770).

How to vet them: a human watches or reads each item, without
downloading anything, and works through checklist items 1–7 against
public information (credentials pages, channel "about" and sponsorship
disclosures, ASA rulings search). For any studies the piece cites, find
and read the primary papers, which then become candidate `sources` in
their own right. A popular-science article is never itself a source. If
it reports a study, cite the study.

---

## 6. UK context

Pages read on 2026-12-02 are linked. **This section is a map of where the
questions are, not legal advice.** Items marked ⚖ need professional legal
advice before any public launch.

1. **Nutrition and health claims (GB).** Retained Regulation (EC)
   1924/2006 governs nutrition and health claims made on foods.
   - Guidance: "Guidance on nutrition and health claims on foods"
     (https://www.gov.uk/government/publications/nutrition-and-health-claims-guidance-to-compliance-with-regulation-ec-1924-2006-on-nutrition-and-health-claims-made-on-foods),
     non-statutory and last updated 10 November 2021.
   - Only claims authorised on the GB NHC register may be used in Great
     Britain
     (https://www.gov.uk/government/publications/great-britain-nutrition-and-health-claims-nhc-register,
     maintained by DHSC, updated 19 May 2026).
   - **Northern Ireland follows the EU register instead.**
   - ⚖ Whether editorial, non-commercial evidence notes in an app with
     paid tiers count as "commercial communications" caught by the
     Regulation. The guidance landing page does not answer this, and the
     Article-level text was not reviewed for this plan.
   - Design response, regardless of the answer:
     - notes never attach a health benefit to a specific product or brand;
     - they never appear next to prices or purchase links (`food-prices`);
     - where a note restates a benefit that matches an authorised claim,
       it uses the register's wording or plainly cites the guideline body
       instead.
2. **Advertising.** CAP Code section 15
   (https://www.asa.org.uk/type/non_broadcast/code_section/15.html)
   applies to *marketing communications* for food.
   - It allows only registered nutrition claims and authorised health
     claims, and bars claims that a food prevents, treats or cures disease
     (15.6).
   - It bars claims that cast doubt on another food's safety (15.6.5) and
     fear-inducing claims.
   - ⚖ Whether claim pages are editorial or marketing. **App-store
     listings, social posts and ads about the app certainly are
     marketing:** they must not use claim-page verdicts as selling points
     ("the app that proves seed oils are safe").
3. **Information versus medical device.** The MHRA's "Medical devices:
   software applications"
   (https://www.gov.uk/government/publications/medical-devices-software-applications-apps,
   updated 1 July 2023) explains when software is a medical device.
   - General, non-personalised information pages are unlikely to qualify.
   - Features that use a person's health data to diagnose, or to
     recommend a treatment for a condition, can.
   - ⚖ Confirm before any feature that personalises notes using profile
     conditions. This plan **does not** personalise claim pages.
4. **Health data.** Health data is special category data under UK GDPR
   (ICO,
   https://ico.org.uk/for-organisations/uk-gdpr-guidance-and-resources/lawful-basis/special-category-data/,
   updated October 2026 for the Data (Use and Access) Act 2025).
   Inferences count too: recording that *a user read the pregnancy
   caveat* could itself be health data. That is why §8 collects nothing
   per user.
5. **Not medical advice: how the product avoids presenting itself as
   such.**
   - No personalisation of claim pages. No "is this safe for *me*".
     Notes are the same for everyone, and logged-out readers see the same
     page.
   - The wording rules of `recommendation_safety.py` extend to notes:
     - never "deficient", "treats", "cures" or "prevents disease";
     - never a dose recommendation for a supplement;
     - population caveats always end with "speak to a GP, pharmacist,
       registered dietitian or midwife".
   - A standard footer on every note: "General information about what
     research shows. Not medical advice, and not a substitute for advice
     from a health professional who knows your situation."
   - Notes never appear inside recommendations or the Today gap card
     (§2.1).
   - Any claim involving pregnancy, children, eating disorders or medical
     conditions needs specialist sign-off (§4.2). Some topics (eating
     disorders, very-low-calorie diets) may be excluded entirely.
6. ⚖ **Defamation and fair comment.** Claim pages respond to claims, not
   people. Never name a creator as the source of a claim being
   critiqued, and frame the page around the claim's wording.

---

## 7. UX principles

- **Tier badge** next to the title, with the word, never colour alone
  (accessibility):
  - **Established**: "Backed by UK or international dietary guidelines."
  - **Emerging**: "Promising evidence in people, but not settled."
  - **Speculative**: "Early research, mostly in cells, animals or small
    studies. Not ready to act on."
- **Fixed page order**:
  1. the claim, in quotes;
  2. the short answer;
  3. how strong the evidence is (the breakdown);
  4. where experts agree and disagree;
  5. what we don't know;
  6. who should take extra care;
  7. sources;
  8. (optional) further viewing;
  9. review line.
- **"What we don't know" is never empty**, and is shown on every tier.
- **Avoid false balance.** Don't present a fringe view as an equal side.
  Say how many and which bodies hold each position ("SACN, WHO and EFSA
  agree that …; a minority of researchers argue …").
- **Avoid dismissiveness.** Explain what is true or plausible in the claim
  and why people find it convincing before saying what the evidence shows.
  Never use "myth", "debunked" or "busted" in titles. Use "What the
  evidence says about …".
- **Avoid overclaiming.** No "proven"; use "strong evidence that". No
  "safe"; use "no evidence of harm at usual intakes" when that is what
  sources say. Speculative sections use "being studied", never "may add
  years".
- **Absence rule, shown on the index page:** "If a food, nutrient or claim
  has no evidence note, it means we haven't reviewed it yet. It doesn't
  mean it's safe, unsafe, true or false." The same rule appears in the
  API's empty response text.
- **Short.** Target 250–400 words per note above the sources. Plain-English
  reading age is about 11–12. No jargon without a one-line gloss (for
  example "cohort study: researchers follow a large group over years").
- **Accessible.**
  - Semantic headings.
  - Badges as text.
  - Expandable sections as native `<details>`.
  - Links named by destination, never "click here".

---

## 8. Measurement without surveillance

The aim is to learn whether notes are read and understood, without
tracking anyone.

- **Collect (aggregate only):**
  - a daily count of views per note slug, kept as an in-memory counter
    flushed to a single table `(slug, date, count)` with no user id, IP,
    session, user agent or referrer;
  - the same daily count for "Was this clear? Yes/No" per note slug;
  - the same daily count for the "Report a problem" email link.
  - Counts below 5 are suppressed when displayed.
- **Do not collect:**
  - any per-user or per-device event;
  - cookies or local-storage identifiers for this purpose (also avoids
    PECR consent questions);
  - which notes a logged-in user read (an inference about their health;
    §6.4);
  - search terms that led to a note;
  - time-on-page, scroll depth or third-party analytics.
- **Understanding:** the Yes/No counter, plus occasional consented user
  interviews, and nothing automated.
- Start with **nothing**. Add the counter only in a later PR (§9) once
  there are enough notes to compare.

---

## 9. Starter content (claims only; verdicts need real source review)

Ten candidates chosen for overlap with the app's existing data. Tier
guesses are provisional until the review is done.

| # | Neutral claim statement | Likely tier | Primary sources to find | Links to app data |
|---|---|---|---|---|
| 1 | "Adults in the UK should take a vitamin D supplement in autumn and winter." | Established | SACN *Vitamin D and Health* (2016); NHS vitamin D guidance; EFSA DRV opinion | `vitamin_d` DRV (`nutrients.py`: "flat 10mcg … since SACN's 2016 update") |
| 2 | "Most people in the UK don't eat enough fibre." | Established | SACN *Carbohydrates and Health* (2015); NDNS survey reports | fibre DRV |
| 3 | "Eating less salt lowers blood pressure." | Established | SACN *Salt and Health* (2003) and updates; WHO sodium guideline; Cochrane reviews of salt reduction | `sodium` (`maximum_guideline`), sodium:potassium ratio |
| 4 | "Phytate in whole grains and beans blocks you absorbing minerals, so you should avoid them." | Established / Emerging (mixed) | IZiNCG zinc technical document (Hotz & Brown 2004); systematic reviews of phytate and iron/zinc absorption; soaking and fermentation studies | phytate card (personal surface; cite literature, not PhyFoodComp, §5.4) |
| 5 | "Seed oils are toxic and cause inflammation." | Established on LDL and CVD; Speculative on the "toxic" mechanisms | SACN *Saturated fats and health* (2019); Cochrane reviews on replacing saturated fat; RCTs and meta-analyses on linoleic acid and inflammatory markers | fats, `saturated_fat` |
| 6 | "Oily fish twice a week, or an omega-3 supplement, protects your heart." | Emerging (supplements) / Established (fish in diet, per guidance) | SACN/COT *Advice on fish consumption* (2004); Cochrane omega-3 review; large RCTs | omega-3 / longevity goal signal |
| 7 | "Ultra-processed food is harmful in itself, not just because of its nutrients." | Emerging | SACN *Statement on processed foods and health* (July 2023) and its rapid evidence update, *Processed foods and health* (April 2025); RCTs (for example metabolic-ward studies); umbrella reviews of cohorts | none directly (no UPF classification in data); a pointer note only |
| 8 | "You need to eat protein in every meal to build or keep muscle." | Emerging | Systematic reviews on protein distribution, leucine threshold and older adults; ESPEN/PROT-AGE statements | protein distribution, leucine (`food_chemistry`) |
| 9 | "Everyone should cut out gluten to feel better." | Established (coeliac disease) / Emerging–Speculative (non-coeliac sensitivity) | NICE coeliac disease guideline (NG20); reviews of non-coeliac gluten sensitivity RCTs | gluten flag (`dietary_tags.py`, oats counted as gluten per #138) |
| 10 | "Certain 'longevity nutrients' (for example NAD precursors, spermidine, taurine) add years to your life." | Speculative | Human RCTs where they exist (likely small, biomarker endpoints); systematic reviews; clearly labelled animal studies | none (deliberately no gap, score or goal link) |

Suggested first release (PR 2): **#2, #3, #4 and #5.** These are two
straightforward Established notes (fibre, salt), one mixed note that
reuses the app's existing careful phytate framing, and the headline
"influencer" claim. Each tests a different part of the template. #4's
Established half is the only one tied to personal-surface data, and it is
cited from published literature only.

None of the four touches supplements, pregnancy, children or a medical
condition, so §4.2 lets them publish with editorial sign-off, labelled as
not specialist-reviewed. **#1 (vitamin D supplement) is held back**,
although it is Established. It recommends a supplement, and §4.2 requires
specialist sign-off for any supplement claim, whatever its tier. The same
gate holds back #6 (omega-3 supplements) and #10 ("longevity nutrients",
mostly sold as supplements).

---

## 10. Open questions for the owner

1. **Specialist reviewer.** Will you seek a registered dietitian or
   nutritionist? On what terms (paid, honorary, advisory)? Until then, do
   you accept publishing Established notes with editorial sign-off only,
   labelled as such (§4.2)?
   **Answered 2026-12-05 (in part):** yes, Established notes can publish
   with the owner's editorial sign-off only, labelled "not yet reviewed
   by a specialist". Whether to seek a specialist reviewer, and on what
   terms, is still open.
2. **Emerging tier.** Must Emerging notes wait for specialist sign-off, or
   can they go out with editorial sign-off and the "not yet
   specialist-reviewed" label?
   **Answered 2026-12-05:** Emerging notes can go out with editorial
   sign-off and the label. The owner decided the same for Speculative
   notes. The §4.2 specialist gate still applies to any tier for
   supplements, pregnancy, children, medical conditions, eating disorders
   or `cost_of_being_wrong: higher`.
3. **Legal advice (⚖ items in §6).** Will you take advice on:
   - whether notes in an app with paid tiers are commercial
     communications or marketing;
   - the Northern Ireland position;
   - defamation risk;
   - the medical-device boundary if notes are ever personalised?
   **Not answered.** On 2026-12-23 the owner confirmed legal clearance
   on these questions as a mandatory gate before evidence notes are
   switched on in production (`DEPLOYMENT.md`, "Evidence notes in
   production").
4. **Free or paid.** Should evidence notes be free for everyone?
   Recommended: yes. Paywalling health information invites the
   "commercial communication" reading and conflicts with the mission.
5. **Topic exclusions.** Should some topics never be covered: eating
   disorders, weight-loss drugs, pregnancy-specific supplements, infant
   feeding?
6. **Corrections inbox.** Which address receives "Report a problem", and
   what response time will you commit to?
   **Answered 2026-12-05 (in part):** the inbox is built (#171). The
   address and reply time are deployment settings
   (`EVIDENCE_CORRECTIONS_EMAIL`, `EVIDENCE_CORRECTIONS_RESPONSE_DAYS`;
   see `DEPLOYMENT.md`), set on the server rather than in code. Until the
   address is set, no note shows the link.
   **Decided 2026-12-23:** the address will be corrections@nutri-matic.uk,
   with a reply target of 10 working days (about 14 calendar days), shown
   with the app's existing wording. A public corrections policy is
   required before launch. The mailbox, its monitoring and a delivery
   test are still to do, so neither setting is on the server yet.
7. **Further viewing.** Do you want creator links at all in the first
   release? Recommended: no, until at least one is fully vetted.
8. **Measurement.** Is even the aggregate counter wanted, or is "collect
   nothing" acceptable for the first releases?
9. **Privacy notice and retention of corrections email.** Raised
   2026-12-24, for the legal and privacy review (Q3). Reports arrive as
   email to the corrections inbox, so the inbox holds reporters' names
   and addresses and whatever they write.
   - **No privacy notice exists.** The repository has no privacy policy
     or notice for any part of the app (searched 2026-12-24). One is
     needed before launch to cover corrections email: what is collected
     (sender's address and name, message content), why (to check and
     answer reports), the lawful basis, who can read it, retention, and
     how to ask for access or deletion. A notice for the rest of the app
     is a wider question than evidence notes.
   - **Proposed retention policy, not adopted.** Not published anywhere
     in the app until the owner adopts it after that review:
     - corrections correspondence kept for 12 months after the report is
       closed, unless longer retention is justified by legal or
       record-keeping requirements;
     - anonymised records of scientific corrections (the changelog) kept
       indefinitely;
     - reporters' identifying information never included in public
       changelogs (already the rule in
       `backend/app/evidence_notes/notes/README.md`).
   - The public policy page (`/evidence/policy`) says reporters are never
     named and says nothing about retention until a policy is adopted.
10. **Search indexing.** The evidence pages, including `/evidence/policy`,
    are marked `noindex`. Whether to let search engines index them after
    launch is a separate editorial decision, not part of launch.

---

## 11. Risks

| Risk | Kind | Mitigation |
|---|---|---|
| **The app is wrong.** A verdict misstates the evidence, or goes stale after a new review. | Health, reputational | Primary sources only; mandatory "what we don't know"; next-review dates enforced by CI; visible corrections changelog; specialist gate for higher-risk topics; tiers err conservative. |
| **No qualified reviewer**, so the app is in effect "influencer-like" itself. | Reputational | A visible "not yet specialist-reviewed" line; a conservative first set restating guideline bodies; open question 1. |
| **Regulatory.** Notes are read as health claims or marketing (GB NHC, CAP 15); NI differences; medical-device scope if personalised. | Regulatory | Legal advice before public launch; no product or brand benefit claims; no personalisation; marketing never reuses verdicts. |
| **Speculative content leaks into gaps or recommendations.** | Product integrity | The §2.1 structural guarantees (AST boundary test, no schema coupling, no evidence fields in existing responses, separate UI component). |
| **False balance or dismissiveness** alienates the people the feature is meant for. | Reputational | §7 wording rules; "why people find this convincing"; no "myth" or "debunked". |
| **Defamation**, from critiquing named creators. | Legal | Address claims, not people (§6.6). |
| **Creator links age badly** (new sponsorship, product launch). | Reputational | Vetting checklist, re-vetting at review dates, one link max, none on Speculative notes. |
| **Copyright.** | Legal | Never copy (§5.4); own-words summaries; titles and links only. |
| **Health-data inference** from reading behaviour. | Privacy | §8: no per-user collection. |
| **Scope creep** into a big CMS before any value. | Delivery | Option A and the PR sequence below. |
| **PhyFoodComp licence.** Phytate data on a public page breaches the non-commercial / personal-surface policy. | Licence | §5.4: literature citations only; link to the personal-surface food page; no PhyFoodComp values on claim pages. |

---

## 12. PR sequence (small, independently shippable)

1. **PR 1: content schema and validator, no UI.**
   - `backend/app/evidence_notes/` with a loader for Markdown and YAML
     front-matter files and a `validate` CLI (as `python -m
     app.canonical_foods validate`).
   - CI checks:
     - required fields;
     - tier enum;
     - at least one source;
     - `further_viewing` kept separate from `sources`;
     - a source-domain allowlist (warning, not failure);
     - `next_review_date` present (warns when past due, fails at 6 months
       past due);
     - `status`.
   - The AST import-boundary test from §2.1.
   - One sample note marked `draft`, never served.
   - Value: the guardrails exist before any content does.
2. **PR 2: static "Evidence notes" pages with 3–4 reviewed claims.**
   - `/evidence` index (with the absence rule) and `/evidence/[slug]`,
     prerendered from the files with no database.
   - An `EvidenceNote.svelte` component with tier badges and the
     not-medical-advice footer.
   - Notes #2, #3, #4 and #5, after source review and editorial sign-off,
     each labelled "not yet specialist-reviewed" unless one exists. None
     of them touches supplements, pregnancy, children or a medical
     condition, so none needs the §4.2 specialist gate.
   - A link from `/methodology#limitations`.
   - **Delivers value on its own.**
3. **PR 3: read-only API** `GET /api/evidence-notes` and `/{slug}`.
   - Notes only; no other response schema changes.
   - Includes the regression test that gaps and recommendations are
     unchanged with extra notes loaded.
4. **PR 4: "Related evidence note" link on food detail.**
   - For Established and Emerging notes tied to a canonical key or
     nutrient, as a separate frontend call.
   - Speculative notes appear only as a collapsed link to the claim page.
5. **PR 5: staleness surfacing.**
   - An "Under review" status and an "Updated on" line, driven by the
     changelog.
   - The CI staleness gate moves from warning to failure.
6. **PR 6: remaining starter claims** (#1, #6–#10), batched 2–3 per PR,
   each after source review. #1, #6 and #10 (supplements) and #9 (coeliac
   disease, a medical condition) always wait for specialist sign-off under
   §4.2. #7 and #8 are Emerging, and can publish with editorial sign-off
   (open question 2, answered).
7. **PR 7 (optional): aggregate counters** (§8), only if open question 8
   is answered yes.
8. **Later, only with a reviewer and legal advice:** further-viewing
   links, and tier badges on other content (for example the methodology
   page's existing goals text).

Out of scope throughout:
- personalised claim pages;
- notes in recommendations or the Today gap card;
- notes in the public API;
- any database table for notes;
- any change to gap or scoring logic.
