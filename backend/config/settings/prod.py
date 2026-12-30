"""Production settings. All secrets come from the environment (see docs/operations/DEPLOYMENT.md).

Start-up fails on an unsafe configuration rather than running with it."""

from .base import *  # noqa: F403
from .base import ALLOWED_HOSTS, REST_FRAMEWORK, SECRET_KEY, env

DEBUG = False

_WEAK_KEY_MARKERS = ("insecure", "change-me", "build-only", "dev-only", "ci-only")
if not env.bool("DJANGO_BUILD_ONLY", default=False):
    if len(SECRET_KEY) < 50 or any(m in SECRET_KEY for m in _WEAK_KEY_MARKERS):
        raise RuntimeError("Set DJANGO_SECRET_KEY to a random value of 50+ characters.")
    if not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS:
        raise RuntimeError("Set DJANGO_ALLOWED_HOSTS to the site's host names.")

# --- HTTPS and security headers (the reverse proxy terminates TLS) ----------
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
# The proxy also passes on the visitor's address, for the audit log and the rate limits.
# Raise this if a load balancer is put in front of the proxy.
TRUSTED_PROXY_COUNT = env.int("TRUSTED_PROXY_COUNT", default=1)
REST_FRAMEWORK["NUM_PROXIES"] = TRUSTED_PROXY_COUNT
SECURE_SSL_REDIRECT = env.bool("DJANGO_SECURE_SSL_REDIRECT", default=True)
# Health probes come from inside the Docker network over plain HTTP.
SECURE_REDIRECT_EXEMPT = [r"^api/v1/health/"]
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
# Start low on a new domain and raise to a year (31536000) once HTTPS is proven.
SECURE_HSTS_SECONDS = env.int("DJANGO_SECURE_HSTS_SECONDS", default=31536000)
SECURE_HSTS_INCLUDE_SUBDOMAINS = env.bool("DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS", default=True)
SECURE_HSTS_PRELOAD = env.bool("DJANGO_SECURE_HSTS_PRELOAD", default=False)
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

# --- Email: production must really send (password resets, order emails) -----
EMAIL_BACKEND = env("EMAIL_BACKEND", default="django.core.mail.backends.smtp.EmailBackend")

# The sandbox payment provider fakes payments. It can only be turned on in
# production deliberately (for a staging site), never by default.
PAYMENT_SANDBOX_ENABLED = env.bool("PAYMENT_SANDBOX_ENABLED", default=False)
PAYMENT_SANDBOX_WEBHOOK_SECRET = env("PAYMENT_SANDBOX_WEBHOOK_SECRET", default="")
if PAYMENT_SANDBOX_ENABLED and len(PAYMENT_SANDBOX_WEBHOOK_SECRET) < 32:
    raise RuntimeError("Set PAYMENT_SANDBOX_WEBHOOK_SECRET (32+ characters) to use the sandbox.")

# --- Error reporting (optional; ADR-0017) -----------------------------------
SENTRY_DSN = env("SENTRY_DSN", default="")
if SENTRY_DSN:
    import sentry_sdk

    from apps.core.monitoring import scrub_event

    sentry_sdk.init(
        dsn=SENTRY_DSN,
        environment=env("SENTRY_ENVIRONMENT", default="production"),
        release=env("APP_RELEASE", default=None),
        traces_sample_rate=env.float("SENTRY_TRACES_SAMPLE_RATE", default=0.0),
        send_default_pii=False,
        before_send=scrub_event,
    )

# Submitting the domain to the browsers' HSTS preload list is a separate, hard-to-undo
# decision for the owner (docs/operations/DEPLOYMENT.md), so the reminder is silenced.
SILENCED_SYSTEM_CHECKS = ["security.W021"]
