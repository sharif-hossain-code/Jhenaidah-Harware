# Deployment

How the Jhenaidah ERP runs in production and how to deploy it for the first time. The
release-by-release steps are in [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md). Design
notes are in ADR-0017 (`docs/architecture/ARCHITECTURE_DECISIONS.md`).

> **Status:** the production stack is built and tested in development: the configuration
> checks, the proxy configuration, a production build of the web app against the full
> browser test suite, and a backup and restore drill. **No production server exists
> yet.** Choosing the host, the domain and the email provider is the owner's decision.

## What runs

One Linux server (or VM) with Docker Compose runs `docker-compose.prod.yml`:

| Service | What it does | Reachable from |
|---|---|---|
| `proxy` | Caddy: HTTPS with automatic certificates, HTTP→HTTPS redirect, security headers, compression | The internet (ports 80 and 443) |
| `frontend` | Next.js web app (ERP, till, shop) | Proxy only |
| `backend` | Django API under gunicorn (3 workers by default) | Proxy only |
| `worker` | Celery worker: accounting postings, emails | Internal |
| `beat` | Celery scheduler, exactly one: order expiry, postings, reminders, heartbeat | Internal |
| `migrate` | Runs once per release: migrations, permission catalogue, static files | Internal |
| `db` | PostgreSQL 16 | Internal only, no published port |
| `redis` | Cache, rate limits, task queue | Internal only, no published port |

Data lives in Docker volumes: `postgres_data`, `redis_data`, `private_media` (delivery
proofs and attachments), `static_files`, `beat_schedule` and Caddy's certificates.
Backups go to `BACKUP_DIR` on the host and off-site (see
[BACKUP_AND_RECOVERY.md](BACKUP_AND_RECOVERY.md)).

### Suggested size

For the five branches and the online shop: 2 vCPU, 4 GB RAM and 60 GB SSD, in a data
centre in or near Qatar. The load test (see [PERFORMANCE.md](PERFORMANCE.md)) ran 76
requests a second with 3 API workers on 4 CPUs. Start there and watch the load.

## Secrets and configuration

All secrets come from `.env.production` on the server, which is never committed:

```bash
cp deploy/env.production.example .env.production
chmod 600 .env.production   # readable only by the deploy user
```

Fill in every value. Generate secrets with
`python3 -c "import secrets; print(secrets.token_urlsafe(64))"`. Keep a copy of the file
in the business's password manager: without it, backups can still be restored, but the
email, monitoring and payment settings would have to be found again.

The backend refuses to start with an unsafe configuration:

- a missing, short or development `DJANGO_SECRET_KEY`;
- an empty `DJANGO_ALLOWED_HOSTS`, or one that contains `*`;
- the sandbox payment provider turned on without its 32-character webhook secret.

The sandbox payment provider is **off** in production. Real card payments need a
provider integration, which is not built yet (Phase 5 note).

`python manage.py check --deploy` passes with these settings, and a test runs it on every
change (`apps/core/tests/test_operations.py`).

## HTTPS, domain and headers

1. Point the domain's DNS `A` (and `AAAA`) record at the server.
2. Set `SITE_DOMAIN`, `PUBLIC_URL`, `DJANGO_ALLOWED_HOSTS`, `FRONTEND_URL` and
   `ACME_EMAIL` in `.env.production`.
3. Open ports 80 and 443 in the firewall. Close everything else except SSH, and allow
   SSH by key only.

Caddy obtains and renews the Let's Encrypt certificate itself. Headers:

- Every response gets HSTS, `X-Content-Type-Options` and `Referrer-Policy` from the proxy.
- Web pages also get a content security policy, `X-Frame-Options: DENY`, a permissions
  policy and `Cross-Origin-Opener-Policy` from `frontend/src/lib/security-headers.ts`.
- API responses get Django's security headers: HSTS, nosniff, frame denial, referrer
  and opener policies, and secure, HTTP-only session cookies.

**HSTS ramp.** Start with `DJANGO_SECURE_HSTS_SECONDS=300`. After a week of working
HTTPS, raise it to `31536000` and set the proxy header to match. Submitting the domain to
the browsers' preload list is a separate decision for the owner, because it is hard to
undo.

**Django admin.** `/admin/` is reachable through the proxy for superusers only. To
limit it to the office's IP address, add a `@admin_ip` matcher in `deploy/Caddyfile`.

## First deployment

```bash
git clone <repository> /opt/jhenaidah && cd /opt/jhenaidah
git checkout v1.0.0
cp deploy/env.production.example .env.production   # then fill it in
mkdir -p /var/backups/jhenaidah
docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build
docker compose -f docker-compose.prod.yml --env-file .env.production ps   # all healthy
```

Then:

1. Create the organization and the owner's login (the password is asked for twice):
   ```bash
   docker compose -f docker-compose.prod.yml --env-file .env.production exec backend \
     python manage.py create_organization --slug jhenaidah \
       --name "Jhenaidah Building Materials & Hardware" \
       --owner-username owner --owner-email owner@<domain>
   ```
   It adds the default roles and units. Then sign in as the owner and set up branches,
   warehouses and staff (training guide, "Owner"). Set `STOREFRONT_ORGANIZATION=jhenaidah`
   in `.env.production` for the online shop.
2. Set up the books: `python manage.py setup_accounting jhenaidah` (chart of accounts
   and fiscal year). The accountant must approve the chart first (`docs/accounting/ACCOUNTING_POLICY.md`).
3. Import data in the order of [DATA_MIGRATION_PLAN.md](DATA_MIGRATION_PLAN.md).
4. Turn on backups, monitoring and alerts (below), and run a restore check.

Never run `seed_dev_data` in production: it refuses to run unless `DEBUG` is on.

## Scheduled jobs

Inside the stack, the `beat` service runs:

| Job | When | If it fails |
|---|---|---|
| Expire unpaid online orders | Every minute | Runs again next minute (idempotent) |
| Post accounting events | Every minute, and after each sale | Failed postings wait on **Automatic postings** with a reason; retried there |
| Overdue payment reminders | 08:00 Qatar time | Runs again next day; each customer at most weekly |
| Worker heartbeat | Every minute | `ops_check` alerts after 5 minutes |
| Customer emails (on demand) | After each order event | Retried after 1, 2 and 4 minutes, then marked failed and alerted |

On the host, create the log files once. The deploy user cannot create files in `/var/log`,
and a job whose log cannot be opened does not run at all:

```bash
sudo install -o "$USER" -m 640 /dev/null /var/log/jhenaidah-backup.log
sudo install -o "$USER" -m 640 /dev/null /var/log/jhenaidah-integrity.log
```

Then add these to the deploy user's crontab:

```cron
# Database and private files, every night at 01:30 Qatar time (22:30 UTC)
30 22 * * * cd /opt/jhenaidah && BACKUP_DIR=/var/backups/jhenaidah BACKUP_REMOTE=offsite:jhenaidah scripts/backup.sh >> /var/log/jhenaidah-backup.log 2>&1
# Operational checks every 5 minutes; emails OPS_ALERT_EMAILS when something is wrong
*/5 * * * * cd /opt/jhenaidah && docker compose -f docker-compose.prod.yml --env-file .env.production exec -T backend python manage.py ops_check --alert > /dev/null 2>&1
# Integrity check every Sunday at 03:00 Qatar time
0 0 * * 0 cd /opt/jhenaidah && docker compose -f docker-compose.prod.yml --env-file .env.production exec -T backend python manage.py verify_integrity >> /var/log/jhenaidah-integrity.log 2>&1
```

## Updating

Follow [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md). In short: back up, pull the tag,
`up -d --build` (the `migrate` service runs before the new backend starts), run the
smoke checks. If they fail, roll back.

## AWS Amplify (web app only)

The supported production setup is the single server described above (ADR-0017). AWS
Amplify can build and serve only `frontend/`. It has no place for the Django API, the
Celery worker and scheduler, or Redis, and its own database and sign-in features are not
used by this project. Without a separately hosted API, pages open but sign-in, the ERP,
the till and the shop do not work.

The build settings are in `amplify.jsonc` (used when Amplify's **Root directory** is the
default `./`) and `frontend/amplify.jsonc` (used when it is `frontend`). Change both
together. In Amplify:

1. Keep **Root directory** as `./`, or set it to `frontend`. Without these files a build
   from `./` fails with `Could not read package.json`, because the repository root has none.
2. Keep `name` in both files the same as the app's name in Amplify.
3. Do not add an Amplify database or sign-in (auth) to the app.
4. Once the API has a public HTTPS address, set these environment variables and deploy
   again: `API_INTERNAL_URL` (the API's address) and `SITE_URL` (the web app's address).
   On the API, set `FRONTEND_URL` to the web app's address.

Amplify limits a request to 6 MB, against 20 MB on the single server, so larger uploads
fail there.
