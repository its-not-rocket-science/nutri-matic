"""The read-only evidence-notes API (docs/plans/evidence-tiers-plan.md, PR 2).
Off unless EVIDENCE_NOTES_ENABLED is set; serves published notes only."""

from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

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
    (tmp_path / "old.md").write_text(_note("old", status="withdrawn", withdrawn_reason="Superseded."),
                                     encoding="utf-8")
    monkeypatch.setattr(evidence, "NOTES_PATH", tmp_path)
    evidence._published.cache_clear()
    yield tmp_path
    evidence._published.cache_clear()


@pytest.fixture
def enabled(monkeypatch):
    monkeypatch.setenv(evidence.ENABLED_ENV_VAR, "1")


client = TestClient(app)


@pytest.mark.parametrize("value", ["", "0", "false", "no", "yes"])
def test_everything_is_404_unless_the_flag_is_on(notes_dir, monkeypatch, value):
    monkeypatch.setenv(evidence.ENABLED_ENV_VAR, value)
    assert client.get("/api/evidence-notes").status_code == 404
    assert client.get("/api/evidence-notes/salt").status_code == 404


def test_the_flag_is_off_when_unset(notes_dir, monkeypatch):
    monkeypatch.delenv(evidence.ENABLED_ENV_VAR, raising=False)
    assert client.get("/api/evidence-notes").status_code == 404


def test_only_published_notes_are_listed(notes_dir, enabled):
    res = client.get("/api/evidence-notes")
    assert res.status_code == 200
    assert [n["slug"] for n in res.json()] == ["salt"]
    assert res.json()[0] == {
        "slug": "salt", "title": '"A claim about salt"', "claim_statement": "A neutral statement.",
        "tier": "established", "specialist_reviewed": False,
    }


@pytest.mark.parametrize("slug", ["fibre", "old", "missing"])
def test_drafts_withdrawn_and_unknown_notes_are_404(notes_dir, enabled, slug):
    assert client.get(f"/api/evidence-notes/{slug}").status_code == 404


def test_a_published_note_is_served_in_full(notes_dir, enabled):
    body = client.get("/api/evidence-notes/salt").json()
    assert body["verdict_plain"] == "A verdict."
    assert body["not_known"] == ["Not known."]
    assert body["sources"][0]["url"] == "https://www.gov.uk/x"
    assert body["further_viewing"] == []
    assert body["specialist_reviewed"] is False and body["specialist_reviewer_name"] is None
    assert body["review_overdue"] is False
    assert body["body"] == "The explanation."


def test_invalid_files_fail_closed(notes_dir, enabled):
    (notes_dir / "broken.md").write_text("no front matter", encoding="utf-8")
    evidence._published.cache_clear()
    assert client.get("/api/evidence-notes").json() == []
    assert client.get("/api/evidence-notes/salt").status_code == 404


def test_each_repo_note_is_served_exactly_when_it_is_published(monkeypatch, enabled):
    from app.evidence_notes.schema import load_dir

    repo = load_dir()
    monkeypatch.setattr(evidence, "NOTES_PATH", Path(evidence.NOTES_DIR))
    evidence._published.cache_clear()
    try:
        listed = {n["slug"] for n in client.get("/api/evidence-notes").json()}
        assert listed == {n.slug for n in repo.published()}
        for note in repo.notes.values():
            status = client.get(f"/api/evidence-notes/{note.slug}").status_code
            assert status == (200 if note.status == "published" else 404), note.slug
    finally:
        evidence._published.cache_clear()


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
    (tmp_path / "oils-draft.md").write_text(_note("oils-draft", status="draft", reviewer="PENDING", review_date="",
                                                  related=oils), encoding="utf-8")
    (tmp_path / "salt.md").write_text(_note("salt", related={"nutrients": ["sodium"], "canonical_foods": []}),
                                      encoding="utf-8")
    monkeypatch.setattr(evidence, "NOTES_PATH", tmp_path)
    evidence._published.cache_clear()
    yield
    evidence._published.cache_clear()


def _for_food(food_id):
    return client.get(f"/api/evidence-notes/for-food/{food_id}")


@pytest.mark.parametrize("which", ["sunflower", "rapeseed"])
def test_a_food_gets_published_notes_for_its_canonical_food(catalogue, linked_notes, enabled, which):
    # sunflower is the canonical's default food, rapeseed a reviewed member
    res = _for_food(catalogue[which])
    assert res.status_code == 200
    # established first; the speculative note comes last; the draft never
    assert [n["slug"] for n in res.json()] == ["oils", "oils-future"]
    assert [n["tier"] for n in res.json()] == ["established", "speculative"]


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
