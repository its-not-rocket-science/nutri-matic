"""Evidence notes: reviewed "what the evidence says" content about common
nutrition claims (docs/plans/evidence-tiers-plan.md).

One Markdown file per claim in `notes/`, with YAML front-matter for the
structured fields. `schema.py` parses and validates them; nothing here
touches the database. PR 1 of the plan ships only the format, the
validator and its tests: no page or API serves a note yet.

SEPARATION RULE (plan 2.1). Evidence notes are information for reading,
never an input to any calculation:

- A note has no numeric field. It may name a nutrient key or a canonical
  food key as a plain string, for linking only.
- Nothing that computes nutrient gaps, targets, scores or recommendations
  may import this package. tests/test_evidence_notes.py enforces that
  with an AST check over those modules.
- Notes are never stored in the database, so no query can join to them.
"""
