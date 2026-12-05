"""EVIDENCE_NOTES_VERSION: when what evidence notes tell people changed
(evidence-tiers plan 4.3), in the style of methodology.py.

Anyone who quotes or saves a note can record this version with it, and an
API response carries it, so a later reader can tell the content has moved
on since. Like the methodology versions, nothing here is replayed: the app
always serves the current notes.

What counts as a change is what a reader sees of a published or withdrawn
note: its slug, status, tier and plain-language verdict. Drafts never
count; nobody sees them. Bump policy, semver-ish as in methodology.py:

  - MAJOR: a tier changes, or a note is withdrawn.
  - MINOR: a note is published, or a verdict is reworded.

So the bump can't be forgotten, EVIDENCE_NOTES_FINGERPRINT records those
fields as they were at the current version. `python -m app.evidence_notes
validate` (and CI, through the tests) fails when they no longer match, and
the error gives the new fingerprint to paste in next to the new version.
Never update the fingerprint without bumping the version.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable

from .schema import EvidenceNote

EVIDENCE_NOTES_VERSION = "1.2.0"
EVIDENCE_NOTES_FINGERPRINT = "292f01ec894e8f76"


def fingerprint(notes: Iterable[EvidenceNote]) -> str:
    """A short hash of what readers see: slug, status, tier and verdict of
    every published or withdrawn note. Independent of file order and of
    every other field (wording elsewhere, sources, review dates)."""
    rows = sorted([n.slug, n.status, n.tier, n.verdict_plain] for n in notes if n.status != "draft")
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def version_problem(notes: Iterable[EvidenceNote]) -> str | None:
    """None when the recorded fingerprint matches, else what to do."""
    current = fingerprint(notes)
    if current == EVIDENCE_NOTES_FINGERPRINT:
        return None
    return (f"a published or withdrawn note's tier, verdict or status changed since evidence notes version "
            f"{EVIDENCE_NOTES_VERSION}: bump EVIDENCE_NOTES_VERSION in app/evidence_notes/version.py (MAJOR for "
            f"a tier change or withdrawal, MINOR for a new note or reworded verdict) and set "
            f"EVIDENCE_NOTES_FINGERPRINT = \"{current}\"")
