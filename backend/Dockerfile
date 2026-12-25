# syntax=docker/dockerfile:1
FROM python:3.13-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

RUN pip install --no-cache-dir uv==0.11.32 \
    && groupadd --system app && useradd --system --gid app --home /app app

WORKDIR /app

# Install dependencies first so they are cached independently of source changes.
COPY pyproject.toml uv.lock ./

FROM base AS dev
RUN uv sync --frozen --no-install-project
COPY . .
# Dev runs as root so `makemigrations` can write into the bind-mounted source tree.
EXPOSE 8000
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]

FROM base AS prod
RUN uv sync --frozen --no-install-project --no-dev
COPY . .
RUN DJANGO_BUILD_ONLY=1 DJANGO_SECRET_KEY=build-only DATABASE_URL=sqlite:////tmp/build.db REDIS_URL=redis://localhost:6379/0 \
    python manage.py collectstatic --noinput --settings=config.settings.prod \
    && mkdir -p private-media beat \
    # Named volumes copy the owner of the folder they are mounted on.
    && chown app:app /app \
    && chown -R app:app private-media beat staticfiles
USER app
EXPOSE 8000
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--access-logfile", "-"]
