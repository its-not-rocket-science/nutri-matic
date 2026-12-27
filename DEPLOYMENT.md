# Deployment

This covers what's required to run the backend outside `docker compose up`
(the default dev setup, which has safe defaults for everything below
except `JWT_SECRET`: compose needs it in a `.env`, see `.env.example`). Read this before deploying anywhere the JWT secret or CORS origin
matters — i.e. anywhere that isn't your own laptop.

## Required environment variables

| Variable | Required in production | Default | Purpose |
|---|---|---|---|
| `DATABASE_URL` | Yes | `postgresql://nutrimatic:nutrimatic@localhost:5433/nutrimatic` | Postgres connection string. The dev default only works against the bundled `docker-compose.yml` Postgres container. |
| `JWT_SECRET` | Yes (enforced) | `dev-secret-change-me` outside compose; none under compose | Signs auth tokens. Generate one: `python -c "import secrets; print(secrets.token_hex(32))"`. `docker-compose.yml` reads it from the untracked `.env` next to it (`${JWT_SECRET:?...}`), so compose refuses to start when it's unset or empty; the production server's `.env` already holds it. Whenever it is set, the backend refuses to start if it is shorter than 32 characters or matches a value published in this repository (`backend/app/auth.py::_resolve_jwt_secret`), whatever `APP_ENV` says. The unset fallback is a fixed public string, allowed only outside `APP_ENV=production`, for tests and bare local runs. Changing it logs every user out (tokens last 24h). |
| `APP_ENV` | Yes — set to `production` | `development` in the app; `production` under `docker-compose.yml` | When `production`, the app refuses to start without `JWT_SECRET` or `REDIS_URL`. `docker-compose.yml` sets it to `production` (before that, compose never passed it, so these checks never ran on the server). Local `docker compose up` therefore runs in production mode too; that works because compose also supplies both variables. |
| `CORS_ORIGINS` | Yes | `http://localhost:5173` | Comma-separated list of frontend origins allowed to call the API (e.g. `https://app.example.com,https://staging.example.com`). |
| `REDIS_URL` | Yes (enforced) | unset | Shared, durable store for the demo-endpoint rate limiter (`app/redis_rate_limit.py`). When `APP_ENV=production` and this is unset, the app refuses to start rather than silently falling back to the process-local, reset-on-every-deploy limiter — see `docs/rate-limiting.md`. Local dev via `docker compose up` already sets this to the bundled `redis` service. |
| `DEMO_RATE_LIMIT_PER_IP` / `DEMO_RATE_LIMIT_PER_IP_WINDOW_SECONDS` | No | `5` / `3600` | Per-IP cap on `POST /api/auth/demo`. See `docs/rate-limiting.md`. |
| `DEMO_RATE_LIMIT_GLOBAL` / `DEMO_RATE_LIMIT_GLOBAL_WINDOW_SECONDS` | No | `300` / `3600` | Global circuit breaker on total demo-account creation. Same doc. |
| `TRUSTED_PROXY_HOP_COUNT` | Only if a reverse proxy/CDN sits in front of this API | `0` (trust nothing) | How many `X-Forwarded-For` hops to trust for rate-limiting's client-IP resolution. Left at `0`, every request is attributed to the raw socket peer, which is *wrong* if a proxy is actually in front (every request then appears to come from the proxy's own address) — but that's a safer default than trusting an unconfigured header. This repository has no reverse-proxy/CDN configuration tracked in it; set this explicitly if the real deployment has one. See `docs/rate-limiting.md`. |
| `SMTP_HOST` | Only if inviting unregistered clinician clients | unset (email sending disabled) | Enables `app/email_sender.py`. Without it, an invite to an address with no account is still recorded but no email goes out; the failure is logged as `clinician_invite_email_not_sent` (without the address), not returned, so the response never reveals whether an address is registered. |
| `SMTP_PORT` | No | `587` | SMTP relay port. |
| `SMTP_USERNAME` / `SMTP_PASSWORD` | No | unset | SMTP auth — login is skipped if either is unset (some relays allow unauthenticated/IP-allowlisted send). |
| `EMAIL_FROM_ADDRESS` | Recommended once `SMTP_HOST` is set | `SMTP_USERNAME`, or empty | `From:` address on outgoing invite emails. |
| `FRONTEND_URL` | Yes, once `SMTP_HOST` is set | `http://localhost:5173` | Base URL used to build the `/invite/{token}` join link sent in a clinician invite email — set to the real deployed frontend origin, or every invite email links back to localhost. |
| `INVITE_RATE_LIMIT_PER_ACCOUNT` / `INVITE_RATE_LIMIT_PER_ACCOUNT_WINDOW_SECONDS` | No | `20` / `3600` | Per-clinician cap on invites — see `app/invite_protection.py`. Every invite counts, whether or not the address is registered, so the limit itself doesn't reveal which it was. |
| `INVITE_RATE_LIMIT_GLOBAL` / `INVITE_RATE_LIMIT_GLOBAL_WINDOW_SECONDS` | No | `200` / `3600` | Global circuit breaker on total invite-email volume. Same in-process, per-instance caveat as `DEMO_RATE_LIMIT_GLOBAL` above. |
| `SHARE_RATE_LIMIT_PER_ACCOUNT` / `SHARE_RATE_LIMIT_PER_ACCOUNT_WINDOW_SECONDS` | No | `20` / `3600` | Per-account cap on recipe-share attempts. Sharing only works with a registered address, so each attempt reveals whether one exists; the cap stops checking addresses in bulk. See `app/enumeration_protection.py`. |
| `REGISTER_CONFLICT_RATE_LIMIT_PER_IP` / `REGISTER_CONFLICT_RATE_LIMIT_PER_IP_WINDOW_SECONDS` | No | `10` / `3600` | Per-IP cap on sign-ups with an already-registered address ("Email already registered"). Only those failed attempts count, but once an IP is over budget every sign-up from it is refused. Without `TRUSTED_PROXY_HOP_COUNT` behind a proxy, all visitors share one budget; collisions are rare, so ordinary sign-ups are only affected after repeated ones. Same doc. |
| `ACCOUNT_EXPORT_RATE_LIMIT_PER_ACCOUNT` / `ACCOUNT_EXPORT_RATE_LIMIT_WINDOW_SECONDS` | No | `10` / `3600` | Per-account cap on "Download my data" (`GET /api/account/export`), which reads every row the account owns. See `app/account_protection.py`. |
| `ACCOUNT_DELETE_PASSWORD_FAILURE_LIMIT` / `ACCOUNT_DELETE_PASSWORD_FAILURE_WINDOW_SECONDS` | No | `5` / `3600` | Per-account cap on wrong passwords re-entered to delete the account (`POST /api/account/delete`) or change the password (`POST /api/account/password`); both share one budget, so a stolen session token can't be used to guess the password. Once over budget, every such attempt is refused until the window passes. Same doc. |
| `DEPLOYMENT_PERMITTED_SURFACES` | Yes, if the phytate extension's `--apply` write path is ever used | unset (fails closed — `--apply` refuses every surface) | Comma-separated list of `app.source_licence_policy` surfaces *this deployment* is actually provisioned to serve (e.g. `personal_free_ui,personal_free_internal_api`) — a second, deployment-level check `import_reviewed_phytate_mappings.py --apply` consults in addition to the source's own licence policy. Unset is a real, intentional default (not a gap to silently work around): it means no surface is declared, so a write is refused until an operator explicitly states what this deployment serves. |
| `OPS_DIAGNOSTIC_TOKEN` | No | unset (endpoint always returns `401`) | Shared secret gating `GET /api/ready/licence-policy-coverage` (`app/routers/health.py`) — an operations-only diagnostic that reports whether every stored phytate-extension compound/source pair has a registered licence policy. Checked via `X-Ops-Diagnostic-Token` header, `hmac.compare_digest`. Set this only if you intend to actually poll that diagnostic; leaving it unset is safe, not broken. |
| `EVIDENCE_NOTES_ENABLED` | No | unset (off: every `/api/evidence-notes` route answers `404`) | Set to `1` or `true` to serve published evidence notes (`app/routers/evidence.py`, `docs/plans/evidence-tiers-plan.md`). Keep it off in production until the owner has taken legal advice on the GB nutrition and health claims rules (plan section 6). Only notes with `status: published` are ever served, whatever this is set to. `docker-compose.yml` passes it from the server `.env` as `${EVIDENCE_NOTES_ENABLED:-0}`, so unset or empty is off. See [Evidence notes in production](#evidence-notes-in-production). |
| `EVIDENCE_CORRECTIONS_EMAIL` | Before evidence notes go live (plan section 4.3) | unset (no "Report a problem" link) | The address that receives "Report a problem with this note" emails. Each published note's page shows a `mailto:` link to it, with the note's slug and `EVIDENCE_NOTES_VERSION` in the subject; nothing is sent through the server or recorded. Must be a single plain address: anything else is logged and ignored, which hides the link. Passed from the server `.env` by `docker-compose.yml`; empty means unset. |
| `EVIDENCE_CORRECTIONS_RESPONSE_DAYS` | No | unset (no reply time shown) | Whole working days, 1 to 60, that the owner commits to replying within. Shown under the link as "We aim to reply within N working days". Ignored without `EVIDENCE_CORRECTIONS_EMAIL`. Passed from the server `.env` by `docker-compose.yml`; empty means unset. |

## Minimal production checklist

1. Set `JWT_SECRET` in the server's `.env` (next to `docker-compose.yml`;
   see `.env.example`) to a private, random value of at least 32
   characters. Compose has no default for it and won't start without it.
2. `APP_ENV=production` (compose sets it) so a missing `JWT_SECRET` fails startup loudly
   instead of silently degrading auth security.
3. Set `CORS_ORIGINS` to your actual frontend origin(s).
4. Point `DATABASE_URL` at a real, backed-up Postgres instance and run
   the Alembic migration workflow in `docs/migrations.md` — schema
   creation and evolution is Alembic's job now, not a redeploy alone.
   **Every existing database needs a one-time `alembic stamp
   aac138c38096` before its first Alembic-enabled deploy** — see that
   doc for exactly why and how.
5. Build with `@sveltejs/adapter-vercel` (operational-hardening prompt
   6 — resolved; this repo has a live Vercel project already connected
   via GitHub, so this is the adapter that actually matches current
   hosting, not a guess). It talks to the backend over `VITE_API_URL`,
   baked in at build time — set per-environment in the Vercel project's
   own dashboard, not this repo's `.env`. **Production is live at
   https://nutri-matic.uk/** — public-launch hardening prompt 5 made
   this the canonical origin; the Vercel project alias
   (nutri-matic.vercel.app) permanently redirects to it (see
   `frontend/src/hooks.server.ts`). See `docs/frontend-deployment.md`
   for the build command, Vercel project configuration, and the smoke
   tests this was verified against, and `docs/security-headers.md` for
   the canonical-domain redirect and CSP/security-header design.
6. Set `REDIS_URL` to a real Redis instance — required (the app refuses
   to start without it once `APP_ENV=production`) for the demo-endpoint
   rate limiter to be genuinely shared and durable across
   restarts/instances rather than the process-local fallback. See
   `docs/rate-limiting.md`. If a reverse proxy or CDN sits in front of
   this API, also set `TRUSTED_PROXY_HOP_COUNT` — left at its default of
   `0`, every request appears to come from the proxy's own address.

## Deployment checklist (production-hardening prompt 4)

The "Minimal production checklist" above is what a first deploy needs.
This is what every deploy that touches the database or ships a schema
change should walk through, in order.

**1. Backups**
- Confirm automated Postgres backups are configured and recent (point-
  in-time recovery is ideal; at minimum, a scheduled `pg_dump`).
- Take a manual backup immediately before this deploy regardless —
  automated backup timing won't necessarily line up with the exact
  moment you're about to run a migration, and a fresh, known-good
  restore point costs little.

**2. Migrations**
- If this is the database's first Alembic-enabled deploy, confirm it's
  been stamped: `alembic current` should show `aac138c38096` (or later)
  — if it shows nothing, **run `python -m app.verify_pre_alembic_schema`
  first and confirm PASS** before stamping (see `docs/migrations.md` —
  `stamp` doesn't check anything itself, it just records a claim; this
  repo's own `docker-compose` database was stamped without this check
  before the tool existed and turned out not to actually match the
  baseline — a real, not hypothetical, mistake this step exists to
  prevent repeating). Only once it passes, run `alembic stamp
  aac138c38096` (running `upgrade head` on an unstamped pre-existing
  database fails loudly, which is correct, but don't let that be the
  first time you discover it needed stamping).
- Where practical, run `alembic upgrade head` against a staging copy of
  the database first.
- In production, `alembic upgrade head` runs automatically before
  `uvicorn` starts (`backend/Dockerfile`'s `CMD`) — after the deploy,
  confirm it actually reached head: `alembic current` should match
  `alembic heads` exactly. A container that's serving traffic on an
  old revision (migration silently failed but the process kept running
  some other way) is worse than one that failed to start.

**3. Schema verification**
- Spot-check the columns/constraints the deploy's migrations touch —
  `\d <table>` in `psql`, or query `information_schema.columns` — matches
  what the migration claims (nullability in particular; a migration that
  claims to set `NOT NULL` but didn't reach that step is a silent bug).
- On a from-scratch database, confirm the `pg_trgm` extension exists
  (`\dx` in `psql`) — the baseline migration creates it, but it's cheap
  to double check on a deploy that matters.

**4. Smoke tests** (after the new version is serving traffic, before
   declaring the deploy done)
- `GET /api/recommendations/ingredients?entry_date=<today>` for a real
  or throwaway account returns `200` with a well-formed body (exercises
  the DB connection, the profile/eligibility path, and — if the account
  has any diary entries — the `DiaryEntry.updated_at`/`version` columns
  most recently added).
- Full substitution-apply round trip: log a recipe to the diary, fetch
  `GET /api/recommendations/substitutions?entry_id=...`, apply the top
  suggestion via `POST /api/recommendations/substitutions/apply`, and
  confirm the diary entry's `recipe_id` changed and `version`
  incremented by exactly 1. This is the one write path recommendation
  suggestions have, and the one most recently restructured (production-
  hardening prompt 3) — worth a real end-to-end check, not just a
  reachability ping.
- Register a throwaway account end-to-end (register → log a diary
  entry → load the diary page) to confirm the frontend can actually
  reach the backend (`VITE_API_URL` correctly pointed, `CORS_ORIGINS`
  includes the frontend's real deployed origin — a CORS misconfiguration
  won't show up in a backend-only health check).

**5. Rollback**
- **Application code**: redeploying the previous release is safe as
  long as its code tolerates the *current* (possibly newer) schema —
  true for every migration in this repo so far, since each only adds
  nullable-then-backfilled or safely-defaulted columns, never removes
  or repurposes one. Check the specific migrations involved before
  assuming this holds for a future one.
- **Database**: prefer `alembic downgrade -1` for undoing only the most
  recent migration, and only alongside rolling back the application
  code that depends on it — see `docs/migrations.md`'s own rollback
  section for two specific hazards already on record: the `updated_at`
  migration's `downgrade()` genuinely loses data (drops the column), and
  the baseline's `downgrade()` drops every table in the application and
  must never run against a database with real data. For anything beyond
  the single most recent migration, restore from the backup taken in
  step 1 rather than chaining `alembic downgrade` calls.

**6. Monitoring**
- Watch error rates on `/api/recommendations/*`, `/api/diary`, and
  `/api/meal-plan` specifically for the first hour after any deploy that
  touches the database — these are the endpoints most recently changed.
- Watch migration duration and lock time during the `alembic upgrade
  head` step itself. The `version` column migration is a fast,
  metadata-only operation (constant default, no table rewrite — see its
  own docstring); the `updated_at` migration backfills every existing
  row, so its duration scales with `diary_entries`/`meal_plan_entries`
  row counts and is the one worth watching on a database with real
  usage history.
- **No error-tracking or alerting service is used**, by choice: errors
  are read from the backend container logs, and uptime is checked by
  `.github/workflows/uptime-check.yml`. See `docs/monitoring.md`.

## Historical manual migrations (frozen — superseded by Alembic)

**This section is a frozen historical record, not a live process.** Every
schema change from production-hardening prompt 1 onward is an Alembic
migration under `backend/migrations/versions/` — see `docs/migrations.md`
for the current workflow. The SQL below predates Alembic and is kept only
so a database that somehow missed one of these along the way (this list
was compiled by hand, over many rounds of work, before migrations
existed to enforce it) has a reference for what it might still be
missing; Alembic's own baseline migration (`aac138c38096`) already
captures the end state of everything below for any database being
migrated fresh.

```sql
-- users.plan / users.plan_expires_at (Phase 3.1 entitlements)
ALTER TABLE users ADD COLUMN IF NOT EXISTS plan VARCHAR NOT NULL DEFAULT 'free';
ALTER TABLE users ADD COLUMN IF NOT EXISTS plan_expires_at TIMESTAMPTZ;

-- food_nutrients query performance (Phase 5.2 technical audit — see
-- docs/production-readiness-audit.md; measured 137ms -> 0.2ms on a
-- 222k-row table for the gap-suggestions/meal-optimize query path)
CREATE INDEX IF NOT EXISTS ix_food_nutrients_key_amount
    ON food_nutrients (nutrient_key, amount_per_100g);

-- recipes.is_public / collections.is_public (Phase 4 stock-recipe feature —
-- visible to every user regardless of ownership, still owner-only to edit)
ALTER TABLE recipes ADD COLUMN IF NOT EXISTS is_public BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE collections ADD COLUMN IF NOT EXISTS is_public BOOLEAN NOT NULL DEFAULT FALSE;

-- users.currency (Phase 4 — ISO 4217 code overriding the browser locale's
-- implied currency for price/cost displays; null means "follow the browser")
ALTER TABLE users ADD COLUMN IF NOT EXISTS currency VARCHAR;

-- users.goal (Phase 4 — onboarding goal, used to personalize the dashboard;
-- null means "not set", distinct from any specific goal value)
ALTER TABLE users ADD COLUMN IF NOT EXISTS goal VARCHAR;

-- recipes.source_url / recipes.method (optional source-link + free-text
-- cooking instructions) — previously missing from this list entirely;
-- found and added while migrating a real pre-existing database that had
-- never had it applied.
ALTER TABLE recipes ADD COLUMN IF NOT EXISTS source_url VARCHAR;
ALTER TABLE recipes ADD COLUMN IF NOT EXISTS method VARCHAR;

-- Stock recipe library (see docs/stock-recipes.md) — system-account
-- ownership, per-recipe/per-ingredient provenance, and robustness ratings
-- for the curated recipe library imported/maintained by
-- `python -m app.stock_recipes`.
ALTER TABLE users ADD COLUMN IF NOT EXISTS is_system BOOLEAN NOT NULL DEFAULT FALSE;

ALTER TABLE recipes ADD COLUMN IF NOT EXISTS import_slug VARCHAR;
CREATE UNIQUE INDEX IF NOT EXISTS ix_recipes_import_slug ON recipes (import_slug);
ALTER TABLE recipes ADD COLUMN IF NOT EXISTS source_name VARCHAR;
ALTER TABLE recipes ADD COLUMN IF NOT EXISTS source_licence VARCHAR;
ALTER TABLE recipes ADD COLUMN IF NOT EXISTS retrieved_at TIMESTAMPTZ;
ALTER TABLE recipes ADD COLUMN IF NOT EXISTS parser_version VARCHAR;
ALTER TABLE recipes ADD COLUMN IF NOT EXISTS content_fingerprint VARCHAR;
ALTER TABLE recipes ADD COLUMN IF NOT EXISTS stock_status VARCHAR;
ALTER TABLE recipes ADD COLUMN IF NOT EXISTS match_coverage_lines DOUBLE PRECISION;
ALTER TABLE recipes ADD COLUMN IF NOT EXISTS match_coverage_mass DOUBLE PRECISION;
ALTER TABLE recipes ADD COLUMN IF NOT EXISTS unresolved_ingredients JSON;
ALTER TABLE recipes ADD COLUMN IF NOT EXISTS educational_note VARCHAR;

ALTER TABLE collection_recipes ADD COLUMN IF NOT EXISTS assignment_source VARCHAR;
ALTER TABLE collection_recipes ADD COLUMN IF NOT EXISTS assignment_confidence DOUBLE PRECISION;
ALTER TABLE collection_recipes ADD COLUMN IF NOT EXISTS assignment_reason VARCHAR;
ALTER TABLE collection_recipes ADD COLUMN IF NOT EXISTS approval_status VARCHAR NOT NULL DEFAULT 'approved';

-- recipe_ingredient_provenance / robustness_results are brand new tables —
-- Base.metadata.create_all() creates those automatically on next backend
-- startup, same as any other new table. No ALTER TABLE needed for them.

-- Household profiles (multiple individuals per account) — profiles is a
-- brand new table, created automatically by create_all(); every other
-- personal-data table gets a nullable profile_id alongside its existing
-- user_id (kept, not dropped — see models.Profile's docstring). Three of
-- these tables have a uniqueness constraint that was scoped to user_id
-- alone and must move to profile_id, or two profiles under one account
-- couldn't each have their own row for the same date/tag.
--
-- Rollout is two steps, in order:
--   1. Deploy this code + run the block below.
--   2. Run `python -m app.migrate_profiles` (idempotent, re-runnable) and
--      confirm it reports zero remaining NULL profile_id rows before
--      relying on any profile_id-scoped endpoint.
ALTER TABLE dietary_constraints ADD COLUMN IF NOT EXISTS profile_id INTEGER REFERENCES profiles(id);
ALTER TABLE diary_entries ADD COLUMN IF NOT EXISTS profile_id INTEGER REFERENCES profiles(id);
ALTER TABLE diary_snapshots ADD COLUMN IF NOT EXISTS profile_id INTEGER REFERENCES profiles(id);
ALTER TABLE weight_logs ADD COLUMN IF NOT EXISTS profile_id INTEGER REFERENCES profiles(id);
ALTER TABLE meal_plan_entries ADD COLUMN IF NOT EXISTS profile_id INTEGER REFERENCES profiles(id);
ALTER TABLE meal_plan_templates ADD COLUMN IF NOT EXISTS profile_id INTEGER REFERENCES profiles(id);
ALTER TABLE diary_meal_templates ADD COLUMN IF NOT EXISTS profile_id INTEGER REFERENCES profiles(id);
ALTER TABLE saved_filter_presets ADD COLUMN IF NOT EXISTS profile_id INTEGER REFERENCES profiles(id);

-- uq_dietary_constraint / uq_diary_snapshot_user_date / uq_weight_log_user_date
-- move from (user_id, ...) to (profile_id, ...) — Postgres allows any
-- number of NULLs in a unique constraint, so this is safe to run before
-- migrate_profiles.py backfills profile_id (existing NULL rows don't
-- conflict with each other in the meantime).
ALTER TABLE dietary_constraints DROP CONSTRAINT IF EXISTS uq_dietary_constraint;
ALTER TABLE dietary_constraints ADD CONSTRAINT uq_dietary_constraint UNIQUE (profile_id, category, tag);
ALTER TABLE diary_snapshots DROP CONSTRAINT IF EXISTS uq_diary_snapshot_user_date;
ALTER TABLE diary_snapshots ADD CONSTRAINT uq_diary_snapshot_user_date UNIQUE (profile_id, entry_date);
ALTER TABLE weight_logs DROP CONSTRAINT IF EXISTS uq_weight_log_user_date;
ALTER TABLE weight_logs ADD CONSTRAINT uq_weight_log_user_date UNIQUE (profile_id, log_date);

-- robustness_results: prompt section 4 replaces "one row per recipe,
-- upserted in place on every re-analysis" with immutable history rows
-- (is_latest flags the one current result). A database whose
-- robustness_results table predates this change needs the old implicit
-- "one row per recipe_id" uniqueness relaxed and the new flag column
-- added — existing rows default to is_latest=TRUE, which is correct
-- (there was only ever one row per recipe before this).
ALTER TABLE robustness_results ADD COLUMN IF NOT EXISTS is_latest BOOLEAN NOT NULL DEFAULT TRUE;
-- drops whatever unique constraint enforced that "one per recipe_id" —
-- name depends on how the original table was created; check
-- \d robustness_results and adjust if this particular name doesn't match:
ALTER TABLE robustness_results DROP CONSTRAINT IF EXISTS robustness_results_recipe_id_key;
CREATE INDEX IF NOT EXISTS ix_robustness_results_recipe_id_is_latest ON robustness_results (recipe_id, is_latest);
-- replaces that dropped uniqueness with the correct one: at most one
-- is_latest=TRUE row per recipe (not "at most one row per recipe" at
-- all) — a partial unique index, supported by Postgres and by SQLite
-- 3.8.0+ (what the test suite runs against), so it's enforced by the
-- database itself, not just by _upsert_robustness's application code.
CREATE UNIQUE INDEX IF NOT EXISTS uq_robustness_results_recipe_id_latest
    ON robustness_results (recipe_id) WHERE is_latest;

-- recipe_ingredient_provenance.match_relationship (prompt section 8) —
-- which AliasRelationship (exact/regional_equivalent/close_analogue/
-- category_proxy/reviewed_substitution) an alias/manual_review match came
-- from; null for canonical/fuzzy matches and pre-existing rows.
ALTER TABLE recipe_ingredient_provenance ADD COLUMN IF NOT EXISTS match_relationship VARCHAR;

-- recipe_ingredient_provenance: mapping-quality provenance fields
-- (prompt section 5) — rationale text, which fdc_id/food_id (if any) an
-- alias/reviewed match was pinned to regardless of whether it actually
-- resolved, whether resolution had to fall back to the description
-- search, and any target-validation warning. All null for canonical/
-- fuzzy matches, an unresolved ingredient, or a pre-existing row.
ALTER TABLE recipe_ingredient_provenance ADD COLUMN IF NOT EXISTS match_rationale VARCHAR;
ALTER TABLE recipe_ingredient_provenance ADD COLUMN IF NOT EXISTS match_preferred_fdc_id INTEGER;
ALTER TABLE recipe_ingredient_provenance ADD COLUMN IF NOT EXISTS match_preferred_food_id INTEGER;
ALTER TABLE recipe_ingredient_provenance ADD COLUMN IF NOT EXISTS match_used_fallback BOOLEAN;
ALTER TABLE recipe_ingredient_provenance ADD COLUMN IF NOT EXISTS match_validation_warning VARCHAR;
```

## Evidence notes in production

Evidence notes are **off in production**. The backend reads three settings,
all passed into the container by `docker-compose.yml` from the server's
`.env` (next to the compose file):

| Variable | Compose default | Effect when unset or empty |
|---|---|---|
| `EVIDENCE_NOTES_ENABLED` | `0` | Every `/api/evidence-notes` route answers `404`; `/evidence` pages show nothing. |
| `EVIDENCE_CORRECTIONS_EMAIL` | empty | No "Report a problem with this note" link. |
| `EVIDENCE_CORRECTIONS_RESPONSE_DAYS` | empty | No reply time shown. |

`backend/tests/test_compose_production_env.py` checks these defaults, that
empty values start cleanly without warnings, and that values in the `.env`
reach the app.

### Launch gates (all must be met before switching it on)

Decided by the owner on 2026-12-23: all four gates are mandatory, and
evidence notes stay off in production until the owner explicitly
authorises activation.

1. **Legal advice** on the questions in plan §10 Q3
   (`docs/plans/evidence-tiers-plan.md`, items marked ⚖ in §6): whether notes
   in an app with paid tiers are commercial communications or marketing;
   the Northern Ireland position; defamation risk; and the medical-device
   boundary if notes are ever personalised. Q3 is unanswered.
2. **A working corrections inbox**: the mailbox exists, someone monitors
   it, and a test email to it has been delivered. None of this is done
   yet. Decided settings, not yet configured on the server:
   `EVIDENCE_CORRECTIONS_EMAIL=corrections@nutri-matic.uk` and
   `EVIDENCE_CORRECTIONS_RESPONSE_DAYS=10`. The app shows this as "We aim
   to reply within 10 working days", roughly 14 calendar days excluding
   public holidays, so its wording needs no change. The reply time is a
   target for a first reply, not a promise that a correction is made
   within it; the handling steps are in
   `backend/app/evidence_notes/notes/README.md`.
3. **A public corrections policy** that readers can find from the
   evidence pages. It should say how reports are checked against the
   note's sources, that changes are made openly with a dated changelog
   entry, and that the reply time is a target for a first reply, not for
   a fix. Page: `/evidence/policy`
   (`frontend/src/routes/evidence/policy/+page.svelte`), linked from the
   evidence index and every note. It shows nothing until
   `GET /api/evidence-notes/policy` answers (404 while notes are off), and
   takes the corrections address and reply time from that response, the
   same settings each note uses. Keep it in step with how reports are
   actually handled. Privacy and retention for corrections email are open
   (plan §10 Q9): no privacy notice exists yet.
4. **Explicit authorisation** from the owner for the activation itself.

### Activation (only after the gates)

The compose passthrough must already be deployed (it is on `main` once
this section is). Then, on the server:

```sh
cd ~/nutri-matic
cp .env .env.bak-$(date +%Y%m%d%H%M%S)      # keep the previous settings
# Append (or edit) only these lines; leave every other line alone:
#   EVIDENCE_NOTES_ENABLED=1
#   EVIDENCE_CORRECTIONS_EMAIL=corrections@nutri-matic.uk
#   EVIDENCE_CORRECTIONS_RESPONSE_DAYS=10
docker compose up -d --no-deps backend   # recreates only the backend
docker compose ps backend                # check it is "Up" (it has no healthcheck)
```

A value in `.env` survives restarts and later deploys, since every deploy
recreates the backend from the same compose file and `.env`.

Verify:

- `https://api.nutri-matic.uk/api/ready` returns `200`.
- `https://api.nutri-matic.uk/api/evidence-notes` lists every published note
  with the current `evidence_notes_version`.
- `https://api.nutri-matic.uk/api/evidence-notes/<slug>` returns `200` and
  carries the corrections address and reply time.
- `https://nutri-matic.uk/evidence` lists the notes, and a note page shows
  its tier, sources, reviewer, review date and the "Report a problem" link.
- `docker compose logs --since 10m backend` shows no new errors, and no
  "is not a single email address" or "must be a whole number" warning.

### Rollback

Remove the `EVIDENCE_NOTES_ENABLED` line from `.env` (or set it to `0`), or
restore the backup, then `docker compose up -d --no-deps backend`. Check that
`https://api.nutri-matic.uk/api/evidence-notes` answers `404` again. No data
is involved: notes are files in the image, and nothing is recorded per
reader.

## What's deliberately not covered here

Refresh tokens, per-tier session limits, and shorter-lived access tokens
are a live design question, not an oversight — see
`docs/auth-model-review.md` for the reasoning as of this app's current
scale. Revisit that doc before assuming the current access-token-only model
(24-hour tokens, `JWT_EXPIRY` in `backend/app/auth.py`) is wrong.

## Deploy key and server-side allowlist

The GitHub Actions deploy key (`PROD_SSH_KEY`) is locked to a forced command in
`/root/.ssh/authorized_keys`: `command="/root/deploy-allowed-commands.sh",no-port-forwarding,no-X11-forwarding,no-agent-forwarding,no-pty`.
The script's source of truth is `deploy/deploy-allowed-commands.sh` in this
repo; copy it to the server (mode `0700`, owner root) whenever it changes.

It accepts only fixed actions (`rehearsal-dump`, and the exact
`alembic current`, `migrate_profiles` and `demo_purge` strings the workflows
send) and `deploy <40-hex-sha>`. A deploy must be a commit already on `origin/main`.
There is no `eval`, so a compromised workflow cannot run arbitrary commands as
root. Rejections are logged to syslog under the `deploy-wrapper` tag
(`journalctl -t deploy-wrapper`).

**Rolling out a wrapper change:** install the new script on the server *before*
merging a workflow change that depends on it. The new script keeps every
existing exact-match command, so older workflow versions keep working.

The server runs its installed copy, `/root/deploy-allowed-commands.sh`, not
the file in the repo checkout, so merging a change to
`deploy/deploy-allowed-commands.sh` does nothing on the server by itself.
After merging, re-install it (copy it to `/root/deploy-allowed-commands.sh`,
mode `0700`, owner root). The merge's own production deploy runs whichever
copy is installed when it is approved, so re-install before approving that
deploy if it should use the new behaviour.

### The rehearsal's database copy has no personal data

The `rehearse-migration` job restores a copy of the production database on a
GitHub-hosted runner, so it can run the new migrations against production's
real schema before anything touches the server. Since privacy audit step 10,
it sends `rehearsal-dump`. The wrapper runs `pg_dump` with
`--exclude-table-data` for every table listed in its `PERSONAL_TABLES`: the
`users` table and every table that refers to it, directly or through another
listed table (profiles, diaries, recipes, clinician links, API keys and so
on). The copy keeps the structure of every table, plus the food catalogue,
canonical foods and import records, but no rows from any of those tables.

- **Keeping the list complete:** `backend/tests/test_rehearsal_dump_exclusions.py`
  works out the user-linked tables from the models' foreign keys and fails if
  `PERSONAL_TABLES` differs. A new table that refers to a user therefore fails
  CI until it is added to the list. After adding it, re-install the wrapper.
- **What the rehearsal no longer checks:** a migration that changes data in a
  user table (a backfill, a dedupe, a new `NOT NULL` column without a default)
  runs here against empty tables, so a failure that depends on real rows is
  only caught by the migration tests in CI or on the server itself. Test such
  migrations against realistic rows in `backend/tests/test_migrations.py`.
- **No full dump:** the wrapper no longer accepts the old full `pg_dump`
  command, so the deploy key cannot export personal data at all. A full
  dump for a backup is taken on the server by someone with root access,
  as in `docs/runbooks/rotate-db-password.md`.

### What a deploy restarts

`deploy <sha>` runs `docker compose build backend` and then
`docker compose up -d --no-deps backend`. It recreates **only the backend**
container. Postgres and Redis are never restarted or recreated by a deploy,
even when their settings in `docker-compose.yml` or the server `.env`
changed. (Before `--no-deps`, compose recreated them during the deploy
whenever their config differed from what was running.)

So a Postgres or Redis config change (image tag, environment, ports,
volumes, healthcheck, or a `.env` value they read) is not live until an
operator applies it deliberately, in a quiet window:

```sh
cd ~/nutri-matic
docker compose up -d postgres redis   # recreates only those whose config changed
docker compose ps                     # wait for both to be "(healthy)"
curl -sf https://api.nutri-matic.uk/api/ready && echo ready OK
```

This restarts the database and/or Redis: open connections drop and requests
fail for a few seconds (the backend reconnects on its own; see #118). Data
stays in the `postgres_data` volume. Redis holds only rate-limit counters,
which start fresh.

A deploy also no longer starts Postgres or Redis if they are stopped. If
either is down, start it with the command above before deploying.


## When the backend deploy workflow runs

`.github/workflows/deploy.yml` starts after every successful CI run on `main`,
but its first job (`changes`) diffs the new commit against the **last
successful production deploy** and only lets the migration rehearsal and the
production deploy run when a path under `backend/` or `deploy/`,
`docker-compose.yml`, a `Dockerfile`, or `deploy.yml` itself changed since then.
Frontend-only or docs-only changes (the frontend is deployed by Vercel) show
both jobs as *skipped* and queue no production approval.

The last good deploy is marked by the lightweight tag `deployed-prod`. The
deploy job's final step moves it (`git tag -f` + `git push -f`) to the deployed
SHA, and only after the deploy, the live `alembic current` check and the smoke
test have all passed; that step is why the deploy job alone has
`contents: write`. Because the diff runs from the tag rather than from the
commit's parent, backend changes are not lost when several commits land in one
push, when a CI run is cancelled, or when a production approval is rejected:
they stay in the diff until a deploy actually succeeds. A deliberate rollback
(see "Deploy ordering and rollbacks" below) moves the tag back too, so the
next run compares against what is really live.

The job fails open (`needed=true`, with a warning in the run) when the tag is
missing or the diff can't be computed. If the tag isn't an ancestor of the new
commit (e.g. the last deploy was a manual run from another branch) it logs a
warning and compares the two trees directly.

To force a backend deploy anyway, run the workflow by hand: **Actions →
Rehearse and Deploy Backend → Run workflow** on `main` (or
`gh workflow run deploy.yml --ref main`); `workflow_dispatch` always rehearses
and then waits for the usual production approval, regardless of the tag.

### Deploy ordering and rollbacks

Two guards in `deploy.yml` stop production from moving backwards by accident:

- **One deploy at a time.** The `deploy` job is in the concurrency group
  `prod-deploy` with `cancel-in-progress: false`. A deploy that is already
  running is never cancelled; the next one waits behind it.
  GitHub keeps only **one** pending deploy in the group: if a third run
  arrives, it replaces the pending one, which shows as *cancelled*. Nothing is
  lost: its changes are still in the diff against `deployed-prod`, so the
  newer run deploys them.
- **No accidental rollback.** After approval, and before contacting the
  server, the deploy job fetches the current `deployed-prod` tag. If the
  commit to deploy is a **strict ancestor** of it (an older commit on the
  same line of `main`), the run fails with "an older commit than what is
  deployed; not rolling back" and the server is not touched. This is what
  happens if an older run's approval is clicked after a newer commit has been
  deployed. Fix: reject or ignore the old run; nothing needs undoing.
  Deploying the same commit again, or any newer commit, is allowed, and so is
  a manual run on `main` (its HEAD is never older than what's deployed). If
  the tag is missing, the check is skipped with a warning.

**Rolling back on purpose.** Run the workflow by hand from `main` with the
older commit and the rollback flag:

```sh
gh workflow run deploy.yml --ref main -f sha=<40-hex sha on main> -f allow_rollback=true
```

(or **Actions → Rehearse and Deploy Backend → Run workflow**, with the same
two fields). Always run it on `main`: a manual run uses the workflow file from
the ref it runs on, so running it on an old commit would use that commit's
`deploy.yml`, without these guards. The run rehearses that commit, waits for
the usual approval, deploys it and moves `deployed-prod` back to it, so the
next automatic run compares against what is really live. The server wrapper
still refuses any commit that is not on `origin/main`.

A rollback only covers application code. If a migration was added after the
target commit, that commit's code doesn't know the database's current Alembic
revision: the rehearsal (and the backend's own `alembic upgrade head` on
start) fail. Roll the database back first, following "5. Rollback" above and
`docs/migrations.md`.

### Resetting `deployed-prod` by hand

Only needed if the tag is wrong (e.g. production was changed outside this
workflow). Point it at the SHA that is actually running on the server:

```sh
# on the server: cd nutri-matic && git rev-parse HEAD
git fetch origin
git tag -f deployed-prod <live-sha>
git push -f origin refs/tags/deployed-prod
```

Deleting it (`git push origin :refs/tags/deployed-prod`) is also safe: the next
run fails open and deploys, and a successful deploy recreates the tag. If tag
pushes start failing in the deploy job, check that no tag ruleset blocks
`deployed-prod` for GitHub Actions.
