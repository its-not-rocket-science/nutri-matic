"""Evidence notes: the content format, its validator, and the separation
rule (docs/plans/evidence-tiers-plan.md, PR 1)."""

import ast
import re
import dataclasses
from datetime import date
from pathlib import Path

import pytest
import yaml

from app.canonical_foods.csv_schema import load_file
from app.evidence_notes import schema, version
from app.evidence_notes.schema import EvidenceNoteError, load_dir, parse_note, reference_problems
from app.nutrients import NUTRIENTS

APP = Path(__file__).resolve().parent.parent / "app"
TODAY = date(2026, 12, 2)


# --- the real files ----------------------------------------------------------

def test_every_note_in_the_repo_is_valid_and_its_links_exist():
    result = load_dir()
    assert result.notes
    assert reference_problems(result.notes, set(NUTRIENTS), set(load_file())) == []


def test_a_draft_note_is_never_published():
    result = load_dir()
    drafts = {n.slug for n in result.notes.values() if n.status == "draft"}
    assert not drafts & {n.slug for n in result.published()}


def test_validate_cli_passes(capsys):
    from app.evidence_notes.__main__ import main

    assert main(["validate"]) == 0
    assert "notes" in capsys.readouterr().out


# --- the version stamp ---------------------------------------------------------


def test_the_version_was_bumped_for_every_change_readers_see():
    # if this fails, its message says what to bump and the fingerprint to record
    assert version.version_problem(load_dir(strict_review_dates=False).notes.values()) is None


def test_the_version_is_semver_ish():
    assert re.fullmatch(r"\d+\.\d+\.\d+", version.EVIDENCE_NOTES_VERSION)


def _note(**changes):
    note, problems, _ = _parse(_with(**changes), filename=f"{changes.get('slug', 'salt-and-blood-pressure')}.md")
    assert problems == [], problems
    return note


def test_the_fingerprint_follows_what_readers_see():
    base = [_note()]
    fp = version.fingerprint(base)
    assert version.fingerprint([_note(verdict_plain="Reworded.")]) != fp
    assert version.fingerprint([_note(
        tier="emerging", evidence_breakdown=[{"design": "rct", "certainty": "low", "finding": "x"}],
        sources=[{"type": "rct", "citation": "A trial.", "url": "https://doi.org/x", "accessed": "2026-11-30",
                  "used_for": "x"}], next_review_date="2027-11-30")]) != fp
    assert version.fingerprint([_note(status="withdrawn", withdrawn_reason="Wrong.", withdrawn_on="2026-12-01")]) != fp


def test_the_fingerprint_ignores_drafts_order_and_other_fields():
    fp = version.fingerprint([_note()])
    draft = _note(slug="seed-oils", status="draft", reviewer="PENDING", review_date="")
    assert version.fingerprint([draft, _note()]) == fp
    assert version.fingerprint([_note(agreement="Reworded.", known=["Other."], next_review_date="2027-06-01",
                                      under_review={"since": "2026-12-01", "reason": "x"})]) == fp
    other = _note(slug="seed-oils")
    assert version.fingerprint([_note(), other]) == version.fingerprint([other, _note()])
    assert version.fingerprint([]) != fp


def test_a_stale_version_says_what_to_do():
    problem = version.version_problem([_note()])
    assert f"EVIDENCE_NOTES_FINGERPRINT = \"{version.fingerprint([_note()])}\"" in problem
    assert "bump EVIDENCE_NOTES_VERSION" in problem


def test_the_validate_cli_fails_on_a_stale_version(monkeypatch, capsys):
    from app.evidence_notes import __main__ as cli

    monkeypatch.setattr(cli, "version_problem", lambda notes: "bump it")
    assert cli.main(["validate"]) == 1
    assert "bump it" in capsys.readouterr().err


# --- the rules -----------------------------------------------------------------

def _valid() -> dict:
    """A published note that passes every rule."""
    return {
        "slug": "salt-and-blood-pressure",
        "title": '"Eating less salt lowers blood pressure"',
        "claim_statement": "Reducing salt intake lowers blood pressure.",
        "verdict_plain": "A plain-language verdict.",
        "tier": "established",
        "evidence_breakdown": [{"design": "systematic_review", "certainty": "moderate", "finding": "A finding."}],
        "agreement": "Who agrees and who doesn't.",
        "known": ["Something known."],
        "not_known": ["Something not known."],
        "populations": [],
        "sensitive_topics": [],
        "cost_of_being_wrong": {"level": "low", "reason": "Why."},
        "sources": [{
            "type": "guideline", "citation": "A guideline.", "url": "https://www.gov.uk/example",
            "accessed": "2026-11-30", "used_for": "The main recommendation.",
        }],
        "further_viewing": [],
        "related": {"nutrients": ["sodium"], "canonical_foods": []},
        "reviewer": "Paul",
        "review_date": "2026-11-30",
        "next_review_date": "2028-11-30",
        "specialist_reviewer": None,
        "status": "published",
        "changelog": [{"date": "2026-11-30", "change": "First published."}],
    }


def _parse(data: dict, *, body: str = "The explanation.", filename: str | None = None, today: date = TODAY,
           strict_review_dates: bool = True):
    text = "---\n" + yaml.safe_dump(data, sort_keys=False, allow_unicode=True) + "---\n\n" + body + "\n"
    return parse_note(text, filename=filename or f"{data.get('slug', 'x')}.md", today=today,
                      strict_review_dates=strict_review_dates)


def _problems(data: dict, **kwargs) -> list[str]:
    return _parse(data, **kwargs)[1]


def _with(**changes) -> dict:
    data = _valid()
    data.update(changes)
    return data


def test_a_complete_published_note_passes():
    note, problems, warnings = _parse(_valid())
    assert problems == [] and warnings == []
    assert note.tier == "established" and note.related_nutrients == ("sodium",)


@pytest.mark.parametrize("change, expected", [
    ({"colour": "red"}, "unknown fields: colour"),
    ({"tier": "probable"}, "tier 'probable' is not one of"),
    ({"status": "live"}, "status 'live' is not one of"),
    ({"not_known": []}, "not_known must list at least one"),
    ({"sources": []}, "sources must list at least one"),
    ({"verdict_plain": ""}, "verdict_plain is required"),
    ({"evidence_breakdown": []}, "evidence_breakdown is required once published"),
    ({"title": '"The seed oil myth"'}, "title uses 'myth'"),
    ({"title": '"Debunked: carbs make you fat"'}, "title uses 'debunked'"),
    ({"title": 2024}, "title must be text, not int"),
    ({"reviewer": "PENDING"}, "only a draft may be unsigned"),
    ({"review_date": "30/11/2026"}, "is not a YYYY-MM-DD date"),
    ({"next_review_date": "2026-11-01"}, "next_review_date must be after review_date"),
    ({"next_review_date": "2029-01-01"}, "more than 24 months after review_date"),
    ({"status": "withdrawn"}, "withdrawn_reason is required"),
    ({"status": "withdrawn", "withdrawn_reason": "x"}, "withdrawn_on is required"),
    ({"withdrawn_reason": "Superseded."}, "withdrawn_reason is only for a withdrawn note"),
    ({"withdrawn_on": "2026-12-01"}, "withdrawn_on is only for a withdrawn note"),
    ({"status": "withdrawn", "withdrawn_reason": "x", "withdrawn_on": "2027-01-01"},
     "withdrawn_on 2027-01-01 is in the future"),
    ({"status": "withdrawn", "withdrawn_reason": "x", "withdrawn_on": "2026-11-01"},
     "withdrawn_on must not be before review_date"),
    ({"cost_of_being_wrong": {"level": "huge", "reason": "x"}}, "cost_of_being_wrong.level 'huge'"),
    ({"sensitive_topics": ["dieting"]}, "sensitive_topics 'dieting' is not one of"),
])
def test_rule_violations_are_reported(change, expected):
    assert any(expected in p for p in _problems(_with(**change))), _problems(_with(**change))


def test_the_slug_must_match_the_file_name():
    assert any("must equal the file name" in p for p in _problems(_valid(), filename="salt.md"))
    assert any("lowercase words joined by hyphens" in p
               for p in _problems(_with(slug="Salt_BP"), filename="Salt_BP.md"))


def test_a_slug_may_not_take_a_fixed_evidence_page_address():
    assert any("is reserved for a fixed page" in p
               for p in _problems(_with(slug="policy"), filename="policy.md"))


def test_every_problem_in_a_note_is_reported_at_once():
    problems = _problems(_with(tier="probable", not_known=[], sources=[]))
    assert len(problems) >= 3


def test_an_emerging_note_may_be_reviewed_at_most_every_twelve_months():
    data = _with(tier="emerging", next_review_date="2028-01-01")
    assert any("more than 12 months" in p for p in _problems(data))


# --- source policy (plan 5) -------------------------------------------------

@pytest.mark.parametrize("url", [
    "https://www.youtube.com/watch?v=abc", "https://youtu.be/abc", "https://www.newscientist.com/article/1",
    "https://someone.substack.com/p/x", "https://www.instagram.com/x",
])
def test_creators_and_media_are_never_a_source(url):
    data = _valid()
    data["sources"][0]["url"] = url
    assert any("pointers, not evidence" in p for p in _problems(data))


def test_a_source_outside_the_usual_domains_only_warns():
    data = _valid()
    data["sources"][0]["url"] = "https://www.example-journal.org/article/1"
    note, problems, warnings = _parse(data)
    assert problems == [] and any("outside the usual primary-source domains" in w for w in warnings)


def _viewing(url="https://www.youtube.com/watch?v=abc"):
    return {"title": "An explainer", "url": url, "creator": "A creator", "vetted_on": "2026-11-30",
            "vetted_by": "Paul", "vetting_notes": "Checklist 1-7 done."}


def test_one_vetted_further_viewing_link_is_allowed():
    assert _problems(_with(further_viewing=[_viewing()])) == []


@pytest.mark.parametrize("data, expected", [
    (_with(further_viewing=[_viewing(), _viewing("https://youtu.be/def")]), "at most one link"),
    (_with(tier="speculative", evidence_breakdown=[{"design": "animal", "certainty": "not_graded", "finding": "x"}],
           further_viewing=[_viewing()]), "not allowed on a speculative note"),
    (_with(further_viewing=[_viewing("https://www.gov.uk/example")]), "is also a source"),
    (_with(further_viewing=[{**_viewing(), "vetting_notes": ""}]), "vetting_notes is required"),
])
def test_further_viewing_rules(data, expected):
    assert any(expected in p for p in _problems(data))


# --- tiers match the evidence (plan 5.1) ------------------------------------

def test_an_established_note_needs_a_guideline_or_review():
    data = _with(evidence_breakdown=[{"design": "cohort", "certainty": "low", "finding": "x"}])
    data["sources"][0]["type"] = "cohort"
    assert any("an established note needs" in p for p in _problems(data))


def test_an_emerging_note_needs_human_evidence():
    data = _with(tier="emerging", next_review_date="2027-11-30",
                 evidence_breakdown=[{"design": "animal", "certainty": "not_graded", "finding": "x"}])
    data["sources"][0]["type"] = "mechanistic"
    assert any("needs human evidence" in p for p in _problems(data))


def test_a_speculative_note_may_rest_on_animal_work():
    data = _with(tier="speculative", next_review_date="2027-11-30",
                 evidence_breakdown=[{"design": "animal", "certainty": "not_graded", "finding": "x"}])
    data["sources"][0]["type"] = "animal"
    assert _problems(data) == []


# --- governance (plan 4) ----------------------------------------------------

@pytest.mark.parametrize("change", [
    {"sensitive_topics": ["supplements"]},
    {"sensitive_topics": ["pregnancy"]},
    {"cost_of_being_wrong": {"level": "higher", "reason": "Megadoses."}},
])
def test_sensitive_or_higher_risk_notes_need_a_specialist_to_publish(change):
    assert any("needs specialist_reviewer" in p for p in _problems(_with(**change)))
    signed = _with(**change, specialist_reviewer={"name": "A Name", "credential": "RD (HCPC)", "date": "2026-11-30"})
    assert _problems(signed) == []
    assert _problems(_with(**change, status="draft")) == []  # a draft may wait for one


def test_a_future_specialist_sign_off_does_not_authorise_publishing():
    # a scheduled review is not a completed one
    data = _with(sensitive_topics=["supplements"],
                 specialist_reviewer={"name": "A Name", "credential": "RD (HCPC)", "date": "2099-01-01"})
    note, problems, _ = _parse(data)
    assert note is None
    assert any("specialist_reviewer.date 2099-01-01 is in the future" in p for p in problems)


@pytest.mark.parametrize("data, field", [
    (_with(review_date="2026-12-25", next_review_date="2027-12-25"), "review_date"),
    (_with(further_viewing=[{**_viewing(), "vetted_on": "2027-01-01"}]), "further_viewing[0].vetted_on"),
    (_with(changelog=[{"date": "2027-01-01", "change": "x"}]), "changelog[0].date"),
])
def test_dates_of_completed_steps_cannot_be_in_the_future(data, field):
    assert any(f"{field} " in p and "is in the future" in p for p in _problems(data))


def test_timestamps_are_rejected_and_every_other_problem_is_still_reported():
    text = (
        "---\n" + yaml.safe_dump(_with(not_known=[]), sort_keys=False)
        .replace("review_date: '2026-11-30'", "review_date: 2026-11-30T00:00:00Z")
        .replace("accessed: '2026-11-30'", "accessed: 2026-11-30 10:00:00")
        + "---\n\nThe explanation.\n"
    )
    assert "review_date: 2026-11-30T00:00:00Z" in text and "accessed: 2026-11-30 10:00:00" in text
    note, problems, _ = parse_note(text, filename="salt-and-blood-pressure.md", today=TODAY)
    assert note is None
    assert any(p.startswith("salt-and-blood-pressure.md: review_date ") and "not a YYYY-MM-DD date" in p
               for p in problems)
    assert any("sources[0].accessed" in p and "not a YYYY-MM-DD date" in p for p in problems)
    assert any("not_known must list" in p for p in problems)


def test_a_source_accessed_in_the_future_is_rejected():
    data = _valid()
    data["sources"][0]["accessed"] = "2027-01-01"
    assert any("sources[0].accessed 2027-01-01 is in the future" in p for p in _problems(data))


def test_a_published_note_past_its_review_date_fails():
    data = _with(next_review_date="2027-06-01")
    assert _problems(data, today=date(2027, 6, 1)) == []
    problems = _problems(data, today=date(2027, 6, 2))
    assert any("review overdue since 2027-06-01" in p and "under_review" in p for p in problems)


def test_under_review_lets_an_overdue_note_pass_for_six_months():
    data = _with(next_review_date="2027-06-01",
                 under_review={"since": "2027-06-01", "reason": "Its review fell due."})
    note, problems, warnings = _parse(data, today=date(2027, 7, 1))
    assert problems == [] and any("under review since 2027-06-01" in w for w in warnings)
    assert note.under_review == schema.UnderReview(date(2027, 6, 1), "Its review fell due.")
    assert any("review overdue by" in p for p in _problems(data, today=date(2028, 1, 1)))


def test_the_running_app_only_warns_about_review_dates():
    # so one stale note can't make every note fail closed on a live server
    data = _with(next_review_date="2027-06-01")
    for today in (date(2027, 7, 1), date(2028, 1, 1)):
        note, problems, warnings = _parse(data, today=today, strict_review_dates=False)
        assert problems == [] and note is not None and warnings
    assert note.review_expired(date(2028, 1, 1)) and not note.review_expired(date(2027, 7, 1))
    assert note.days_overdue(date(2027, 5, 1)) == 0 and note.days_overdue(date(2027, 6, 3)) == 2


@pytest.mark.parametrize("under_review, expected", [
    ({"since": "2026-12-01"}, "under_review.reason is required"),
    ({"since": "2027-01-01", "reason": "x"}, "under_review.since 2027-01-01 is in the future"),
    ({"since": "2026-12-01", "reason": "x", "by": "me"}, "under_review has unknown keys: by"),
    ("yes", "under_review must be null or a mapping"),
])
def test_under_review_rules(under_review, expected):
    assert any(expected in p for p in _problems(_with(under_review=under_review)))


@pytest.mark.parametrize("status, extra", [
    ("draft", {"reviewer": "PENDING", "review_date": ""}),
    ("withdrawn", {"withdrawn_reason": "Superseded.", "withdrawn_on": "2026-12-01"}),
])
def test_only_a_published_note_can_be_under_review(status, extra):
    data = _with(status=status, under_review={"since": "2026-12-01", "reason": "x"}, **extra)
    assert any("under_review is only for a published note" in p for p in _problems(data))


def test_updated_on_is_the_latest_substantive_change():
    data = _with(changelog=[
        {"date": "2026-11-30", "change": "First published."},
        {"date": "2026-12-01", "change": "Corrected the salt target, because it was misread.", "substantive": True},
        {"date": "2026-12-02", "change": "Fixed a typo."},
    ])
    note, problems, _ = _parse(data)
    assert problems == [] and note.updated_on == date(2026, 12, 1)
    assert _parse(_valid())[0].updated_on is None
    assert any("changelog[0].substantive must be true or false" in p
               for p in _problems(_with(changelog=[{"date": "2026-11-30", "change": "x", "substantive": "yes"}])))


def test_an_overdue_draft_or_withdrawn_note_does_not_fail():
    draft = _with(status="draft", next_review_date="2027-01-01")
    withdrawn = _with(status="withdrawn", withdrawn_reason="Superseded.", withdrawn_on="2026-12-01",
                      next_review_date="2027-01-01")
    assert _problems(draft, today=date(2028, 6, 1)) == []
    assert _problems(withdrawn, today=date(2028, 6, 1)) == []


def test_a_withdrawn_note_keeps_its_date_and_reason():
    data = _with(status="withdrawn", withdrawn_reason="A new SACN report changed the advice.",
                 withdrawn_on="2026-12-01")
    note, problems, _ = _parse(data)
    assert problems == []
    assert (note.withdrawn_on, note.withdrawn_reason) == (date(2026, 12, 1), "A new SACN report changed the advice.")


def test_a_published_note_cannot_contain_todo():
    assert any("still contains TODO" in p for p in _problems(_valid(), body="TODO: write this."))


def test_a_draft_may_be_unsigned_and_unfinished():
    draft = _with(status="draft", reviewer="PENDING", review_date="", verdict_plain="", evidence_breakdown=[],
                  agreement="")
    assert _problems(draft, body="TODO") == []


@pytest.mark.parametrize("body, expected", [
    ("Some <b>bold</b> text.", "contains HTML"),
    ("<script>alert(1)</script>", "contains HTML"),
    ("See [the report](https://www.gov.uk/x).", "contains a link"),
    ("See https://www.gov.uk/x for more.", "contains a link"),
])
def test_the_body_is_plain_text_without_html_or_links(body, expected):
    assert any(expected in p for p in _problems(_valid(), body=body))


def test_a_plain_body_with_paragraphs_and_bullets_passes():
    assert _problems(_valid(), body="A paragraph.\n\n- A bullet.\n- Another, with 3 < 4 maths.") == []


def test_overclaiming_words_warn():
    _, problems, warnings = _parse(_with(verdict_plain="It is proven that salt cures nothing."))
    assert problems == [] and any("'proven'" in w for w in warnings)


# --- file format --------------------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    ("﻿---\nslug: x\n---\n", "byte-order mark"),
    ("slug: x\n", "must start with YAML front-matter"),
    ("---\n- a\n- b\n---\n", "must be a mapping"),
    ("---\nslug: [unclosed\n---\n", "not valid YAML"),
])
def test_malformed_files_are_rejected(text, expected):
    assert any(expected in p for p in parse_note(text, filename="x.md", today=TODAY)[1])


def test_load_dir_reports_every_file_and_loads_nothing_on_failure(tmp_path):
    (tmp_path / "a.md").write_text("no front matter", encoding="utf-8")
    (tmp_path / "b.md").write_text("also none", encoding="utf-8")
    with pytest.raises(EvidenceNoteError) as e:
        load_dir(tmp_path, today=TODAY)
    assert len(e.value.problems) == 2


def test_unknown_related_keys_are_reported():
    note, _, _ = _parse(_with(related={"nutrients": ["sodium", "vitamin_z"], "canonical_foods": ["no_such.raw"]}))
    problems = reference_problems({note.slug: note}, set(NUTRIENTS), set(load_file()))
    assert any("'vitamin_z'" in p for p in problems) and any("'no_such.raw'" in p for p in problems)


# --- separation rule (plan 2.1) ---------------------------------------------

def _numeric(tp) -> bool:
    return any(t in str(tp) for t in ("int", "float", "Decimal"))


def test_a_note_has_no_numeric_field_a_calculation_could_use():
    classes = [schema.EvidenceNote, schema.Source, schema.FurtherViewing, schema.EvidenceItem,
               schema.SpecialistReview, schema.ChangelogEntry, schema.UnderReview]
    numeric = [f"{c.__name__}.{f.name}" for c in classes for f in dataclasses.fields(c) if _numeric(f.type)]
    assert numeric == []


# Modules that compute gaps, targets, scores or recommendations, or serve
# them. None may ever import evidence notes (plan 2.1).
NEVER_IMPORT = [
    "nutrient_gap_analysis.py", "nutrient_targets.py", "nutrients.py", "scoring.py", "optimizer.py",
    "complement.py", "recommendation_scoring.py", "recommendation_safety.py", "recommendation_provenance.py",
    "recommendation_params.py", "goal_nutrient_priorities.py", "goals.py", "aggregation.py",
    "bioavailability.py", "routers/diary.py", "routers/recommendations.py", "routers/foods.py",
    "routers/public_api.py",
] + sorted(p.name for p in APP.glob("recommend_*.py"))

# Modules allowed to import evidence notes: only the read-only router that
# serves published notes (PR 2). Adding one is a deliberate decision.
ALLOWED_IMPORTERS: set[str] = {"routers/evidence.py"}


def _imports_evidence_notes(path: Path) -> bool:
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import) and any("evidence_notes" in a.name for a in node.names):
            return True
        if isinstance(node, ast.ImportFrom):
            if "evidence_notes" in (node.module or "") or any(a.name == "evidence_notes" for a in node.names):
                return True
    return False


@pytest.mark.parametrize("module", NEVER_IMPORT)
def test_gap_scoring_and_recommendation_code_never_imports_evidence_notes(module):
    path = APP / module
    assert path.exists(), f"{module} moved: update NEVER_IMPORT"
    assert not _imports_evidence_notes(path)


def test_only_allowed_modules_import_evidence_notes():
    importers = {
        str(p.relative_to(APP)).replace("\\", "/")
        for p in APP.rglob("*.py")
        if "evidence_notes" not in p.parts and _imports_evidence_notes(p)
    }
    assert importers <= ALLOWED_IMPORTERS


def test_the_boundary_check_detects_an_import(tmp_path):
    for line in ("from .evidence_notes import schema", "import app.evidence_notes.schema",
                 "from app import evidence_notes", "from ..evidence_notes.schema import load_dir"):
        path = tmp_path / "m.py"
        path.write_text(line + "\n", encoding="utf-8")
        assert _imports_evidence_notes(path), line


def test_no_database_table_holds_evidence_notes():
    from app.database import Base

    assert not [t for t in Base.metadata.tables if "evidence" in t or "claim" in t]
