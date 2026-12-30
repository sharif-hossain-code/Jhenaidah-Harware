"""Base settings shared by every environment.

All environment-specific values are read from environment variables (see the
repository's ``.env.example``). Never put real secrets in this file.
"""

from pathlib import Path
from typing import Any

import environ
from celery.schedules import crontab

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
# A local .env file is optional; Docker Compose and CI inject variables directly.
env_file = BASE_DIR.parent / ".env"
if env_file.exists():
    environ.Env.read_env(str(env_file))

SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = env.bool("DJANGO_DEBUG", default=False)
ALLOWED_HOSTS: list[str] = env.list("DJANGO_ALLOWED_HOSTS", default=[])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Third party
    "corsheaders",
    "rest_framework",
    "drf_spectacular",
    # Local domain apps
    "apps.core",
    "apps.organizations",
    "apps.accounts",
    "apps.access",
    "apps.audit",
    "apps.catalog",
    "apps.customers",
    "apps.suppliers",
    "apps.pricing",
    "apps.inventory",
    "apps.purchasing",
    "apps.pos",
    "apps.sales",
    "apps.shop",
    "apps.payments",
    "apps.delivery",
    "apps.accounting",
    "apps.orders",
    "apps.returns",
    "apps.warranty",
    "apps.employees",
    "apps.reporting",
]

AUTH_USER_MODEL = "accounts.User"

MIDDLEWARE = [
    "apps.core.middleware.RequestIDMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

# --- Database -------------------------------------------------------------
# PostgreSQL is the system of record (see ADR-0002).
DATABASES = {"default": env.db("DATABASE_URL")}
DATABASES["default"]["ATOMIC_REQUESTS"] = False
DATABASES["default"]["CONN_MAX_AGE"] = env.int("DATABASE_CONN_MAX_AGE", default=60)
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Cache / Redis --------------------------------------------------------
REDIS_URL = env("REDIS_URL")
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_URL,
    }
}

# --- Celery ---------------------------------------------------------------
CELERY_BROKER_URL = env("CELERY_BROKER_URL", default=REDIS_URL)
CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", default=REDIS_URL)
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_TIME_LIMIT = 300
CELERY_TASK_SOFT_TIME_LIMIT = 270
CELERY_TIMEZONE = "UTC"
CELERY_RESULT_EXPIRES = 24 * 60 * 60
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_WORKER_MAX_TASKS_PER_CHILD = 1000
# Retry policy (ADR-0017): scheduled jobs are idempotent and simply run again on their
# next tick; customer emails retry with backoff (shop.send_order_notification).

# --- Auth -----------------------------------------------------------------
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# --- Sessions, CSRF and email (ADR-0004) -------------------------------------
SESSION_COOKIE_AGE = env.int("SESSION_COOKIE_AGE", default=12 * 60 * 60)
SESSION_SAVE_EVERY_REQUEST = True  # sliding expiry while the user is active
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = False  # the frontend reads it to send X-CSRFToken
PASSWORD_RESET_TIMEOUT = 2 * 60 * 60
FRONTEND_URL = env("FRONTEND_URL", default="http://localhost:3000").rstrip("/")

# Proof-of-delivery signatures and photos (Phase 6). Never under a public URL: the
# API streams them after a permission check. Production should use object storage.
PRIVATE_MEDIA_ROOT = env("PRIVATE_MEDIA_ROOT", default=str(BASE_DIR / "private-media"))
PROOF_MAX_BYTES = 5 * 1024 * 1024
# Browsers send the frontend's Origin through the same-origin proxy, so trust it.
CSRF_TRUSTED_ORIGINS: list[str] = env.list("CSRF_TRUSTED_ORIGINS", default=[FRONTEND_URL])
CSRF_FAILURE_VIEW = "apps.core.views.csrf_failure"
EMAIL_BACKEND = env("EMAIL_BACKEND", default="django.core.mail.backends.console.EmailBackend")
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="no-reply@localhost")
EMAIL_HOST = env("EMAIL_HOST", default="localhost")
EMAIL_PORT = env.int("EMAIL_PORT", default=587)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=True)

# --- Localization (Qatar defaults, see section 5) -------------------------
LANGUAGE_CODE = "en"
LANGUAGES = [("en", "English"), ("ar", "العربية")]
USE_I18N = True
USE_TZ = True
# Timestamps are stored in UTC; BUSINESS_TIME_ZONE is used for display/reporting.
TIME_ZONE = "UTC"
BUSINESS_TIME_ZONE = env("BUSINESS_TIME_ZONE", default="Asia/Qatar")
DEFAULT_CURRENCY = env("DEFAULT_CURRENCY", default="QAR")
DEFAULT_COUNTRY = env("DEFAULT_COUNTRY", default="QA")

# --- Online store and payments (Phase 5, ADR-0009) -------------------------
# The organization the public storefront sells for. Empty: the only one with store
# settings.
STOREFRONT_ORGANIZATION = env("STOREFRONT_ORGANIZATION", default="")
PAYMENT_PROVIDER = env("PAYMENT_PROVIDER", default="sandbox")
# The sandbox fakes a hosted checkout and signs its own webhooks. Off in production.
PAYMENT_SANDBOX_ENABLED = env.bool("PAYMENT_SANDBOX_ENABLED", default=True)
PAYMENT_SANDBOX_WEBHOOK_SECRET = env(
    "PAYMENT_SANDBOX_WEBHOOK_SECRET", default="sandbox-webhook-secret-for-development-only"
)
CELERY_BEAT_SCHEDULE = {
    "expire-unpaid-online-orders": {"task": "shop.expire_unpaid_orders", "schedule": 60.0},
    "post-accounting-events": {"task": "accounting.post_pending_events", "schedule": 60.0},
    # Overdue payment reminders at 08:00 Qatar time (05:00 UTC), each customer at most
    # once a week.
    "send-overdue-reminders": {
        "task": "customers.send_overdue_reminders",
        "schedule": crontab(hour=5, minute=0),
    },
    # Monitoring alerts when this stops (apps.core.monitoring.check_worker).
    "worker-heartbeat": {"task": "core.heartbeat", "schedule": 60.0},
}

# Token for the external uptime monitor's /api/v1/health/ops/ check; unset disables it.
OPS_CHECK_TOKEN = env("OPS_CHECK_TOKEN", default="")
OPS_ALERT_EMAILS: list[str] = env.list("OPS_ALERT_EMAILS", default=[])

# --- Static files ---------------------------------------------------------
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# --- CORS / CSRF ----------------------------------------------------------
CORS_ALLOWED_ORIGINS: list[str] = env.list("CORS_ALLOWED_ORIGINS", default=[])
CORS_ALLOW_CREDENTIALS = True
CORS_EXPOSE_HEADERS = ["X-Request-ID"]

# --- Client address -------------------------------------------------------
# How many reverse proxies in front of the app add to X-Forwarded-For. With 0 the header
# is ignored, because a visitor could write anything in it.
TRUSTED_PROXY_COUNT = 0

# --- Django REST Framework ------------------------------------------------
REST_FRAMEWORK = {
    # Deny by default: every endpoint must opt in to anonymous access explicitly.
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 50,
    "DEFAULT_THROTTLE_RATES": {
        "login": env("THROTTLE_LOGIN", default="10/min"),
        "password": env("THROTTLE_PASSWORD", default="5/hour"),
        "checkout": env("THROTTLE_CHECKOUT", default="30/min"),
        "quick_order": env("THROTTLE_QUICK_ORDER", default="30/min"),
    },
    "EXCEPTION_HANDLER": "apps.core.exceptions.api_exception_handler",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Jhenaidah Building Materials & Hardware API",
    "DESCRIPTION": "API for the Jhenaidah ERP, POS and storefront.",
    "VERSION": "0.1.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "SCHEMA_PATH_PREFIX": r"/api/v1",
    # The schema reveals the full API surface; only staff may read it outside development.
    "SERVE_PERMISSIONS": ["rest_framework.permissions.IsAdminUser"],
    "ENUM_NAME_OVERRIDES": {
        "ReturnDispositionEnum": "apps.sales.models.Disposition",
        "ReturnReasonEnum": "apps.returns.models.ReturnReason",
        "ReturnRequestStatusEnum": "apps.returns.models.ReturnStatus",
        "WarrantyClaimStatusEnum": "apps.warranty.models.ClaimStatus",
        "EmployeeStatusEnum": "apps.employees.models.EmployeeStatus",
        "AttendanceStatusEnum": "apps.employees.models.AttendanceStatus",
        "LeaveStatusEnum": "apps.employees.models.LeaveStatus",
        "PayrollRunStatusEnum": "apps.employees.models.RunStatus",
        "InspectionResultEnum": ["restocked", "damaged"],
        "SaleStatusEnum": "apps.sales.models.SaleStatus",
        "RegisterSessionStatusEnum": "apps.pos.models.SessionStatus",
        "PaymentMethodEnum": "apps.sales.models.PaymentMethod",
        "OnlineOrderStatusEnum": "apps.shop.models.OrderStatus",
        "OnlinePaymentStatusEnum": "apps.payments.models.PaymentStatus",
        "LanguageEnum": "apps.shop.models.LANGUAGES",
        "PickListStatusEnum": "apps.delivery.models.PickListStatus",
        "DeliveryStatusEnum": "apps.delivery.models.DeliveryStatus",
        "DeliveryFailureReasonEnum": "apps.delivery.models.FailureReason",
        "DeliverySlotEnum": "apps.delivery.models.DeliverySlot",
        "AdjustmentReasonEnum": "apps.inventory.models.AdjustmentReason",
        "AccountTypeEnum": "apps.accounting.models.AccountType",
        "AccountCategoryEnum": "apps.accounting.models.AccountCategory",
        "MappingKeyEnum": "apps.accounting.models.MappingKey",
        "PeriodStatusEnum": "apps.accounting.models.PeriodStatus",
        "JournalStatusEnum": "apps.accounting.models.JournalStatus",
        "JournalKindEnum": "apps.accounting.models.JournalKind",
        "PostingEventKindEnum": "apps.accounting.models.EventKind",
        "PostingEventStatusEnum": "apps.accounting.models.EventStatus",
        "CashBankKindEnum": "apps.accounting.models.CashBankKind",
        "AccountingDocumentStatusEnum": "apps.accounting.models.DocumentStatus",
        "PaymentDirectionEnum": "apps.accounting.models.PaymentDirection",
        "QuotationStatusEnum": "apps.orders.models.QuotationStatus",
        "SalesOrderStatusEnum": "apps.orders.models.OrderStatus",
        "AddressKindEnum": "apps.customers.models.AddressKind",
        "CommunicationKindEnum": "apps.customers.models.CommunicationKind",
    },
}

# --- Logging --------------------------------------------------------------
LOG_LEVEL = env("LOG_LEVEL", default="INFO")
LOG_FORMAT = env("LOG_FORMAT", default="json")  # "json" or "console"

LOGGING: dict[str, Any] = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "request_id": {"()": "apps.core.logging.RequestIDFilter"},
    },
    "formatters": {
        "json": {
            "()": "pythonjsonlogger.json.JsonFormatter",
            "fmt": "%(asctime)s %(levelname)s %(name)s %(message)s %(request_id)s",
            "rename_fields": {"asctime": "timestamp", "levelname": "level", "name": "logger"},
        },
        "console": {
            "format": "%(asctime)s %(levelname)-8s [%(request_id)s] %(name)s: %(message)s",
        },
    },
    "handlers": {
        "default": {
            "class": "logging.StreamHandler",
            "formatter": LOG_FORMAT,
            "filters": ["request_id"],
        },
    },
    "root": {"handlers": ["default"], "level": LOG_LEVEL},
    "loggers": {
        "django.db.backends": {"level": "WARNING"},
    },
}
