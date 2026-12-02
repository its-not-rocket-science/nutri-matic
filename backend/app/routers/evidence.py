"""Read-only evidence notes (docs/plans/evidence-tiers-plan.md, PR 2).

Serves published notes only, never drafts or withdrawn notes. Public and
unauthenticated: a note reads the same for everyone and nothing about the
reader is used or recorded (plan 6.5, 8).

Off unless EVIDENCE_NOTES_ENABLED is "1" or "true": the owner switches it
on after legal advice on the GB claims rules (plan 6). While off, every
route answers 404, so a page can't show notes by accident.

This is the only module outside app/evidence_notes allowed to import it
(tests/test_evidence_notes.py's ALLOWED_IMPORTERS). Nothing here feeds
gap analysis, scores or recommendations. It reads the canonical-food
tables only to find which notes relate to a food (`/for-food/{id}`);
food responses themselves never carry notes.
"""

from __future__ import annotations

import logging
import os
from datetime import date
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..evidence_notes.schema import NOTES_DIR, EvidenceNote, EvidenceNoteError, load_dir
from ..models import CanonicalFood, CanonicalMember

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/evidence-notes", tags=["evidence-notes"])

ENABLED_ENV_VAR = "EVIDENCE_NOTES_ENABLED"
NOTES_PATH: Path = NOTES_DIR
NOT_AVAILABLE = "Evidence notes are not available."


def notes_enabled() -> bool:
    return os.environ.get(ENABLED_ENV_VAR, "").strip().lower() in ("1", "true")


@lru_cache(maxsize=1)
def _published() -> dict[str, EvidenceNote]:
    """Published notes, loaded once per process. Invalid files fail closed:
    nothing is served and the problem is logged (CI should have caught it)."""
    try:
        result = load_dir(NOTES_PATH)
    except EvidenceNoteError as e:
        logger.error("evidence_notes_invalid: %s", e)
        return {}
    return {n.slug: n for n in result.published()}


class EvidenceItemOut(BaseModel):
    design: str
    certainty: str
    finding: str


class SourceOut(BaseModel):
    type: str
    citation: str
    url: str
    accessed: date
    used_for: str


class FurtherViewingOut(BaseModel):
    title: str
    url: str
    creator: str


class ChangelogOut(BaseModel):
    date: date
    change: str


class EvidenceNoteSummaryOut(BaseModel):
    slug: str
    title: str
    claim_statement: str
    tier: str
    specialist_reviewed: bool


class EvidenceNoteOut(EvidenceNoteSummaryOut):
    verdict_plain: str
    evidence_breakdown: list[EvidenceItemOut]
    agreement: str
    known: list[str]
    not_known: list[str]
    populations: list[str]
    cost_level: str
    cost_reason: str
    sources: list[SourceOut]
    further_viewing: list[FurtherViewingOut]
    body: str
    reviewer: str
    review_date: date | None
    next_review_date: date
    review_overdue: bool
    specialist_reviewer_name: str | None
    specialist_reviewer_credential: str | None
    changelog: list[ChangelogOut]


def _summary(note: EvidenceNote) -> EvidenceNoteSummaryOut:
    return EvidenceNoteSummaryOut(
        slug=note.slug, title=note.title, claim_statement=note.claim_statement, tier=note.tier,
        specialist_reviewed=note.specialist_reviewer is not None,
    )


def _require_enabled() -> dict[str, EvidenceNote]:
    if not notes_enabled():
        raise HTTPException(status_code=404, detail=NOT_AVAILABLE)
    return _published()


@router.get("", response_model=list[EvidenceNoteSummaryOut])
def list_evidence_notes():
    notes = _require_enabled()
    return [_summary(n) for n in sorted(notes.values(), key=lambda n: n.title.lower())]


# Established and emerging notes first; a page shows speculative ones only
# as a collapsed link (plan 2, PR 4).
_TIER_ORDER = {"established": 0, "emerging": 1, "speculative": 2}


def _canonical_keys_for_food(db: Session, food_id: int) -> set[str]:
    """The reviewed canonical foods a food belongs to: as an anchor or
    member (never an excluded row), or as a canonical's default food."""
    member_of = select(CanonicalMember.canonical_food_id).where(
        CanonicalMember.food_id == food_id, CanonicalMember.role.in_(("anchor", "member"))
    )
    rows = db.execute(
        select(CanonicalFood.key).where(or_(CanonicalFood.id.in_(member_of), CanonicalFood.default_food_id == food_id))
    )
    return {key for (key,) in rows}


@router.get("/for-food/{food_id}", response_model=list[EvidenceNoteSummaryOut])
def evidence_notes_for_food(food_id: int, db: Session = Depends(get_db)):
    """Published notes whose `related.canonical_foods` include one of this
    food's canonical foods. Linked by curated canonical food only, never by
    nutrient: every food has sodium and fat, so a nutrient link would put
    the same notes on every page. An unknown food simply has none."""
    notes = _require_enabled()
    if not notes:
        return []
    keys = _canonical_keys_for_food(db, food_id)
    related = [n for n in notes.values() if keys & set(n.related_canonical_foods)]
    return [_summary(n) for n in sorted(related, key=lambda n: (_TIER_ORDER[n.tier], n.title.lower()))]


@router.get("/{slug}", response_model=EvidenceNoteOut)
def get_evidence_note(slug: str):
    note = _require_enabled().get(slug)
    if note is None:
        raise HTTPException(status_code=404, detail="No published evidence note with that name.")
    specialist = note.specialist_reviewer
    return EvidenceNoteOut(
        **_summary(note).model_dump(),
        verdict_plain=note.verdict_plain,
        evidence_breakdown=[EvidenceItemOut(design=e.design, certainty=e.certainty, finding=e.finding)
                            for e in note.evidence_breakdown],
        agreement=note.agreement, known=list(note.known), not_known=list(note.not_known),
        populations=list(note.populations), cost_level=note.cost_level, cost_reason=note.cost_reason,
        sources=[SourceOut(type=s.type, citation=s.citation, url=s.url, accessed=s.accessed, used_for=s.used_for)
                 for s in note.sources],
        further_viewing=[FurtherViewingOut(title=f.title, url=f.url, creator=f.creator) for f in note.further_viewing],
        body=note.body, reviewer=note.reviewer, review_date=note.review_date,
        next_review_date=note.next_review_date, review_overdue=note.next_review_date < date.today(),
        specialist_reviewer_name=specialist.name if specialist else None,
        specialist_reviewer_credential=specialist.credential if specialist else None,
        changelog=[ChangelogOut(date=c.date, change=c.change) for c in note.changelog],
    )
