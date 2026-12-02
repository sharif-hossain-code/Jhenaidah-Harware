"""Production settings. All secrets come from the environment."""

from .base import *  # noqa: F403
from .base import env

DEBUG = False

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = env.bool("DJANGO_SECURE_SSL_REDIRECT", default=True)
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
SECURE_HSTS_SECONDS = env.int("DJANGO_SECURE_HSTS_SECONDS", default=60)
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

# The sandbox payment provider fakes payments. It can only be turned on in
# production deliberately (for a staging site), never by default.
PAYMENT_SANDBOX_ENABLED = env.bool("PAYMENT_SANDBOX_ENABLED", default=False)
PAYMENT_SANDBOX_WEBHOOK_SECRET = env("PAYMENT_SANDBOX_WEBHOOK_SECRET", default="")
if PAYMENT_SANDBOX_ENABLED and len(PAYMENT_SANDBOX_WEBHOOK_SECRET) < 32:
    raise RuntimeError("Set PAYMENT_SANDBOX_WEBHOOK_SECRET (32+ characters) to use the sandbox.")
