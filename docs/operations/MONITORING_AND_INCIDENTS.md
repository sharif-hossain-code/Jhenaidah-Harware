# Monitoring and incident runbook

## What is watched

| Signal | How | Alert |
|---|---|---|
| Site up and API ready | External uptime monitor (for example UptimeRobot or Better Stack) polling `https://<domain>/api/v1/health/ready/` every minute | 2 failures in a row |
| Operational checks | Uptime monitor polling `https://<domain>/api/v1/health/ops/` with header `Authorization: Bearer <OPS_CHECK_TOKEN>`; it answers 503 when anything is critical | Any 503 |
| The same checks from the server | `manage.py ops_check --alert` every 5 minutes from cron; emails `OPS_ALERT_EMAILS` | On any warning or critical |
| Application errors | Sentry (optional, `SENTRY_DSN`); request bodies, cookies and user details are stripped | New issue, or a spike |
| Integrity | `manage.py verify_integrity` weekly from cron; also part of every release and restore | Any failure |
| Logs | JSON logs from every container (`docker compose logs`), each API line with its request id | Searched when investigating |

### The operational checks (`apps/core/monitoring.py`)

| Check | Critical when | Warning when |
|---|---|---|
| database | unreachable | |
| redis | unreachable | |
| worker | no heartbeat from the scheduler and worker for 5 minutes | |
| accounting_postings | an event has waited more than 15 minutes | events need attention on **Automatic postings** |
| customer_emails | | an email failed in the last 24 hours after its retries |
| backups | no backup, or the newest is more than 26 hours old | `BACKUP_DIR` not set |

The checks report counts and ages only, never business data.

## Severity

| Level | Meaning | Examples | Response |
|---|---|---|---|
| **SEV1** | Selling has stopped or data is wrong | Site down; tills cannot check out; payments marked paid without money; integrity check fails | Now, any hour. Owner told within 15 minutes |
| **SEV2** | A part is broken, with a workaround | Online shop down but tills work; postings stuck; reports wrong | Same working day |
| **SEV3** | Minor | One report slow; an email failed | Next working day |

## Responding to an incident

1. **Acknowledge** the alert and note the time. Open an incident note (the template is below).
2. **Protect the business:**
   - If tills cannot sell, branches use numbered paper sale slips and key them in later.
   - If online payments are in doubt, close the shop under **Store settings**.
3. **Look:**
   - `P ps`: which service is unhealthy?
   - `P logs --since 30m <service>`
   - `P exec -T backend python manage.py ops_check`
   - Sentry, filtered on the request id that a user reports from an error message.
4. **Fix or roll back.** Prefer rolling back (below) over fixing in a hurry. Never edit data in the database by hand. Corrections go through the application: reversals, credit notes, adjustments.
5. **Confirm:** `ops_check` is clean, `verify_integrity` passes, and a test sale works.
6. **Review:** within 3 working days for SEV1 and SEV2, using the template below.

### Common incidents

| Symptom | Likely cause | Action |
|---|---|---|
| `worker` critical | Worker or beat stopped, or Redis is full | `P restart worker beat`; check `P logs worker`. Postings and emails catch up by themselves |
| Postings waiting | Worker down, or a closed period | **Automatic postings** shows the reason; reopen the period or move the event's date (the accountant decides) |
| Site down, API ready | Frontend or proxy | `P restart frontend proxy`; check the certificate in `P logs proxy` |
| Everything down | Server, disk or database | Check disk with `df -h`, then `P ps`. Restore from backup if the database is lost ([BACKUP_AND_RECOVERY.md](BACKUP_AND_RECOVERY.md)) |
| Slow pages | A heavy report or the server short of memory | `docker stats`; ask users to narrow report dates; raise `GUNICORN_WORKERS` if CPU allows |
| Integrity check fails | A bug or manual database change | SEV1. Stop and investigate; do not "fix" balances by hand. `check_stock_ledger` names the items |
| Customer emails failing | SMTP credentials or provider | Check the `EMAIL_*` settings; failed emails show on the order |

## Rollback

Use this when a release breaks something and the fix is not quick.

1. Find the previous version in the release log ([RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md)).
2. **The release had no migrations** (the release notes say so):
   ```bash
   git checkout <previous tag>
   sed -i "s/^APP_RELEASE=.*/APP_RELEASE=<previous tag>/" .env.production
   $P up -d --build
   ```
   The data is untouched; the old code runs on the same database.
3. **The release had migrations:** the old code may not work with the new schema. Restore the backup taken just before the release on the previous tag:
   ```bash
   git checkout <previous tag>
   scripts/restore.sh replace /var/backups/jhenaidah/<pre-release folder>
   ```
   Anything recorded since that backup is lost and must be re-entered from paper slips, the till receipts and the payment provider's report. This is why releases with migrations happen when the business is closed.
4. Run the smoke checks from the release checklist.

**Tested:** the restore path in step 3 was exercised in the drill on 2 December 2026
(BACKUP_AND_RECOVERY.md). The step 2 path is a plain redeploy of an earlier image, but a
switch between two real versions has not been run yet. Rehearse it on the staging copy
before go-live, as the first UAT item for operations.

## Incident note template

```
Incident: <short title>            Severity: SEV1/2/3
Started: <Qatar time>   Detected: <time, by alert or person>   Resolved: <time>
Impact: <who could not do what; sales or orders affected>
Timeline: <times and what was seen and done>
Cause: <what actually went wrong>
Fix: <what restored service>
Data: <anything re-entered or corrected, and how it was checked>
Follow-up: <changes to prevent it, with owner and date>
```
