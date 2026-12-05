"""python -m app.evidence_notes validate

Checks every note in app/evidence_notes/notes/ (no database, no network):
the schema and the plan's rules, that related nutrient and canonical
keys exist, and that EVIDENCE_NOTES_VERSION was bumped for any change
readers would see (version.py). Prints warnings; exits 1 on any problem."""

import argparse
import sys

from .schema import NOTES_DIR, EvidenceNoteError, load_dir, reference_problems
from .version import EVIDENCE_NOTES_VERSION, version_problem


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.evidence_notes", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("validate", help="Check the note files only")
    parser.parse_args(argv)

    try:
        result = load_dir()
    except EvidenceNoteError as e:
        print(e, file=sys.stderr)
        return 1

    from ..canonical_foods.csv_schema import load_file
    from ..nutrients import NUTRIENTS

    problems = reference_problems(result.notes, set(NUTRIENTS), set(load_file()))
    if stale_version := version_problem(result.notes.values()):
        problems.append(stale_version)
    for warning in result.warnings:
        print(f"warning: {warning}")
    if problems:
        print(EvidenceNoteError(problems), file=sys.stderr)
        return 1
    by_status = {s: sum(1 for n in result.notes.values() if n.status == s) for s in ("draft", "published", "withdrawn")}
    print(f"{NOTES_DIR.name}/ (version {EVIDENCE_NOTES_VERSION}): {len(result.notes)} notes "
          f"({by_status['published']} published, {by_status['draft']} draft, {by_status['withdrawn']} withdrawn)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
