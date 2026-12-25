# Release checklist

Use this for every production release. Copy it into the release's notes and tick each
line. Commands assume `/opt/jhenaidah` and
`P="docker compose -f docker-compose.prod.yml --env-file .env.production"`.

## Before the release (the day before)

- [ ] CI is green on the release commit: backend lint, types, tests and schema; frontend lint, types, tests and build.
- [ ] The full browser suite has passed against a production build of the web app (`frontend/e2e`, run as in the README).
- [ ] The release notes are written (`RELEASE_NOTES.md`), including migrations and any manual steps.
- [ ] Any migration that rewrites or locks a large table has been timed on a copy of production (restore the latest backup with `scripts/restore.sh check` and time `migrate` against the copy).
- [ ] The owner has approved the release and its time. Pick a quiet time: before 07:00 or after 22:00 Qatar time.
- [ ] Staff are told when the system will be briefly unavailable (typically under 2 minutes).

## Release

- [ ] Back up: `BACKUP_DIR=/var/backups/jhenaidah scripts/backup.sh`. Note the folder name: ______
- [ ] Check that backup: `scripts/restore.sh check /var/backups/jhenaidah/<folder>` passes.
- [ ] Record the running version: `git describe --tags` → ______
- [ ] `git fetch --tags && git checkout <new tag>`
- [ ] Set `APP_RELEASE=<new tag>` in `.env.production`.
- [ ] `$P build` (images are built before anything stops).
- [ ] `$P up -d` (`migrate` runs first; the backend starts only if it succeeds).
- [ ] `$P ps`: every service is `healthy` or `running`, and `migrate` exited 0.

## Smoke checks (within 10 minutes)

- [ ] `curl -fsS https://<domain>/api/v1/health/ready/` returns `"status":"ok"`.
- [ ] `$P exec -T backend python manage.py ops_check` reports no critical checks.
- [ ] `$P exec -T backend python manage.py verify_integrity` passes.
- [ ] Sign in as the owner; the dashboard and **Reports** open.
- [ ] At one till: open the register, sell a low-value item, refund it, and check the receipt.
- [ ] Shop: the product list and a product page load; the cart works.
- [ ] Automatic postings show nothing waiting longer than a few minutes.
- [ ] Error reporting (if configured) shows no new errors.

## Roll back if

Roll back when a smoke check fails and cannot be fixed within 15 minutes, when sales or
payments fail, or when the integrity check fails. Follow
[MONITORING_AND_INCIDENTS.md](MONITORING_AND_INCIDENTS.md#rollback):

- No migrations in the release: check out the previous tag, set `APP_RELEASE`, then `$P up -d --build`.
- With migrations: restore the pre-release backup with `scripts/restore.sh replace` on the previous tag. Any sales made since the backup must be re-entered, so decide quickly.

## After the release

- [ ] Tell staff the release is done.
- [ ] Watch errors and `ops_check` for an hour.
- [ ] Record the release, the backup folder and any issues in the release log below.

## Release log

| Date | Version | By | Backup folder | Result | Notes |
|---|---|---|---|---|---|
| | | | | | |
