.DEFAULT_GOAL := help
COMPOSE := docker compose

help: ## Show available commands
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-18s %s\n", $$1, $$2}'

up: ## Build and start the full development stack
	$(COMPOSE) up --build -d --renew-anon-volumes

down: ## Stop the stack (data volumes are kept)
	$(COMPOSE) down

logs: ## Follow logs from all services
	$(COMPOSE) logs -f

ps: ## Show service status and health
	$(COMPOSE) ps

migrate: ## Apply database migrations
	$(COMPOSE) exec backend python manage.py migrate

makemigrations: ## Create new migrations
	$(COMPOSE) exec backend python manage.py makemigrations

seed: ## Create a sample org, branches, warehouses and users (dev only; needs DEV_SEED_PASSWORD)
	$(COMPOSE) exec -e DEV_SEED_PASSWORD="$${DEV_SEED_PASSWORD:?set DEV_SEED_PASSWORD}" backend python manage.py seed_dev_data

e2e: ## Browser tests against the running stack (run `make seed` first)
	@# The tests sign in more often than the login rate limit allows per minute, so the
	@# limiter's counters are cleared before each file. Development stack only.
	@for spec in frontend/e2e/*.spec.ts; do \
		$(COMPOSE) exec -T backend python manage.py shell -c "from django.core.cache import cache; cache.clear()" >/dev/null && \
		(cd frontend && E2E_PASSWORD="$${DEV_SEED_PASSWORD:?set DEV_SEED_PASSWORD}" npx playwright test "e2e/$$(basename $$spec)" --trace off) || exit 1; \
	done

shell: ## Open a Django shell
	$(COMPOSE) exec backend python manage.py shell

smoke: ## Check API readiness and run a Celery task end to end
	curl -fsS http://localhost:8000/api/v1/health/ready/ && echo
	$(COMPOSE) exec backend python manage.py celery_smoke_test

ops-check: ## Operational checks: database, Redis, worker, postings, emails, backups
	$(COMPOSE) exec -T backend python manage.py ops_check

verify: ## Integrity check: migrations, stock ledger, journals, inventory reconciliation
	$(COMPOSE) exec -T backend python manage.py verify_integrity

backup: ## Back up the development stack to ./backups (see docs/operations/BACKUP_AND_RECOVERY.md)
	BACKUP_DIR=$(CURDIR)/backups COMPOSE="$(COMPOSE)" scripts/backup.sh

restore-check: ## Restore BACKUP=<folder> into a scratch database and verify it
	COMPOSE="$(COMPOSE)" scripts/restore.sh check "$${BACKUP:?set BACKUP=<backup folder>}"

schema: ## Regenerate docs/api/openapi.yaml
	cd backend && uv run python manage.py spectacular --file ../docs/api/openapi.yaml --validate --fail-on-warn --settings=config.settings.test

backend-check: ## Lint, type-check and test the backend (needs Postgres + Redis, e.g. `docker compose up -d db redis`)
	cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy . && uv run pytest

frontend-check: ## Lint, type-check and test the frontend
	cd frontend && npm run lint && npm run typecheck && npm test

check: backend-check frontend-check ## Run every check CI runs

.PHONY: help up down logs ps migrate makemigrations seed e2e shell smoke ops-check verify backup restore-check schema backend-check frontend-check check
