#!/usr/bin/env bash
# Back up the database and private files (docs/operations/BACKUP_AND_RECOVERY.md).
#
#   BACKUP_DIR=/var/backups/jhenaidah scripts/backup.sh
#
# Writes BACKUP_DIR/<UTC time>/ with:
#   database.dump   PostgreSQL custom-format dump (pg_restore reads it)
#   media.tar.gz    private files (delivery proofs, attachments)
#   manifest.json   integrity check and record counts taken just before the dump
#   SHA256SUMS      checksums of the three files
# A backup folder only gets its final name once every file is written, so a failed run
# leaves a "*.partial" folder that the next run removes.
#
# Settings (environment):
#   BACKUP_DIR      required; where backups go
#   KEEP_DAYS       days of local backups to keep (default 14)
#   COMPOSE         compose command (default: the production stack)
#   MANAGE_LOCAL    set to 1 to run manage.py on this host instead of in the container
#   DB_NAME         database to back up (default: the db container's POSTGRES_DB)
#   MEDIA_DIR       back up private files from this host folder instead of the container
#   BACKUP_REMOTE   optional rclone destination for an off-site copy, e.g. "b2:jhenaidah"
set -euo pipefail

: "${BACKUP_DIR:?Set BACKUP_DIR}"
BACKUP_DIR="$(mkdir -p "$BACKUP_DIR" && cd "$BACKUP_DIR" && pwd)"
cd "$(dirname "$0")/.."  # the repository root, where the compose files are
umask 077
KEEP_DAYS="${KEEP_DAYS:-14}"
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

stamp="$(date -u +%Y-%m-%dT%H%MZ)"
final="$BACKUP_DIR/$stamp"
work="$final.partial"
mkdir -p "$work"

log() { printf '%s %s\n' "$(date -u +%H:%M:%S)" "$*"; }

log "integrity check and record counts"
manage verify_integrity --json > "$work/manifest.json"

log "database dump"
db="${DB_NAME:-$($COMPOSE exec -T db sh -c 'printf %s "$POSTGRES_DB"')}"
$COMPOSE exec -T db sh -c "pg_dump --format=custom --no-owner -U \"\$POSTGRES_USER\" '$db'" \
  > "$work/database.dump"
# A custom-format dump starts with "PGDMP"; anything else is an error message.
[ "$(head -c 5 "$work/database.dump")" = "PGDMP" ] || { echo "database dump failed" >&2; exit 1; }

log "private files"
if [ -n "${MEDIA_DIR:-}" ]; then
  tar -C "$MEDIA_DIR" -czf "$work/media.tar.gz" .
else
  $COMPOSE exec -T backend tar -C /app/private-media -czf - . > "$work/media.tar.gz"
fi

(cd "$work" && sha256sum database.dump media.tar.gz manifest.json > SHA256SUMS)
# The files stay private to this user. The folder may be entered but not listed, so that
# ops_check (another user, in the backend container) can see how old the dump is.
chmod 711 "$work"
mv "$work" "$final"
log "backup written to $final ($(du -sh "$final" | cut -f1))"

if [ -n "${BACKUP_REMOTE:-}" ]; then
  log "off-site copy to $BACKUP_REMOTE"
  rclone copy "$final" "$BACKUP_REMOTE/$stamp"
fi

log "removing local backups older than $KEEP_DAYS days and unfinished runs"
find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -name '*.partial' ! -path "$work" \
  -exec rm -r -- {} +
find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -name '20*Z' -mtime "+$KEEP_DAYS" \
  -exec rm -r -- {} +
log "done"
