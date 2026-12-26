# Put the system on a cloud server: step by step

This guide takes you from no server to a running system. Do it twice: first for a
**staging** (test) site, then for the **live** site. Work from top to bottom.

Commands marked **Server** are typed on the cloud server, after you connect with SSH.
Replace `erp.example.qa` with your own address everywhere.

> **Before you start:** the production fixes found on 26 December 2026 must be merged
> into `main`. Without them the background jobs do
> not start, the site never opens, and the shop's product pages show an error.

## Part A. Decide and buy (you, about a day)

| # | You need | Suggestion |
|---|---|---|
| 1 | A cloud account | Google Cloud (Doha region `me-central1`) or Microsoft Azure (`Qatar Central`). Both keep the data in Qatar |
| 2 | A web address | Use a subdomain such as `erp.example.qa`, and `staging.example.qa` for the test site. Do not use the bare domain: the site tells browsers to use HTTPS for everything under its address |
| 3 | An email sending service | Any SMTP provider. You need its host, port 587, user name and password, and the DNS records it asks for |
| 4 | Off-site backup storage | A private storage bucket at a **different** company or region from the server |
| 5 | A password manager | To keep the settings file. Losing it is costly |

Online card payment is **not possible yet**. No payment company is connected, and the shop
has no cash-on-delivery option. Go live with the ERP and tills first and keep the shop closed.

## Part B. Create the server (about 30 minutes)

1. In the cloud console create a virtual machine:
   - Ubuntu 24.04 LTS, x86, 2 vCPU, 8 GB memory (4 GB is the minimum), 60 GB SSD disk;
   - a **static** public IP address;
   - sign-in by SSH key, not by password.
2. In the cloud firewall allow only:
   - ports 80 and 443 from anywhere;
   - port 22 from your office's IP address only.
3. At your domain company add an `A` record: `erp` → the server's IP address.
4. Check it from your PC. It must show the server's IP address before you continue:

   ```powershell
   nslookup erp.example.qa
   ```

## Part C. Prepare the server (about 15 minutes)

Connect from your PC with `ssh <user>@<server IP>`, then:

**Server.** Update it and turn on automatic security updates:

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y ca-certificates curl git unattended-upgrades rclone
sudo dpkg-reconfigure -plow unattended-upgrades
```

**Server.** Install Docker (from the official Docker instructions for Ubuntu):

```bash
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
sudo tee /etc/apt/sources.list.d/docker.sources <<REPO
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: $(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}")
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
REPO
sudo apt update
sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker "$USER"
```

Sign out and connect again, then check with `docker run --rm hello-world`.

## Part D. Install the system (about 30 minutes)

**Server.** Get the code. `v1.0.0` is the release tag made on GitHub after merging:

```bash
sudo mkdir -p /opt/jhenaidah /var/backups/jhenaidah
sudo chown "$USER" /opt/jhenaidah /var/backups/jhenaidah
git clone https://github.com/sharif-hossain-code/Jhenaidah-Harware.git /opt/jhenaidah
cd /opt/jhenaidah && git checkout v1.0.0
cp deploy/env.production.example .env.production && chmod 600 .env.production
```

**Server.** Make two secrets. Run this twice and use a different result for each:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(64))"
```

**Server.** Open the file with `nano .env.production` and fill it in:

| Setting | Value |
|---|---|
| `APP_RELEASE` | `v1.0.0` |
| `SITE_DOMAIN`, `DJANGO_ALLOWED_HOSTS` | `erp.example.qa` |
| `PUBLIC_URL`, `FRONTEND_URL` | `https://erp.example.qa` |
| `ACME_EMAIL` | An email you read; certificate warnings go there |
| `DJANGO_SECRET_KEY`, `POSTGRES_PASSWORD` | The two secrets. Set the database password **before** the first start; changing it later needs extra steps |
| `EMAIL_HOST`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL` | From your email provider |
| `STOREFRONT_ORGANIZATION` | `jhenaidah` |
| `OPS_CHECK_TOKEN` | A third secret, for the uptime monitor |
| `OPS_ALERT_EMAILS` | Who gets warnings |
| `PAYMENT_SANDBOX_ENABLED` | `false` on the live site |

On **staging only**, set `PAYMENT_SANDBOX_ENABLED=true` and add a line
`PAYMENT_SANDBOX_WEBHOOK_SECRET=<another secret>`, so the shop can be tested with pretend
payments. Never do this on the live site: anyone could mark an order as paid.

Copy the finished file into the password manager. Never send it by email or commit it.

**Server.** Start everything. The first start takes several minutes:

```bash
echo 'alias P="docker compose -f /opt/jhenaidah/docker-compose.prod.yml --env-file /opt/jhenaidah/.env.production"' >> ~/.bashrc
source ~/.bashrc
P up -d --build
P ps -a
```

What you should see: `db`, `redis`, `backend`, `worker` and `frontend` are **healthy**,
`beat` and `proxy` are **Up**, and `migrate` is **Exited (0)**. Open
`https://erp.example.qa`: the page loads with a padlock.

If something is wrong, look at its messages: `P logs --tail 50 <name>`.

## Part E. First set-up

1. **Server.** Create the business and the owner's sign-in. It asks for a password twice:

   ```bash
   P exec backend python manage.py create_organization --slug jhenaidah \
     --name "Jhenaidah Building Materials & Hardware" \
     --owner-username owner --owner-email owner@example.qa
   ```

2. **Server.** After your accountant approves the chart of accounts
   (`docs/accounting/ACCOUNTING_POLICY.md`):

   ```bash
   P exec backend python manage.py setup_accounting jhenaidah
   ```

3. Sign in at `https://erp.example.qa/login` as `owner`. Add branches, warehouses, staff and roles.
4. Import products, suppliers, customers and opening stock in the order given in
   `docs/operations/DATA_MIGRATION_PLAN.md`.
5. Shop: open **Store settings**. On the live site keep the shop closed for now.

Never run `seed_dev_data` on the live site, and do not copy the database from your PC. It
holds test accounts and test orders.

## Part F. Backups and alerts (do not skip)

1. **Server.** Connect the off-site storage with `rclone config`. Name it `offsite`.
2. **Server.** Make a backup and prove that it can be restored:

   ```bash
   cd /opt/jhenaidah
   BACKUP_DIR=/var/backups/jhenaidah BACKUP_REMOTE=offsite:jhenaidah scripts/backup.sh
   scripts/restore.sh check "$(ls -d /var/backups/jhenaidah/20*Z | tail -1)"
   ```

   The last line must say `restore check passed`.
3. **Server.** Create the log files. Without them the nightly job does not run:

   ```bash
   sudo install -o "$USER" -m 640 /dev/null /var/log/jhenaidah-backup.log
   sudo install -o "$USER" -m 640 /dev/null /var/log/jhenaidah-integrity.log
   ```

4. **Server.** Run `crontab -e` and paste the three jobs from
   `docs/operations/DEPLOYMENT.md`, section "Scheduled jobs".
5. **Server.** Check everything at once. It must end with `overall: ok`:

   ```bash
   P exec backend python manage.py ops_check
   ```

6. In an uptime service, watch `https://erp.example.qa/api/v1/health/ready/` every minute.
7. Send yourself a password reset from the sign-in page. This proves that email works.

## Part G. Test on staging, then go live

1. Staff work through `docs/operations/UAT_PLAN.md` on the staging site. Every scenario
   marked critical must pass. The till printer, cash drawer and scanner still need a real test.
2. Practise an update and a rollback once on staging.
3. The owner signs the go-live approval in the UAT plan.
4. Build the live server with Parts B to F. Move the data on a quiet day.
5. On the first morning, each branch makes one small sale and refund.

## Later updates

**Server.** Always back up first, and pick a quiet hour:

```bash
cd /opt/jhenaidah
BACKUP_DIR=/var/backups/jhenaidah BACKUP_REMOTE=offsite:jhenaidah scripts/backup.sh
git fetch --tags && git checkout <new tag>
sed -i "s/^APP_RELEASE=.*/APP_RELEASE=<new tag>/" .env.production
P build && P up -d && P ps -a
```

The full checklist and the way back are in `docs/operations/RELEASE_CHECKLIST.md` and
`docs/operations/MONITORING_AND_INCIDENTS.md`.
