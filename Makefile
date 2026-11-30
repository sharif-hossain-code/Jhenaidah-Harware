.DEFAULT_GOAL := help
COMPOSE := docker compose

help: ## Show available commands
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-18s %s\n", $$1, $$2}'

up: ## Build and start the full development stack
	$(COMPOSE) up --build -d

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

shell: ## Open a Django shell
	$(COMPOSE) exec backend python manage.py shell

smoke: ## Check API readiness and run a Celery task end to end
	curl -fsS http://localhost:8000/api/v1/health/ready/ && echo
	$(COMPOSE) exec backend python manage.py celery_smoke_test

schema: ## Regenerate docs/api/openapi.yaml
	cd backend && uv run python manage.py spectacular --file ../docs/api/openapi.yaml --validate --fail-on-warn --settings=config.settings.test

backend-check: ## Lint, type-check and test the backend (needs Postgres + Redis, e.g. `docker compose up -d db redis`)
	cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy . && uv run pytest

frontend-check: ## Lint, type-check and test the frontend
	cd frontend && npm run lint && npm run typecheck && npm test

check: backend-check frontend-check ## Run every check CI runs

.PHONY: help up down logs ps migrate makemigrations shell smoke schema backend-check frontend-check check
