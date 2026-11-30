"""Settings used by pytest and CI.

Tests run against a real PostgreSQL database (DATABASE_URL) so that constraints
and locking behave as in production. Redis is required only by tests that are
explicitly about Redis/Celery connectivity.
"""

import os

os.environ.setdefault("DJANGO_SECRET_KEY", "test-only-insecure-secret-key")
os.environ.setdefault("DATABASE_URL", "postgres://jhenaidah:jhenaidah@localhost:5432/jhenaidah")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")

from .base import *  # noqa: E402, F403

DEBUG = False
ALLOWED_HOSTS = ["testserver", "localhost"]
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
LOG_FORMAT = "console"
LOGGING["handlers"]["default"]["formatter"] = "console"  # noqa: F405
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
