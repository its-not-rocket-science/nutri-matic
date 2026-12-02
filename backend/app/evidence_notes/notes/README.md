# Evidence notes

One file per claim: `<slug>.md`, with YAML front-matter and a Markdown
body. The field list and every rule are in `../schema.py`; the reasons
are in `docs/plans/evidence-tiers-plan.md`.

Check your work before opening a PR:

    cd backend
    python -m app.evidence_notes validate

CI runs the same checks (`tests/test_evidence_notes.py`).

Before publishing a note (`status: published`):

- Write the verdict only after reading the sources. Use your own words,
  and never copy text from videos or articles (plan 5.4).
- Sources must be primary: guidelines, systematic reviews, trials, cohort
  studies. Creators and media can only be `further_viewing`, at most one
  link, after the vetting checklist in plan 5.5.
- `not_known` is never empty.
- Supplements, pregnancy, children, medical conditions, eating disorders,
  or a "higher" cost of being wrong all need `specialist_reviewer`
  (plan 4.2).
- Set `next_review_date`: at most 24 months for established notes, and
  12 for emerging or speculative ones.
- Record corrections in `changelog`, with the date and the reason.

Nothing reads these files to compute anything. Gap analysis, scores and
recommendations must never import `app.evidence_notes` (plan 2.1), and a
test enforces it.
