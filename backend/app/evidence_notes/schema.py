"""Parsing and validation of evidence-note files (evidence-tiers plan 3.1,
4 and 5). Pure: no database, no network.

File format: `notes/<slug>.md`, UTF-8 without a byte-order mark. The file
starts with YAML front-matter between two `---` lines; the Markdown body
after it is the note's longer explanation.

Every problem in a file is collected and reported at once (as with the
canonical-foods CSV), and any problem fails validation. Warnings are
reported but don't fail: a source outside the usual domains, wording to
reconsider.

Review dates (plan 4.3). A published note whose next_review_date has
passed fails validation unless `under_review` records that a re-review
is under way; more than OVERDUE_FAIL_DAYS overdue fails regardless. These
are the only date-dependent rules, and `strict_review_dates=False` turns
them into warnings: the running app uses that, so a note falling due on
a live server never takes the other notes down with it (the router
decides per note what to show instead).

Front-matter fields (unknown keys are rejected, to catch typos):

    slug                  must equal the file name without ".md"
    title                 the claim as people say it, e.g. '"Seed oils are toxic"'
    claim_statement       one neutral sentence describing the claim
    verdict_plain         2-4 plain-language sentences (required once published)
    tier                  established | emerging | speculative
    evidence_breakdown    list of {design, certainty, finding}; required once
                          published. design: DESIGNS (a narrative_review
                          counts as neither human evidence nor a
                          synthesis for the tier check). certainty: GRADE's
                          high | moderate | low | very_low, or not_graded
    agreement             where expert bodies agree and disagree (required
                          once published)
    known                 list of short statements
    not_known             list of short statements; never empty (plan 7)
    populations           optional list of "take extra care" caveats
    sensitive_topics      optional list of SENSITIVE_TOPICS; any of them, or
                          cost_of_being_wrong.level "higher", means a
                          published note needs specialist_reviewer (plan 4.2)
    cost_of_being_wrong   {level: low | moderate | higher, reason}
    sources               at least one {type, citation, url, accessed,
                          used_for}. Primary sources only (plan 5.1): a
                          video, social, podcast or popular-science URL is
                          rejected here; it can only be further viewing
    further_viewing       optional, at most one {title, url, creator,
                          vetted_on, vetted_by, vetting_notes}; never on a
                          speculative note; never the same URL as a source
    related               optional {nutrients: [...], canonical_foods: [...]}
                          (strings, for linking only)
    reviewer              who signed it off editorially; "PENDING" only
                          while status is draft
    review_date           ISO date of that sign-off (blank while PENDING)
    next_review_date      ISO date, always required, after review_date, and
                          at most MAX_REVIEW_MONTHS for the tier after it
    specialist_reviewer   null, or {name, credential, date}: a registered
                          dietitian or nutritionist (plan 4.1)
    status                draft | published | withdrawn
    withdrawn_reason      required when status is withdrawn, and only then:
                          one or two plain sentences, shown on the note's
                          URL in place of the note (plan 4.3)
    withdrawn_on          ISO date of the withdrawal; required when status
                          is withdrawn, and only then
    under_review          optional {since, reason}, published notes only:
                          a re-review is under way (the review fell due, or
                          new evidence came out). The note stays served,
                          with an "Under review" notice
    changelog             optional list of {date, change, substantive}.
                          substantive (default false) marks a correction or
                          change of verdict or tier; the latest one shows
                          as "Updated on" (plan 4.3)

Dates may be written unquoted (YAML reads them as dates) or as
"YYYY-MM-DD" strings; any other form is rejected, not guessed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlparse

import yaml

NOTES_DIR = Path(__file__).resolve().parent / "notes"

TIERS = ("established", "emerging", "speculative")
STATUSES = ("draft", "published", "withdrawn")
DESIGNS = (
    "guideline", "systematic_review", "meta_analysis", "narrative_review", "rct", "cohort", "case_control",
    "mechanistic", "animal", "in_vitro",
)
HUMAN_DESIGNS = frozenset({"guideline", "systematic_review", "meta_analysis", "rct", "cohort", "case_control"})
SYNTHESIS_DESIGNS = frozenset({"guideline", "systematic_review", "meta_analysis"})
CERTAINTIES = ("high", "moderate", "low", "very_low", "not_graded")
COST_LEVELS = ("low", "moderate", "higher")
SENSITIVE_TOPICS = ("supplements", "pregnancy", "children", "medical_condition", "eating_disorders")
PENDING_REVIEWER = "PENDING"

# Longest gap between review_date and next_review_date, by tier (plan 4.3).
MAX_REVIEW_MONTHS = {"established": 24, "emerging": 12, "speculative": 12}
# A published note this many days past next_review_date fails validation
# even while under review, and the running app stops serving it (plan 4.3).
OVERDUE_FAIL_DAYS = 183

# Creators and media are pointers, not evidence (plan 5.1, 5.3): these
# hosts can never be a source.
MEDIA_HOSTS = frozenset({
    "youtube.com", "youtu.be", "tiktok.com", "instagram.com", "facebook.com", "x.com", "twitter.com",
    "threads.net", "podcasts.apple.com", "open.spotify.com", "substack.com", "medium.com",
    "newscientist.com", "patreon.com",
})
# Usual homes of primary sources (plan 5.1). Anything else only warns, so
# a journal's own site is fine but gets a second look.
SOURCE_HOSTS = frozenset({
    "gov.uk", "nhs.uk", "nice.org.uk", "efsa.europa.eu", "europa.eu", "who.int", "cochranelibrary.com",
    "doi.org", "nih.gov", "ncbi.nlm.nih.gov", "pubmed.ncbi.nlm.nih.gov", "ods.od.nih.gov",
    "dietaryguidelines.gov", "nap.edu", "nationalacademies.org", "izincg.org", "fao.org",
    "gradeworkinggroup.org", "academic.oup.com", "assets.publishing.service.gov.uk",
})
# Words the plan's UX rules keep out of titles (plan 7).
TITLE_BANNED = ("myth", "debunked", "busted")
# Words that read as medical claims or overclaiming (plan 6.5, 7;
# recommendation_safety.py's wording rules). Warnings, not errors: some
# have innocent uses ("sweet treats").
WORDING_TO_RECONSIDER = ("proven", "proves", "cures", "cure ", "treats", "deficient", "debunked", "detox", "miracle")

FIELDS = frozenset({
    "slug", "title", "claim_statement", "verdict_plain", "tier", "evidence_breakdown", "agreement", "known",
    "not_known", "populations", "sensitive_topics", "cost_of_being_wrong", "sources", "further_viewing",
    "related", "reviewer", "review_date", "next_review_date", "specialist_reviewer", "status",
    "withdrawn_reason", "withdrawn_on", "under_review", "changelog",
})
_SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
# Fixed pages under /evidence/ in the frontend: a note with one of these
# slugs would be hidden behind the page (frontend/src/routes/evidence/).
RESERVED_SLUGS = frozenset({"policy"})
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_FRONT_MATTER = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n?(.*)\Z", re.DOTALL)


class EvidenceNoteError(ValueError):
    """One or more notes are invalid. `problems` lists every problem found."""

    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("evidence notes are invalid:\n" + "\n".join(f"  - {p}" for p in problems))


@dataclass(frozen=True)
class Source:
    type: str
    citation: str
    url: str
    accessed: date
    used_for: str


@dataclass(frozen=True)
class FurtherViewing:
    title: str
    url: str
    creator: str
    vetted_on: date
    vetted_by: str
    vetting_notes: str


@dataclass(frozen=True)
class EvidenceItem:
    design: str
    certainty: str
    finding: str


@dataclass(frozen=True)
class SpecialistReview:
    name: str
    credential: str
    date: date


@dataclass(frozen=True)
class ChangelogEntry:
    date: date
    change: str
    substantive: bool = False


@dataclass(frozen=True)
class UnderReview:
    since: date
    reason: str


@dataclass(frozen=True)
class EvidenceNote:
    """A parsed note. Deliberately has no numeric field (plan 2.1)."""

    slug: str
    title: str
    claim_statement: str
    verdict_plain: str
    tier: str
    evidence_breakdown: tuple[EvidenceItem, ...]
    agreement: str
    known: tuple[str, ...]
    not_known: tuple[str, ...]
    populations: tuple[str, ...]
    sensitive_topics: tuple[str, ...]
    cost_level: str
    cost_reason: str
    sources: tuple[Source, ...]
    further_viewing: tuple[FurtherViewing, ...]
    related_nutrients: tuple[str, ...]
    related_canonical_foods: tuple[str, ...]
    reviewer: str
    review_date: date | None
    next_review_date: date
    specialist_reviewer: SpecialistReview | None
    status: str
    withdrawn_reason: str
    withdrawn_on: date | None
    under_review: UnderReview | None
    changelog: tuple[ChangelogEntry, ...]
    body: str

    @property
    def needs_specialist(self) -> bool:
        """Plan 4.2: supplements, pregnancy, children, medical conditions,
        eating disorders, or a higher cost of being wrong."""
        return bool(self.sensitive_topics) or self.cost_level == "higher"

    @property
    def updated_on(self) -> date | None:
        """Date of the latest substantive change, if any (plan 4.3)."""
        return max((c.date for c in self.changelog if c.substantive), default=None)

    def days_overdue(self, today: date) -> int:
        """Days since next_review_date; 0 when not yet due."""
        return max((today - self.next_review_date).days, 0)

    def review_expired(self, today: date) -> bool:
        """Too long overdue to serve at all (plan 4.3)."""
        return self.days_overdue(today) > OVERDUE_FAIL_DAYS


@dataclass
class LoadResult:
    notes: dict[str, EvidenceNote] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def published(self) -> list[EvidenceNote]:
        """The only notes any page or API may ever serve in full."""
        return [n for n in self.notes.values() if n.status == "published"]

    def withdrawn(self) -> list[EvidenceNote]:
        """Withdrawn notes. Only their title, date and reason may be served,
        so a link to one says why it went rather than breaking (plan 4.3)."""
        return [n for n in self.notes.values() if n.status == "withdrawn"]


def _host(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _host_in(host: str, hosts: frozenset[str]) -> bool:
    return any(host == h or host.endswith("." + h) for h in hosts)


def _add_months(d: date, months: int) -> date:
    month = d.month - 1 + months
    year = d.year + month // 12
    month = month % 12 + 1
    for day in (d.day, 30, 29, 28):
        try:
            return date(year, month, day)
        except ValueError:
            continue
    raise AssertionError("unreachable")


class _Checker:
    """Reads one note's front-matter, recording problems as it goes."""

    def __init__(self, label: str, data: dict, today: date):
        self.label = label
        self.data = data
        self.today = today
        self.problems: list[str] = []
        self.warnings: list[str] = []

    def problem(self, message: str) -> None:
        self.problems.append(f"{self.label}: {message}")

    def warn(self, message: str) -> None:
        self.warnings.append(f"{self.label}: {message}")

    def text(self, value, where: str, *, required: bool = True) -> str:
        if value is None or (isinstance(value, str) and not value.strip()):
            if required:
                self.problem(f"{where} is required")
            return ""
        if not isinstance(value, str):
            self.problem(f"{where} must be text, not {type(value).__name__} (quote it)")
            return ""
        return value.strip()

    def choice(self, value, where: str, options: tuple[str, ...]) -> str:
        text = self.text(value, where)
        if text and text not in options:
            self.problem(f"{where} {text!r} is not one of {', '.join(options)}")
            return ""
        return text

    def day(self, value, where: str, *, required: bool = True, past: bool = False) -> date | None:
        """`past=True` for a date recording something already done (a
        sign-off, a vetting, an access): a future date there would let a
        scheduled step count as a completed one."""
        if value is None or value == "":
            if required:
                self.problem(f"{where} is required (YYYY-MM-DD)")
            return None
        parsed = None
        # datetime subclasses date: an unquoted timestamp (2026-11-30T00:00:00Z)
        # reads as a datetime, which isn't the YYYY-MM-DD form and can't be
        # compared with a date
        if isinstance(value, date) and not isinstance(value, datetime):
            parsed = value
        elif isinstance(value, str) and _ISO_DATE.match(value.strip()):
            try:
                parsed = date.fromisoformat(value.strip())
            except ValueError:
                pass
        if parsed is None:
            self.problem(f"{where} {value!r} is not a YYYY-MM-DD date")
            return None
        if past and parsed > self.today:
            self.problem(f"{where} {parsed} is in the future; record it once it has happened")
            return None
        return parsed

    def text_list(self, value, where: str) -> tuple[str, ...]:
        if value is None:
            return ()
        if not isinstance(value, list):
            self.problem(f"{where} must be a list")
            return ()
        return tuple(t for i, v in enumerate(value) if (t := self.text(v, f"{where}[{i}]")))

    def records(self, value, where: str, keys: tuple[str, ...]) -> list[dict]:
        if value is None:
            return []
        if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
            self.problem(f"{where} must be a list of mappings")
            return []
        for i, item in enumerate(value):
            unknown = sorted(set(item) - set(keys))
            if unknown:
                self.problem(f"{where}[{i}] has unknown keys: {', '.join(unknown)}")
        return value

    def url(self, value, where: str) -> str:
        text = self.text(value, where)
        if text and (urlparse(text).scheme not in ("http", "https") or not urlparse(text).hostname):
            self.problem(f"{where} {text!r} is not an http(s) URL")
            return ""
        return text


def parse_note(
    text: str, *, filename: str, today: date | None = None, strict_review_dates: bool = True
) -> tuple[EvidenceNote | None, list[str], list[str]]:
    """(note or None, problems, warnings) for one file's text.
    `strict_review_dates=False` reports overdue reviews as warnings only
    (for the running app; see the module docstring)."""
    today = today or date.today()
    label = filename
    if text.startswith("﻿"):
        return None, [f"{label}: starts with a byte-order mark; save it as UTF-8 without a BOM"], []
    match = _FRONT_MATTER.match(text)
    if not match:
        return None, [f"{label}: must start with YAML front-matter between two '---' lines"], []
    try:
        data = yaml.safe_load(match.group(1))
    except yaml.YAMLError as e:
        return None, [f"{label}: front-matter is not valid YAML ({e})"], []
    if not isinstance(data, dict):
        return None, [f"{label}: front-matter must be a mapping of fields"], []
    body = match.group(2).strip()

    c = _Checker(label, data, today)
    unknown = sorted(set(data) - FIELDS)
    if unknown:
        c.problem(f"unknown fields: {', '.join(unknown)}")

    slug = c.text(data.get("slug"), "slug")
    stem = Path(filename).stem
    if slug and slug != stem:
        c.problem(f"slug {slug!r} must equal the file name {stem!r}")
    if slug and not _SLUG.match(slug):
        c.problem(f"slug {slug!r} must be lowercase words joined by hyphens")
    if slug in RESERVED_SLUGS:
        c.problem(f"slug {slug!r} is reserved for a fixed page at /evidence/{slug}")

    status = c.choice(data.get("status"), "status", STATUSES)
    published = status == "published"
    title = c.text(data.get("title"), "title")
    for word in TITLE_BANNED:
        if re.search(rf"\b{word}\b", title, re.IGNORECASE):
            c.problem(f"title uses {word!r}; titles name the claim, they don't dismiss it (plan 7)")
    claim_statement = c.text(data.get("claim_statement"), "claim_statement")
    verdict = c.text(data.get("verdict_plain"), "verdict_plain", required=published)
    tier = c.choice(data.get("tier"), "tier", TIERS)
    agreement = c.text(data.get("agreement"), "agreement", required=published)
    known = c.text_list(data.get("known"), "known")
    not_known = c.text_list(data.get("not_known"), "not_known")
    if not not_known:
        c.problem("not_known must list at least one thing we don't know (plan 7)")
    populations = c.text_list(data.get("populations"), "populations")
    sensitive = c.text_list(data.get("sensitive_topics"), "sensitive_topics")
    for topic in sensitive:
        if topic not in SENSITIVE_TOPICS:
            c.problem(f"sensitive_topics {topic!r} is not one of {', '.join(SENSITIVE_TOPICS)}")

    breakdown: list[EvidenceItem] = []
    for i, item in enumerate(c.records(data.get("evidence_breakdown"), "evidence_breakdown",
                                       ("design", "certainty", "finding"))):
        where = f"evidence_breakdown[{i}]"
        breakdown.append(EvidenceItem(
            c.choice(item.get("design"), f"{where}.design", DESIGNS),
            c.choice(item.get("certainty"), f"{where}.certainty", CERTAINTIES),
            c.text(item.get("finding"), f"{where}.finding"),
        ))
    if published and not breakdown:
        c.problem("evidence_breakdown is required once published")

    cost = data.get("cost_of_being_wrong")
    cost_level = cost_reason = ""
    if not isinstance(cost, dict):
        c.problem("cost_of_being_wrong must be a mapping {level, reason}")
    else:
        if set(cost) - {"level", "reason"}:
            c.problem(f"cost_of_being_wrong has unknown keys: {', '.join(sorted(set(cost) - {'level', 'reason'}))}")
        cost_level = c.choice(cost.get("level"), "cost_of_being_wrong.level", COST_LEVELS)
        cost_reason = c.text(cost.get("reason"), "cost_of_being_wrong.reason")

    sources: list[Source] = []
    for i, item in enumerate(c.records(data.get("sources"), "sources",
                                       ("type", "citation", "url", "accessed", "used_for"))):
        where = f"sources[{i}]"
        url = c.url(item.get("url"), f"{where}.url")
        host = _host(url)
        if url and _host_in(host, MEDIA_HOSTS):
            c.problem(f"{where}.url is on {host}: creators and media are pointers, not evidence; "
                      "cite the primary study, or move it to further_viewing (plan 5)")
        elif url and not _host_in(host, SOURCE_HOSTS):
            c.warn(f"{where}.url is on {host}, outside the usual primary-source domains; check it is primary")
        sources.append(Source(
            c.choice(item.get("type"), f"{where}.type", DESIGNS),
            c.text(item.get("citation"), f"{where}.citation"),
            url,
            c.day(item.get("accessed"), f"{where}.accessed", past=True) or today,
            c.text(item.get("used_for"), f"{where}.used_for"),
        ))
    if not sources:
        c.problem("sources must list at least one primary source (plan 5.1)")

    viewing: list[FurtherViewing] = []
    records = c.records(data.get("further_viewing"), "further_viewing",
                        ("title", "url", "creator", "vetted_on", "vetted_by", "vetting_notes"))
    if len(records) > 1:
        c.problem("further_viewing allows at most one link (plan 5.3)")
    if records and tier == "speculative":
        c.problem("further_viewing is not allowed on a speculative note (plan 5.3)")
    source_urls = {s.url for s in sources}
    for i, item in enumerate(records):
        where = f"further_viewing[{i}]"
        url = c.url(item.get("url"), f"{where}.url")
        if url and url in source_urls:
            c.problem(f"{where}.url is also a source; further viewing is never evidence (plan 5.3)")
        viewing.append(FurtherViewing(
            c.text(item.get("title"), f"{where}.title"), url, c.text(item.get("creator"), f"{where}.creator"),
            c.day(item.get("vetted_on"), f"{where}.vetted_on", past=True) or today,
            c.text(item.get("vetted_by"), f"{where}.vetted_by"),
            c.text(item.get("vetting_notes"), f"{where}.vetting_notes"),
        ))

    # The tier has to match the evidence behind it (plan 5.1).
    designs = {s.type for s in sources} | {e.design for e in breakdown}
    if tier == "established" and not designs & SYNTHESIS_DESIGNS:
        c.problem("an established note needs a guideline, systematic review or meta-analysis among its "
                  "sources or evidence_breakdown")
    if tier == "emerging" and not designs & HUMAN_DESIGNS:
        c.problem("an emerging note needs human evidence (not only mechanistic, animal or in-vitro work)")

    related = data.get("related") or {}
    related_nutrients: tuple[str, ...] = ()
    related_foods: tuple[str, ...] = ()
    if not isinstance(related, dict):
        c.problem("related must be a mapping {nutrients, canonical_foods}")
    else:
        if set(related) - {"nutrients", "canonical_foods"}:
            c.problem(f"related has unknown keys: {', '.join(sorted(set(related) - {'nutrients', 'canonical_foods'}))}")
        related_nutrients = c.text_list(related.get("nutrients"), "related.nutrients")
        related_foods = c.text_list(related.get("canonical_foods"), "related.canonical_foods")

    reviewer = c.text(data.get("reviewer"), "reviewer")
    pending = reviewer == PENDING_REVIEWER
    if pending and status != "draft":
        c.problem(f"reviewer is {PENDING_REVIEWER}; only a draft may be unsigned")
    review_date = c.day(data.get("review_date"), "review_date", required=not pending, past=True)
    next_review = c.day(data.get("next_review_date"), "next_review_date")
    if review_date and next_review and tier:
        if next_review <= review_date:
            c.problem("next_review_date must be after review_date")
        elif next_review > _add_months(review_date, MAX_REVIEW_MONTHS[tier]):
            c.problem(f"next_review_date is more than {MAX_REVIEW_MONTHS[tier]} months after review_date, "
                      f"the longest allowed for a {tier} note (plan 4.3)")
    under_review = None
    raw_under_review = data.get("under_review")
    if raw_under_review is not None:
        if not isinstance(raw_under_review, dict):
            c.problem("under_review must be null or a mapping {since, reason}")
        else:
            if set(raw_under_review) - {"since", "reason"}:
                c.problem(f"under_review has unknown keys: {', '.join(sorted(set(raw_under_review) - {'since', 'reason'}))}")
            since = c.day(raw_under_review.get("since"), "under_review.since", past=True)
            reason = c.text(raw_under_review.get("reason"), "under_review.reason")
            if status and status != "published":
                c.problem("under_review is only for a published note; a draft is unreviewed already, and a "
                          "withdrawn note needs withdrawn_reason instead")
            elif since and reason:
                under_review = UnderReview(since, reason)

    if published and next_review and next_review < today:
        overdue = (today - next_review).days
        gate = c.problem if strict_review_dates else c.warn
        if overdue > OVERDUE_FAIL_DAYS:
            gate(f"review overdue by {overdue} days (more than {OVERDUE_FAIL_DAYS}): re-review it or "
                 "set status: withdrawn (plan 4.3)")
        elif under_review is None:
            gate(f"review overdue since {next_review}: re-review it, or add under_review "
                 "{since, reason} while the re-review is under way (plan 4.3)")
        else:
            c.warn(f"review overdue since {next_review}; under review since {under_review.since}")

    specialist = None
    raw_specialist = data.get("specialist_reviewer")
    if raw_specialist is not None:
        if not isinstance(raw_specialist, dict):
            c.problem("specialist_reviewer must be null or a mapping {name, credential, date}")
        else:
            if set(raw_specialist) - {"name", "credential", "date"}:
                c.problem("specialist_reviewer has unknown keys")
            specialist = SpecialistReview(
                c.text(raw_specialist.get("name"), "specialist_reviewer.name"),
                c.text(raw_specialist.get("credential"), "specialist_reviewer.credential"),
                c.day(raw_specialist.get("date"), "specialist_reviewer.date", past=True) or today,
            )
    needs_specialist = bool(sensitive) or cost_level == "higher"
    if published and needs_specialist and specialist is None:
        c.problem("touches a sensitive topic or has a higher cost of being wrong, so it needs "
                  "specialist_reviewer before it can be published (plan 4.2)")

    withdrawn = status == "withdrawn"
    withdrawn_reason = c.text(data.get("withdrawn_reason"), "withdrawn_reason", required=withdrawn)
    withdrawn_on = c.day(data.get("withdrawn_on"), "withdrawn_on", required=withdrawn, past=True)
    if status and not withdrawn:
        for key in ("withdrawn_reason", "withdrawn_on"):
            if data.get(key) not in (None, ""):
                c.problem(f"{key} is only for a withdrawn note (status: withdrawn)")
    if withdrawn and withdrawn_on and review_date and withdrawn_on < review_date:
        c.problem("withdrawn_on must not be before review_date")

    changelog: list[ChangelogEntry] = []
    for i, item in enumerate(c.records(data.get("changelog"), "changelog", ("date", "change", "substantive"))):
        when = c.day(item.get("date"), f"changelog[{i}].date", past=True)
        substantive = item.get("substantive", False)
        if not isinstance(substantive, bool):
            c.problem(f"changelog[{i}].substantive must be true or false")
            substantive = False
        changelog.append(ChangelogEntry(when or today, c.text(item.get("change"), f"changelog[{i}].change"),
                                        substantive))

    if published and not body:
        c.problem("the Markdown body (the explanation) is required once published")
    if published and "TODO" in text:
        c.problem("a published note still contains TODO")
    # The body is shown as plain paragraphs and "- " bullets (no HTML, no
    # links: sources and further viewing carry the links), so a page can
    # render it as text without any HTML injection risk.
    if re.search(r"<[A-Za-z/!]", body):
        c.problem("the body contains HTML; write plain paragraphs and '- ' bullets only")
    if re.search(r"\]\(|https?://", body):
        c.problem("the body contains a link; put links in sources or further_viewing")

    prose = " ".join([title, claim_statement, verdict, agreement, body]).lower()
    for word in WORDING_TO_RECONSIDER:
        if word in prose:
            c.warn(f"uses {word.strip()!r}; check it isn't overclaiming or a medical claim (plan 6.5, 7)")

    if c.problems:
        return None, c.problems, c.warnings
    note = EvidenceNote(
        slug=slug, title=title, claim_statement=claim_statement, verdict_plain=verdict, tier=tier,
        evidence_breakdown=tuple(breakdown), agreement=agreement, known=known, not_known=not_known,
        populations=populations, sensitive_topics=sensitive, cost_level=cost_level, cost_reason=cost_reason,
        sources=tuple(sources), further_viewing=tuple(viewing), related_nutrients=related_nutrients,
        related_canonical_foods=related_foods, reviewer=reviewer, review_date=review_date,
        next_review_date=next_review, specialist_reviewer=specialist, status=status,
        withdrawn_reason=withdrawn_reason, withdrawn_on=withdrawn_on, under_review=under_review, changelog=tuple(changelog), body=body,
    )
    return note, [], c.warnings


def load_dir(path: Path = NOTES_DIR, *, today: date | None = None, strict_review_dates: bool = True) -> LoadResult:
    """Every `*.md` note in `path`, all validated. Raises EvidenceNoteError
    listing every problem in every file; nothing loads if anything fails.
    The running app passes `strict_review_dates=False` (module docstring)."""
    result = LoadResult()
    problems: list[str] = []
    for file in sorted(path.glob("*.md")):
        if file.name.lower() == "readme.md":
            continue
        note, file_problems, warnings = parse_note(file.read_text(encoding="utf-8"), filename=file.name, today=today,
                                                   strict_review_dates=strict_review_dates)
        problems += file_problems
        result.warnings += warnings
        if note is not None:
            result.notes[note.slug] = note
    if problems:
        raise EvidenceNoteError(problems)
    return result


def reference_problems(notes: dict[str, EvidenceNote], nutrient_keys: set[str], canonical_keys: set[str]) -> list[str]:
    """Related keys that don't exist. Kept apart from parsing so the parser
    needs no app data; the CLI and tests pass the real key sets in."""
    problems = []
    for note in notes.values():
        for key in note.related_nutrients:
            if key not in nutrient_keys:
                problems.append(f"{note.slug}.md: related.nutrients {key!r} is not a nutrient key")
        for key in note.related_canonical_foods:
            if key not in canonical_keys:
                problems.append(f"{note.slug}.md: related.canonical_foods {key!r} is not a canonical key")
    return problems
