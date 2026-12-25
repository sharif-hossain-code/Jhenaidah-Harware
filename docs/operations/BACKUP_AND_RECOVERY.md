# Backup and recovery runbook

## What is backed up

| Data | Where it lives | How | Kept |
|---|---|---|---|
| Database: every business record, the ledger and the audit log | `postgres_data` volume | `pg_dump` custom format, nightly | 14 days on the server, plus off-site |
| Private files: delivery proofs and attachments | `private_media` volume | tar.gz, nightly | Same |
| Configuration and secrets | `.env.production` | Password manager, by hand when it changes | Always |
| Code | Git tags | GitHub | Always |

Redis holds only the cache, rate-limit counters and queued tasks, so it is not backed up.
A lost queue is safe: unposted accounting events stay in the database and post on the
next run.

**Targets:** at most 24 hours of data lost (RPO) and the system back within 4 hours
(RTO). To lose less data, run the backup more often, for example every 4 hours, or
use the managed database's point-in-time recovery if the database moves to a managed
service.

## Running a backup

```bash
cd /opt/jhenaidah
BACKUP_DIR=/var/backups/jhenaidah BACKUP_REMOTE=offsite:jhenaidah scripts/backup.sh
```

Each run writes `BACKUP_DIR/<UTC time>/`, containing:

- `database.dump`: the PostgreSQL custom-format dump.
- `media.tar.gz`: the private files.
- `manifest.json`: an integrity check and record counts taken just before the dump.
- `SHA256SUMS`: checksums of the three files above.

A run that fails leaves a `*.partial` folder, which the next run removes. Backups older
than `KEEP_DAYS` (14) are removed. With `BACKUP_REMOTE` set, each backup is also copied
off-site with `rclone`. Configure an rclone remote with an encrypted bucket, held in a
different provider or region from the server.

`ops_check` alerts when the newest backup is more than 26 hours old.

## Checking a backup (do this monthly, and after any change to backups)

```bash
scripts/restore.sh check /var/backups/jhenaidah/<folder>
```

This never touches the live database. It:

1. checks the checksums (a damaged file stops it here);
2. restores into a scratch database, `<db>_restore_check`;
3. runs `verify_integrity` against the restored copy: migrations, stock ledger, balanced journals and the inventory reconciliation;
4. compares the record counts with the backup's manifest;
5. checks that the private-files archive opens;
6. drops the scratch database.

Record each check in the drill log below.

## Full restore (disaster recovery)

Use this when the database is lost or corrupted, or when a release must be undone.

1. Declare an incident ([MONITORING_AND_INCIDENTS.md](MONITORING_AND_INCIDENTS.md)) and tell staff to use paper sale slips.
2. Pick the backup: normally the newest one whose `restore.sh check` passes. If the server is gone, build a new one ([DEPLOYMENT.md](DEPLOYMENT.md)) and copy the folder from off-site: `rclone copy offsite:jhenaidah/<folder> /var/backups/jhenaidah/<folder>`.
3. Check out the code version that made the backup (see the release log). A newer version's migrations would run on top of it, which is also fine.
4. Run `scripts/restore.sh replace /var/backups/jhenaidah/<folder>` and type the database name to confirm. The script:
   - stops the application;
   - replaces the database and the private files;
   - runs migrations;
   - runs `verify_integrity`;
   - starts the application again.
5. Re-enter anything recorded on paper since the backup. Then reconcile the tills and online payments for the gap against the bank and the payment provider.
6. Write the incident review.

## Drill log

| Date | Backup | What was done | Result | By |
|---|---|---|---|---|
| 2 Dec 2026 | Development database after the full browser run (744 KB: database.dump, media.tar.gz with 13 files) | `backup.sh` (database, private files, manifest, checksums); `restore.sh check` into a scratch database; `restore.sh replace` into a throwaway database and folder, which removed a stale file and restored all 13 files; a backup with one changed byte | Backup written in 3 s. Check passed: migrations, stock ledger, journals and inventory reconciliation, with record counts matching the manifest (11 users, 41 stock movements, 38 journals, 142 audit events). Replace passed the same checks. The damaged backup was refused at the checksum step before anything was restored | Claude (development container) |
| | Production | First monthly check after go-live | | |
