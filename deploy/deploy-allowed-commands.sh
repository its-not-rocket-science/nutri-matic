#!/bin/bash
# Forced-command wrapper for the GitHub Actions deploy key.
#
# Install on the server as /root/deploy-allowed-commands.sh (mode 0700,
# owned by root) and reference it from the deploy key's line in
# /root/.ssh/authorized_keys:
#
#   command="/root/deploy-allowed-commands.sh",no-port-forwarding,no-X11-forwarding,no-agent-forwarding,no-pty ssh-ed25519 AAAA... github-actions-deploy
#
# Every request is matched against a fixed list. There is NO eval and no
# pattern matching on free text: a command is either one of the exact
# strings below or `deploy <40-hex-sha>`, which is validated and then runs a
# fixed sequence that this script, not the caller, defines.
#
# Anything else is rejected and logged. Callers: .github/workflows/
# deploy.yml, demo-purge.yml, migrate-profiles.yml.

set -uo pipefail

APP_DIR="${NUTRI_MATIC_DIR:-/root/nutri-matic}"
CMD="${SSH_ORIGINAL_COMMAND-}"

log() { logger -t deploy-wrapper -- "$*" 2>/dev/null || true; }

reject() {
  log "REJECTED: ${CMD:0:200}"
  echo "Rejected: command not in allowlist" >&2
  exit 1
}

run_in_app() {
  cd "$APP_DIR" || exit 1
  "$@"
}

# Tables whose rows belong to, or are tied to, a user account (privacy
# audit step 10). `rehearsal-dump` keeps their structure but none of their
# rows, so the copy deploy.yml restores on a GitHub-hosted runner carries no
# personal data. A table referencing any of these is tied too, so the dump
# never holds a row pointing at an excluded one. backend/tests/
# test_rehearsal_dump_exclusions.py fails if this list falls out of step
# with the models: add a new user-linked table here, then re-install.
PERSONAL_TABLES=(
  users
  profiles
  profile_goals
  medical_recommendation_acknowledgements
  dietary_constraints
  diary_entries
  diary_snapshots
  diary_meal_templates
  diary_meal_template_items
  meal_plan_entries
  meal_plan_templates
  meal_plan_template_entries
  weight_logs
  food_prices
  saved_filter_presets
  recipes
  recipe_ingredients
  recipe_ingredient_provenance
  recipe_shares
  recipe_ratings
  recipe_comments
  recipe_tags
  robustness_results
  collections
  collection_recipes
  api_keys
  clinician_client_links
  clinician_notes
)

rehearsal_dump() {
  local args=()
  local table
  for table in "${PERSONAL_TABLES[@]}"; do
    args+=("--exclude-table-data=public.${table}")
  done
  run_in_app docker compose exec -T postgres pg_dump -U nutrimatic -Fc "${args[@]}" nutrimatic
}

deploy() {
  local sha="$1"
  set -e
  cd "$APP_DIR"
  git fetch origin
  # Only commits that are already on origin/main may be deployed. This
  # blocks deploying an unmerged branch even if the workflow is dispatched
  # from one.
  if ! git merge-base --is-ancestor "$sha" origin/main; then
    echo "Refusing to deploy $sha: not an ancestor of origin/main" >&2
    exit 1
  fi
  git checkout --quiet "$sha"
  echo "Deploying commit: $(git rev-parse HEAD)"
  export RELEASE_VERSION="$sha"
  docker compose build backend
  # --no-deps: a deploy recreates only the backend. Without it, compose also
  # recreates postgres or redis whenever their config differs from what's
  # running (e.g. after a .env change), restarting the database mid-deploy.
  # Postgres/redis config changes are applied by hand; see DEPLOYMENT.md.
  docker compose up -d --no-deps backend
}

case "$CMD" in
  rehearsal-dump)
    log "rehearsal-dump"
    rehearsal_dump
    ;;
  # Full dump, personal data included. Kept only so a deploy run started
  # before this wrapper and deploy.yml switched to rehearsal-dump still
  # works (DEPLOYMENT.md, "Rolling out a wrapper change"). Remove it in a
  # follow-up once a deploy has used rehearsal-dump.
  "cd nutri-matic && docker compose exec -T postgres pg_dump -U nutrimatic -Fc nutrimatic")
    log "pg_dump (full, deprecated)"
    run_in_app docker compose exec -T postgres pg_dump -U nutrimatic -Fc nutrimatic
    ;;
  "cd nutri-matic && docker compose exec -T backend alembic current")
    run_in_app docker compose exec -T backend alembic current
    ;;
  "cd nutri-matic && docker compose exec -T backend python -m app.migrate_profiles --dry-run")
    log "migrate_profiles --dry-run"
    run_in_app docker compose exec -T backend python -m app.migrate_profiles --dry-run
    ;;
  "cd nutri-matic && docker compose exec -T backend python -m app.migrate_profiles")
    log "migrate_profiles"
    run_in_app docker compose exec -T backend python -m app.migrate_profiles
    ;;
  "cd nutri-matic && docker compose exec -T backend python -m app.demo_purge purge")
    log "demo_purge purge"
    run_in_app docker compose exec -T backend python -m app.demo_purge purge
    ;;
  "cd nutri-matic && docker compose exec -T backend python -m app.demo_purge purge --apply")
    log "demo_purge purge --apply"
    run_in_app docker compose exec -T backend python -m app.demo_purge purge --apply
    ;;
  deploy\ *)
    sha="${CMD#deploy }"
    # Exactly 40 lowercase hex characters, nothing else. Anchored regex on
    # the whole remaining string, so no whitespace, newline, or shell
    # metacharacter can pass.
    if [[ "$sha" =~ ^[0-9a-f]{40}$ ]]; then
      log "deploy $sha"
      ( deploy "$sha" )
    else
      reject
    fi
    ;;
  *)
    reject
    ;;
esac
