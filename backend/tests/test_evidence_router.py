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
