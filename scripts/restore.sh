#!/usr/bin/env bash
# Restore a backup made by scripts/backup.sh (docs/operations/BACKUP_AND_RECOVERY.md).
#
#   scripts/restore.sh check   <backup folder>   # restore into a scratch database and verify
#   scripts/restore.sh replace <backup folder>   # disaster recovery: replace the live data
#
# "check" never touches the live database: it restores into "<db>_restore_check", runs
# verify_integrity against it, compares the record counts with the backup's manifest,
# checks that the private-files archive opens, then drops the scratch database. Run it
# after every backup change and at least monthly; record each run in the runbook.
#
# "replace" stops the application, restores the database and private files over the
# live ones, migrates, verifies and starts the application again. It asks for the
# database name to be typed as confirmation (or CONFIRM=<db name>).
#
# Settings (environment): COMPOSE, MANAGE_LOCAL and DB_NAME as for backup.sh; MEDIA_DIR to restore
# private files into a host folder instead of the container volume.
set -euo pipefail

mode="${1:-}"
src="${2:-}"
[ "$mode" = check ] || [ "$mode" = replace ] || { sed -n '2,18p' "$0"; exit 2; }
[ -f "$src/database.dump" ] || { echo "No database.dump in '$src'" >&2; exit 2; }
src="$(cd "$src" && pwd)"
cd "$(dirname "$0")/.."  # the repository root, where the compose files are

COMPOSE="${COMPOSE:-docker compose -f docker-compose.prod.yml --env-file .env.production}"
# manage <args>: run manage.py in the backend container, or on this host with MANAGE_LOCAL=1
# (from backend/, with the environment already set; used for development and drills).
manage() {
  if [ -n "${MANAGE_LOCAL:-}" ]; then
    (cd backend && uv run python manage.py "$@")
  else
    $COMPOSE exec -T ${DATABASE_URL_OVERRIDE:+-e DATABASE_URL="$DATABASE_URL_OVERRIDE"} backend python manage.py "$@"
  fi
}
APP_SERVICES="${APP_SERVICES-proxy frontend backend worker beat}"

log() { printf '%s %s\n' "$(date -u +%H:%M:%S)" "$*"; }
psql_db() { $COMPOSE exec -T db sh -c "psql -v ON_ERROR_STOP=1 -q -U \"\$POSTGRES_USER\" -d postgres -c \"$1\""; }
db_name() { $COMPOSE exec -T db sh -c 'printf %s "$POSTGRES_DB"'; }
restore_into() {
  $COMPOSE exec -T db sh -c "pg_restore --no-owner --exit-on-error -U \"\$POSTGRES_USER\" -d \"$1\"" \
    < "$src/database.dump"
}

log "checksums"
(cd "$src" && sha256sum --quiet -c SHA256SUMS)
live="${DB_NAME:-$(db_name)}"

if [ "$mode" = check ]; then
  scratch="${live}_restore_check"
  log "restoring into scratch database $scratch"
  psql_db "DROP DATABASE IF EXISTS $scratch WITH (FORCE);"
  psql_db "CREATE DATABASE $scratch;"
  restore_into "$scratch"
  log "verifying the restored copy"
  url="$(manage shell -c "from urllib.parse import quote; from django.conf import settings as s; d = s.DATABASES['default']; print('postgres://' + quote(d['USER'], safe='') + ':' + quote(d['PASSWORD'], safe='') + '@' + d['HOST'] + ':' + str(d['PORT'] or 5432) + '/$scratch')" | tail -n 1)"
  if [ -n "${MANAGE_LOCAL:-}" ]; then
    DATABASE_URL="$url" manage verify_integrity --json > "$src/restore-check.json" || true
  else
    DATABASE_URL_OVERRIDE="$url" manage verify_integrity --json > "$src/restore-check.json" || true
  fi
  python3 - "$src/manifest.json" "$src/restore-check.json" <<'PY'
import json, sys
before, after = (json.load(open(p)) for p in sys.argv[1:3])
for c in after["checks"]:
    print(("ok   " if c["ok"] else "FAIL ") + c["check"] + ": " + c["detail"])
diff = {k: (before["counts"].get(k), v) for k, v in after["counts"].items()
        if before["counts"].get(k) != v}
for k, (b, a) in diff.items():
    print(f"note {k}: {b} at backup, {a} restored (writes between the count and the dump)")
if not diff:
    print("ok   record counts match the backup manifest")
sys.exit(0 if after["ok"] else 1)
PY
  log "private files archive: $(tar -tzf "$src/media.tar.gz" | grep -vc '/$' || true) files"
  psql_db "DROP DATABASE $scratch WITH (FORCE);"
  log "restore check passed"
  exit 0
fi

# --- replace -------------------------------------------------------------------------
if [ "${CONFIRM:-}" != "$live" ]; then
  read -r -p "This replaces ALL live data in '$live' with $src. Type the database name: " answer
  [ "$answer" = "$live" ] || { echo "Not confirmed; nothing changed."; exit 1; }
fi
if [ -n "$APP_SERVICES" ]; then
  log "stopping the application"
  $COMPOSE stop $APP_SERVICES
fi
log "replacing database $live"
psql_db "DROP DATABASE IF EXISTS $live WITH (FORCE);"
psql_db "CREATE DATABASE $live;"
restore_into "$live"
log "replacing private files"
if [ -n "${MEDIA_DIR:-}" ]; then
  find "$MEDIA_DIR" -mindepth 1 -delete
  tar -C "$MEDIA_DIR" -xzf "$src/media.tar.gz"
else
  $COMPOSE run --rm -T --no-deps backend sh -c \
    'find /app/private-media -mindepth 1 -delete && tar -C /app/private-media -xzf -' \
    < "$src/media.tar.gz"
fi
log "migrating and verifying"
if [ -n "${MANAGE_LOCAL:-}" ]; then
  manage migrate --noinput
else
  $COMPOSE run --rm --no-deps migrate
fi
if [ -n "${MANAGE_LOCAL:-}" ]; then
  manage verify_integrity
else
  # The backend is stopped here, so run the check in a one-off container.
  $COMPOSE run --rm -T --no-deps backend python manage.py verify_integrity
fi
if [ -n "$APP_SERVICES" ]; then
  log "starting the application"
  $COMPOSE start $APP_SERVICES
fi
log "restore complete"
