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
- The body is plain paragraphs, separated by blank lines, plus "- " bullets. No HTML and no links: links belong in `sources` or `further_viewing`.
- Supplements, pregnancy, children, medical conditions, eating disorders,
  or a "higher" cost of being wrong all need `specialist_reviewer`
  (plan 4.2).
- Set `next_review_date`: at most 24 months for established notes, and
  12 for emerging or speculative ones.
- Record corrections in `changelog`, with the date and the reason. Mark
  a correction, or a change of verdict or tier, `substantive: true`: the
  latest one shows on the page as "Updated on".

When a published note's review falls due, or new evidence comes out
(plan 4.3):

- Re-review it and move `review_date` and `next_review_date` on, or
- while the re-review is under way, add
  `under_review: {since: YYYY-MM-DD, reason: "..."}`. The page then says
  "Under review", and the note drops out of food-page links. Remove it
  once re-reviewed.
- CI fails on a published note past its `next_review_date` without
  `under_review`, and on any published note more than 6 months overdue:
  re-review it or set `status: withdrawn`. The running app stops serving
  a note more than 6 months overdue.

Publishing a note, withdrawing one, changing a tier or rewording a
verdict changes what readers see, so it needs a new
`EVIDENCE_NOTES_VERSION` in `../version.py` (MAJOR for a tier change or
withdrawal, MINOR otherwise). `validate` fails until you bump it, and its
message gives the new `EVIDENCE_NOTES_FINGERPRINT` to record with it.

When someone reports a problem (the "Report a problem with this note"
link emails `EVIDENCE_CORRECTIONS_EMAIL`, see DEPLOYMENT.md):

- Reply within the committed time (`EVIDENCE_CORRECTIONS_RESPONSE_DAYS`),
  even if only to say it's being looked at. The subject names the note
  and the `EVIDENCE_NOTES_VERSION` the reader saw.
- Check the report against the note's sources, or the new source the
  reader gives, as for any review. Reports are not evidence in
  themselves.
- If the note needs to change, fix it by pull request with a dated
  changelog entry, never silently; mark a correction
  `substantive: true`. If checking will take a while, add
  `under_review` first.
- Keep reporters' names and addresses out of the repo, changelog and
  PRs. Describe the problem, not who found it.

To withdraw a note, keep the file and set `status: withdrawn`,
`withdrawn_on` (the date) and `withdrawn_reason` (one or two plain
sentences: why it went, and where to look instead if anywhere). Add a
changelog entry too. The note's URL then shows only its title, that date
and that reason, so old links explain themselves instead of breaking.
Never delete a published note's file.

Published notes are served read-only by `app/routers/evidence.py` at
`/api/evidence-notes`, and shown at `/evidence`. The API returns 404
unless `EVIDENCE_NOTES_ENABLED` is set (see DEPLOYMENT.md). Drafts are
never served.

Nothing reads these files to compute anything. Gap analysis, scores and
recommendations must never import `app.evidence_notes` (plan 2.1), and a
test enforces it.
