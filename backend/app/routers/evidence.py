"""Read-only evidence notes (docs/plans/evidence-tiers-plan.md, PR 2).

Serves published notes in full, and for a withdrawn note only its title,
date and reason, so old links say why it went (plan 4.3). Never drafts.
Public and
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

Staleness (plan 4.3, PR 5). Files load with the date rules relaxed, so a
note falling due on a live server can't make the others fail closed;
each request then judges every note against today's date:

- review due: served, with `review_overdue` for the page's notice;
- under review: served, with `under_review` for the page's notice;
- either of those: dropped from food-page links;
- more than OVERDUE_FAIL_DAYS overdue: not served at all (CI would have
  failed the build long before; this covers a server that outlives it).

Corrections (plan 4.3, 10 Q6). A published note carries the address that
receives "Report a problem with this note" emails, and the reply time the
owner commits to, from EVIDENCE_CORRECTIONS_EMAIL and
EVIDENCE_CORRECTIONS_RESPONSE_DAYS. Both are optional: without a valid
address the page shows no link. The page opens the reader's own email
app (a mailto: link), so nothing is collected or tracked here.
"""

from __future__ import annotations

import logging
import os
import re
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..evidence_notes.schema import NOTES_DIR, EvidenceNote, EvidenceNoteError, load_dir
from ..evidence_notes.version import EVIDENCE_NOTES_VERSION
from ..models import CanonicalFood, CanonicalMember

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/evidence-notes", tags=["evidence-notes"])

ENABLED_ENV_VAR = "EVIDENCE_NOTES_ENABLED"
NOTES_PATH: Path = NOTES_DIR
NOT_AVAILABLE = "Evidence notes are not available."
CORRECTIONS_EMAIL_ENV_VAR = "EVIDENCE_CORRECTIONS_EMAIL"
CORRECTIONS_DAYS_ENV_VAR = "EVIDENCE_CORRECTIONS_RESPONSE_DAYS"
# One address, nothing that could smuggle extra mailto: headers (?, &, ,)
# or be decoded into a different mailbox by an email app (%).
_EMAIL = re.compile(r"[A-Za-z0-9._+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+")


def _today() -> date:
    """The date review staleness is judged against (patched in tests)."""
    return date.today()


def notes_enabled() -> bool:
    return os.environ.get(ENABLED_ENV_VAR, "").strip().lower() in ("1", "true")


def corrections_contact() -> tuple[str | None, int | None]:
    """(address, reply time in working days) for "Report a problem", or
    None for either when unset or invalid. An invalid value is logged and
    ignored rather than shown, so a typo hides the link instead of
    sending reports nowhere."""
    email = os.environ.get(CORRECTIONS_EMAIL_ENV_VAR, "").strip() or None
    if email is not None and not _EMAIL.fullmatch(email):
        logger.warning("%s is not a single email address; the report link is hidden", CORRECTIONS_EMAIL_ENV_VAR)
        email = None
    raw_days = os.environ.get(CORRECTIONS_DAYS_ENV_VAR, "").strip()
    days = int(raw_days) if raw_days.isdigit() and 0 < int(raw_days) <= 60 else None
    if raw_days and days is None:
        logger.warning("%s must be a whole number of working days from 1 to 60; ignored", CORRECTIONS_DAYS_ENV_VAR)
    return email, (days if email else None)


@lru_cache(maxsize=1)
def _loaded() -> tuple[dict[str, EvidenceNote], dict[str, EvidenceNote]]:
    """(published, withdrawn) notes, loaded once per process. Invalid files
    fail closed: nothing is served and the problem is logged (CI should have
    caught it). Review dates are judged per request in `_published`."""
    try:
        result = load_dir(NOTES_PATH, strict_review_dates=False)
    except EvidenceNoteError as e:
        logger.error("evidence_notes_invalid: %s", e)
        return {}, {}
    return {n.slug: n for n in result.published()}, {n.slug: n for n in result.withdrawn()}


def _published() -> dict[str, EvidenceNote]:
    """The notes servable today: published, and not so long overdue for
    review that they must not be shown (plan 4.3)."""
    today = _today()
    servable = {}
    for slug, note in _loaded()[0].items():
        if note.review_expired(today):
            logger.warning("evidence_note_review_expired: %s due %s", slug, note.next_review_date)
        else:
            servable[slug] = note
    return servable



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
    substantive: bool


class UnderReviewOut(BaseModel):
    since: date
    reason: str


class EvidenceNoteSummaryOut(BaseModel):
    slug: str
    title: str
    claim_statement: str
    tier: str
    specialist_reviewed: bool
    review_overdue: bool
    under_review: bool


class EvidenceNoteOut(EvidenceNoteSummaryOut):
    status: Literal["published"] = "published"
    # bumps whenever a tier, verdict or status readers see changes
    # (evidence_notes/version.py), like methodology_version elsewhere
    evidence_notes_version: str = EVIDENCE_NOTES_VERSION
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
    under_review_since: date | None
    under_review_reason: str | None
    updated_on: date | None
    specialist_reviewer_name: str | None
    specialist_reviewer_credential: str | None
    changelog: list[ChangelogOut]
    # "Report a problem with this note" (plan 4.3); null hides the link
    corrections_email: str | None
    corrections_response_days: int | None


class EvidencePolicyOut(BaseModel):
    """What the public corrections policy page (/evidence/policy) needs from
    the deployment: the same corrections address and reply time every note
    carries, from the same settings, so the page never states its own."""

    evidence_notes_version: str = EVIDENCE_NOTES_VERSION
    corrections_email: str | None
    corrections_response_days: int | None


class WithdrawnEvidenceNoteOut(BaseModel):
    """What a withdrawn note's URL serves (plan 4.3): enough to say what it
    was and why it went, and nothing of the withdrawn content itself (no
    verdict, tier or sources), so none of it can still be relied on."""

    status: Literal["withdrawn"] = "withdrawn"
    evidence_notes_version: str = EVIDENCE_NOTES_VERSION
    slug: str
    title: str
    withdrawn_on: date
    withdrawn_reason: str


def _summary(note: EvidenceNote) -> EvidenceNoteSummaryOut:
    return EvidenceNoteSummaryOut(
        slug=note.slug, title=note.title, claim_statement=note.claim_statement, tier=note.tier,
        specialist_reviewed=note.specialist_reviewer is not None,
        review_overdue=note.days_overdue(_today()) > 0, under_review=note.under_review is not None,
    )


def _stale(note: EvidenceNote) -> bool:
    """Overdue or under review: still readable on its own page, but not
    put in front of people from a food page (plan 4.3)."""
    return note.under_review is not None or note.days_overdue(_today()) > 0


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
    the same notes on every page. An unknown food simply has none. Notes
    that are overdue for review or under review are left out."""
    notes = _require_enabled()
    if not notes:
        return []
    keys = _canonical_keys_for_food(db, food_id)
    related = [n for n in notes.values() if keys & set(n.related_canonical_foods) and not _stale(n)]
    return [_summary(n) for n in sorted(related, key=lambda n: (_TIER_ORDER[n.tier], n.title.lower()))]


@router.get("/policy", response_model=EvidencePolicyOut)
def get_evidence_policy():
    """The corrections details for the policy page. 404 while notes are
    off, like every other route here, so the page shows nothing until the
    feature is on. Declared before /{slug}; the schema reserves "policy"
    as a slug."""
    _require_enabled()
    corrections_email, corrections_days = corrections_contact()
    return EvidencePolicyOut(corrections_email=corrections_email, corrections_response_days=corrections_days)


@router.get("/{slug}", response_model=EvidenceNoteOut | WithdrawnEvidenceNoteOut)
def get_evidence_note(slug: str):
    """A published note in full (`status: "published"`), or a withdrawn
    note's title, date and reason (`status: "withdrawn"`)."""
    note = _require_enabled().get(slug)
    if note is None:
        withdrawn = _loaded()[1].get(slug)
        if withdrawn is not None and withdrawn.withdrawn_on is not None:
            return WithdrawnEvidenceNoteOut(slug=withdrawn.slug, title=withdrawn.title,
                                            withdrawn_on=withdrawn.withdrawn_on,
                                            withdrawn_reason=withdrawn.withdrawn_reason)
        raise HTTPException(status_code=404, detail="No published evidence note with that name.")
    specialist = note.specialist_reviewer
    under_review = note.under_review
    corrections_email, corrections_days = corrections_contact()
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
        next_review_date=note.next_review_date,
        under_review_since=under_review.since if under_review else None,
        under_review_reason=under_review.reason if under_review else None,
        updated_on=note.updated_on,
        specialist_reviewer_name=specialist.name if specialist else None,
        specialist_reviewer_credential=specialist.credential if specialist else None,
        changelog=[ChangelogOut(date=c.date, change=c.change, substantive=c.substantive) for c in note.changelog],
        corrections_email=corrections_email, corrections_response_days=corrections_days,
    )
