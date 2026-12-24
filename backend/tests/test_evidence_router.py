"""The read-only evidence-notes API (docs/plans/evidence-tiers-plan.md, PR 2).
Off unless EVIDENCE_NOTES_ENABLED is set; serves published notes only."""

from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from app.evidence_notes.version import EVIDENCE_NOTES_VERSION
from app.main import app
from app.routers import evidence


def _note(slug: str, status: str = "published", **changes) -> str:
    data = {
        "slug": slug,
        "title": f'"A claim about {slug}"',
        "claim_statement": "A neutral statement.",
        "verdict_plain": "A verdict.",
        "tier": "established",
        "evidence_breakdown": [{"design": "guideline", "certainty": "not_graded", "finding": "A finding."}],
        "agreement": "Who agrees.",
        "known": ["Known."],
        "not_known": ["Not known."],
        "cost_of_being_wrong": {"level": "low", "reason": "Why."},
        "sources": [{"type": "guideline", "citation": "A guideline.", "url": "https://www.gov.uk/x",
                     "accessed": "2026-11-30", "used_for": "The point."}],
        "reviewer": "Paul",
        "review_date": "2026-11-30",
        "next_review_date": "2028-11-30",
        "specialist_reviewer": None,
        "status": status,
    }
    data.update(changes)
    return "---\n" + yaml.safe_dump(data, sort_keys=False) + "---\n\nThe explanation.\n"


@pytest.fixture
def notes_dir(tmp_path, monkeypatch):
    (tmp_path / "salt.md").write_text(_note("salt"), encoding="utf-8")
    (tmp_path / "fibre.md").write_text(_note("fibre", status="draft", reviewer="PENDING", review_date=""),
                                       encoding="utf-8")
    (tmp_path / "old.md").write_text(_note("old", status="withdrawn", withdrawn_reason="Superseded.",
                                           withdrawn_on="2026-12-01"),
                                     encoding="utf-8")
    monkeypatch.setattr(evidence, "NOTES_PATH", tmp_path)
    evidence._loaded.cache_clear()
    yield tmp_path
    evidence._loaded.cache_clear()


@pytest.fixture
def enabled(monkeypatch):
    monkeypatch.setenv(evidence.ENABLED_ENV_VAR, "1")


client = TestClient(app)


@pytest.mark.parametrize("value", ["", "0", "false", "no", "yes"])
def test_everything_is_404_unless_the_flag_is_on(notes_dir, monkeypatch, value):
    monkeypatch.setenv(evidence.ENABLED_ENV_VAR, value)
    assert client.get("/api/evidence-notes").status_code == 404
    assert client.get("/api/evidence-notes/salt").status_code == 404
    assert client.get("/api/evidence-notes/policy").status_code == 404


def test_the_flag_is_off_when_unset(notes_dir, monkeypatch):
    monkeypatch.delenv(evidence.ENABLED_ENV_VAR, raising=False)
    assert client.get("/api/evidence-notes").status_code == 404
    assert client.get("/api/evidence-notes/policy").status_code == 404


def test_only_published_notes_are_listed(notes_dir, enabled):
    res = client.get("/api/evidence-notes")
    assert res.status_code == 200
    assert [n["slug"] for n in res.json()] == ["salt"]
    assert res.json()[0] == {
        "slug": "salt", "title": '"A claim about salt"', "claim_statement": "A neutral statement.",
        "tier": "established", "specialist_reviewed": False, "review_overdue": False, "under_review": False,
    }


@pytest.mark.parametrize("slug", ["fibre", "missing"])
def test_drafts_and_unknown_notes_are_404(notes_dir, enabled, slug):
    assert client.get(f"/api/evidence-notes/{slug}").status_code == 404


def test_a_withdrawn_note_serves_only_its_title_date_and_reason(notes_dir, enabled):
    res = client.get("/api/evidence-notes/old")
    assert res.status_code == 200
    # nothing of the withdrawn content: no verdict, tier, sources or body
    assert res.json() == {
        "status": "withdrawn", "evidence_notes_version": EVIDENCE_NOTES_VERSION, "slug": "old",
        "title": '"A claim about old"',
        "withdrawn_on": "2026-12-01", "withdrawn_reason": "Superseded.",
    }


def test_a_withdrawn_note_is_404_while_the_flag_is_off(notes_dir, monkeypatch):
    monkeypatch.delenv(evidence.ENABLED_ENV_VAR, raising=False)
    assert client.get("/api/evidence-notes/old").status_code == 404


def test_a_published_note_says_it_is_published_and_which_version(notes_dir, enabled):
    body = client.get("/api/evidence-notes/salt").json()
    assert body["status"] == "published"
    assert body["evidence_notes_version"] == EVIDENCE_NOTES_VERSION


def test_a_published_note_is_served_in_full(notes_dir, enabled):
    body = client.get("/api/evidence-notes/salt").json()
    assert body["verdict_plain"] == "A verdict."
    assert body["not_known"] == ["Not known."]
    assert body["sources"][0]["url"] == "https://www.gov.uk/x"
    assert body["further_viewing"] == []
    assert body["specialist_reviewed"] is False and body["specialist_reviewer_name"] is None
    assert body["review_overdue"] is False and body["under_review"] is False
    assert body["under_review_since"] is None and body["updated_on"] is None
    assert body["body"] == "The explanation."



# --- corrections inbox (plan 4.3, 10 Q6) ------------------------------------------


@pytest.fixture
def no_inbox(monkeypatch):
    monkeypatch.delenv(evidence.CORRECTIONS_EMAIL_ENV_VAR, raising=False)
    monkeypatch.delenv(evidence.CORRECTIONS_DAYS_ENV_VAR, raising=False)


def test_without_an_inbox_a_note_offers_no_report_link(notes_dir, enabled, no_inbox):
    body = client.get("/api/evidence-notes/salt").json()
    assert body["corrections_email"] is None and body["corrections_response_days"] is None


def test_a_note_carries_the_corrections_address_and_reply_time(notes_dir, enabled, no_inbox, monkeypatch):
    monkeypatch.setenv(evidence.CORRECTIONS_EMAIL_ENV_VAR, " corrections@example.org ")
    monkeypatch.setenv(evidence.CORRECTIONS_DAYS_ENV_VAR, "10")
    body = client.get("/api/evidence-notes/salt").json()
    assert body["corrections_email"] == "corrections@example.org"
    assert body["corrections_response_days"] == 10


@pytest.mark.parametrize("value", ["not-an-address", "a@b", "a@example.org?cc=x@example.org",
                                   "a@example.org,b@example.org", "a@example.org&body=x",
                                   "reports%41@example.org"])
def test_an_invalid_address_hides_the_link(notes_dir, enabled, no_inbox, monkeypatch, value):
    monkeypatch.setenv(evidence.CORRECTIONS_EMAIL_ENV_VAR, value)
    monkeypatch.setenv(evidence.CORRECTIONS_DAYS_ENV_VAR, "10")
    body = client.get("/api/evidence-notes/salt").json()
    assert body["corrections_email"] is None and body["corrections_response_days"] is None


@pytest.mark.parametrize("value", ["0", "61", "ten", "-3", "2.5"])
def test_an_invalid_reply_time_is_left_out(notes_dir, enabled, no_inbox, monkeypatch, value):
    monkeypatch.setenv(evidence.CORRECTIONS_EMAIL_ENV_VAR, "corrections@example.org")
    monkeypatch.setenv(evidence.CORRECTIONS_DAYS_ENV_VAR, value)
    body = client.get("/api/evidence-notes/salt").json()
    assert body["corrections_email"] == "corrections@example.org"
    assert body["corrections_response_days"] is None


def test_a_withdrawn_note_offers_no_report_link(notes_dir, enabled, no_inbox, monkeypatch):
    monkeypatch.setenv(evidence.CORRECTIONS_EMAIL_ENV_VAR, "corrections@example.org")
    body = client.get("/api/evidence-notes/old").json()
    assert "corrections_email" not in body

# --- staleness (PR 5) ---------------------------------------------------------

from datetime import date


@pytest.fixture
def clock(monkeypatch):
    def set_today(d: date):
        monkeypatch.setattr(evidence, "_today", lambda: d)
    return set_today


def _write(notes_dir, slug, **changes):
    (notes_dir / f"{slug}.md").write_text(_note(slug, **changes), encoding="utf-8")
    evidence._loaded.cache_clear()


def test_an_overdue_note_is_still_served_with_its_notice(notes_dir, enabled, clock):
    clock(date(2028, 12, 1))
    body = client.get("/api/evidence-notes/salt").json()
    assert body["review_overdue"] is True and body["next_review_date"] == "2028-11-30"
    assert client.get("/api/evidence-notes").json()[0]["review_overdue"] is True


def test_a_note_too_long_overdue_is_hidden_without_hiding_the_others(notes_dir, enabled, clock):
    # sugar is due 2027-06-01; 183 days later is 2027-12-01. Files load once,
    # but each request judges them against that day
    _write(notes_dir, "sugar", next_review_date="2027-06-01")
    clock(date(2027, 12, 1))
    assert {n["slug"] for n in client.get("/api/evidence-notes").json()} == {"salt", "sugar"}
    clock(date(2027, 12, 2))
    assert [n["slug"] for n in client.get("/api/evidence-notes").json()] == ["salt"]
    assert client.get("/api/evidence-notes/sugar").status_code == 404
    assert client.get("/api/evidence-notes/salt").status_code == 200


def test_a_note_under_review_shows_since_when_and_why(notes_dir, enabled):
    _write(notes_dir, "salt", under_review={"since": "2026-12-01", "reason": "A new SACN report was published."})
    body = client.get("/api/evidence-notes/salt").json()
    assert body["under_review"] is True
    assert body["under_review_since"] == "2026-12-01"
    assert body["under_review_reason"] == "A new SACN report was published."


def test_updated_on_comes_from_the_latest_substantive_change(notes_dir, enabled):
    _write(notes_dir, "salt", changelog=[
        {"date": "2026-11-30", "change": "First published."},
        {"date": "2026-12-01", "change": "Corrected the target.", "substantive": True},
    ])
    body = client.get("/api/evidence-notes/salt").json()
    assert body["updated_on"] == "2026-12-01"
    assert [c["substantive"] for c in body["changelog"]] == [False, True]


def test_invalid_files_fail_closed(notes_dir, enabled):
    (notes_dir / "broken.md").write_text("no front matter", encoding="utf-8")
    evidence._loaded.cache_clear()
    assert client.get("/api/evidence-notes").json() == []
    assert client.get("/api/evidence-notes/salt").status_code == 404


def test_each_repo_note_is_served_exactly_when_it_is_published(monkeypatch, enabled):
    from app.evidence_notes.schema import load_dir

    repo = load_dir()
    monkeypatch.setattr(evidence, "NOTES_PATH", Path(evidence.NOTES_DIR))
    evidence._loaded.cache_clear()
    try:
        listed = {n["slug"] for n in client.get("/api/evidence-notes").json()}
        assert listed == {n.slug for n in repo.published()}
        for note in repo.notes.values():
            res = client.get(f"/api/evidence-notes/{note.slug}")
            if note.status == "draft":
                assert res.status_code == 404, note.slug
            else:
                assert res.status_code == 200 and res.json()["status"] == note.status, note.slug
    finally:
        evidence._loaded.cache_clear()


# --- notes for a food (PR 4) ------------------------------------------------

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.database import Base, get_db


@pytest.fixture
def catalogue():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    db = Session()

    def food(name):
        f = models.Food(name=name, protein_g_per_100g=0.0, amino_acids={})
        db.add(f)
        db.flush()
        return f

    sunflower, rapeseed, butter, other = food("Oil, sunflower"), food("Oil, canola"), food("Butter"), food("Cake")
    oil = models.CanonicalFood(key="oil_sunflower.unspecified", concept="oil_sunflower", preparation_state="unspecified",
                               display_name_en_gb="Sunflower oil", default_food_id=sunflower.id)
    rape = models.CanonicalFood(key="oil_rapeseed.unspecified", concept="oil_rapeseed", preparation_state="unspecified",
                                display_name_en_gb="Rapeseed oil")
    db.add_all([oil, rape])
    db.flush()
    db.add_all([
        models.CanonicalMember(canonical_food_id=rape.id, food_id=rapeseed.id, match_method="reviewed",
                               confidence="high", role="member"),
        # an excluded row is explicitly not that canonical food
        models.CanonicalMember(canonical_food_id=rape.id, food_id=other.id, match_method="reviewed",
                               confidence="high", role="excluded"),
    ])
    db.commit()
    ids = {"sunflower": sunflower.id, "rapeseed": rapeseed.id, "butter": butter.id, "cake": other.id}

    def override():
        s = Session()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = override
    yield ids
    app.dependency_overrides.pop(get_db, None)
    db.close()


@pytest.fixture
def linked_notes(tmp_path, monkeypatch):
    oils = {"nutrients": [], "canonical_foods": ["oil_sunflower.unspecified", "oil_rapeseed.unspecified"]}
    (tmp_path / "oils.md").write_text(_note("oils", related=oils), encoding="utf-8")
    (tmp_path / "oils-future.md").write_text(_note(
        "oils-future", tier="speculative", related=oils,
        evidence_breakdown=[{"design": "animal", "certainty": "not_graded", "finding": "x"}],
        sources=[{"type": "animal", "citation": "A study.", "url": "https://doi.org/x", "accessed": "2026-11-30",
                  "used_for": "x"}],
        next_review_date="2027-11-30"), encoding="utf-8")
    (tmp_path / "oils-gone.md").write_text(_note("oils-gone", status="withdrawn", withdrawn_reason="Wrong.",
                                                 withdrawn_on="2026-12-01", related=oils), encoding="utf-8")
    (tmp_path / "oils-draft.md").write_text(_note("oils-draft", status="draft", reviewer="PENDING", review_date="",
                                                  related=oils), encoding="utf-8")
    (tmp_path / "salt.md").write_text(_note("salt", related={"nutrients": ["sodium"], "canonical_foods": []}),
                                      encoding="utf-8")
    monkeypatch.setattr(evidence, "NOTES_PATH", tmp_path)
    evidence._loaded.cache_clear()
    yield
    evidence._loaded.cache_clear()


def _for_food(food_id):
    return client.get(f"/api/evidence-notes/for-food/{food_id}")


@pytest.mark.parametrize("which", ["sunflower", "rapeseed"])
def test_a_food_gets_published_notes_for_its_canonical_food(catalogue, linked_notes, enabled, which):
    # sunflower is the canonical's default food, rapeseed a reviewed member
    res = _for_food(catalogue[which])
    assert res.status_code == 200
    # established first; the speculative note comes last; drafts and withdrawn notes never
    assert [n["slug"] for n in res.json()] == ["oils", "oils-future"]
    assert [n["tier"] for n in res.json()] == ["established", "speculative"]


def test_overdue_or_under_review_notes_drop_out_of_food_links(catalogue, linked_notes, enabled, clock):
    # oils is due 2028-11-30, oils-future 2027-11-30
    clock(date(2027, 12, 1))
    assert [n["slug"] for n in _for_food(catalogue["sunflower"]).json()] == ["oils"]
    clock(date(2028, 12, 1))
    assert _for_food(catalogue["sunflower"]).json() == []


def test_a_note_under_review_drops_out_of_food_links(catalogue, linked_notes, enabled):
    notes_path = evidence.NOTES_PATH
    oils = {"nutrients": [], "canonical_foods": ["oil_sunflower.unspecified"]}
    (notes_path / "oils.md").write_text(
        _note("oils", related=oils, under_review={"since": "2026-12-01", "reason": "New review."}), encoding="utf-8")
    evidence._loaded.cache_clear()
    assert [n["slug"] for n in _for_food(catalogue["sunflower"]).json()] == ["oils-future"]
    # still readable on its own page
    assert client.get("/api/evidence-notes/oils").json()["under_review"] is True


@pytest.mark.parametrize("which", ["butter", "cake"])
def test_unrelated_and_excluded_foods_get_no_notes(catalogue, linked_notes, enabled, which):
    # a nutrient link (salt -> sodium) never puts a note on a food page
    assert _for_food(catalogue[which]).json() == []


def test_an_unknown_food_gets_no_notes(catalogue, linked_notes, enabled):
    assert _for_food(999_999).json() == []


def test_notes_for_a_food_are_404_while_the_flag_is_off(catalogue, linked_notes, monkeypatch):
    monkeypatch.delenv(evidence.ENABLED_ENV_VAR, raising=False)
    assert _for_food(catalogue["sunflower"]).status_code == 404


def test_food_responses_themselves_carry_no_notes(catalogue, linked_notes, enabled):
    # notes are fetched separately; the food endpoint's schema has no evidence field
    from app import schemas

    assert not [f for f in schemas.FoodOut.model_fields if "evidence" in f or "claim" in f]


# --- policy page details (/evidence/policy) -----------------------------------

def test_the_policy_details_come_from_the_same_settings_as_the_notes(notes_dir, enabled, no_inbox, monkeypatch):
    monkeypatch.setenv(evidence.CORRECTIONS_EMAIL_ENV_VAR, "corrections@example.org")
    monkeypatch.setenv(evidence.CORRECTIONS_DAYS_ENV_VAR, "10")
    policy = client.get("/api/evidence-notes/policy").json()
    note = client.get("/api/evidence-notes/salt").json()
    assert policy == {"evidence_notes_version": evidence.EVIDENCE_NOTES_VERSION,
                      "corrections_email": "corrections@example.org", "corrections_response_days": 10}
    assert (note["corrections_email"], note["corrections_response_days"]) == ("corrections@example.org", 10)


def test_the_policy_details_are_empty_without_an_inbox(notes_dir, enabled, no_inbox):
    body = client.get("/api/evidence-notes/policy").json()
    assert body["corrections_email"] is None and body["corrections_response_days"] is None


def test_the_policy_details_hide_an_invalid_address_and_its_reply_time(notes_dir, enabled, no_inbox, monkeypatch):
    monkeypatch.setenv(evidence.CORRECTIONS_EMAIL_ENV_VAR, "not an address")
    monkeypatch.setenv(evidence.CORRECTIONS_DAYS_ENV_VAR, "10")
    body = client.get("/api/evidence-notes/policy").json()
    assert body["corrections_email"] is None and body["corrections_response_days"] is None
