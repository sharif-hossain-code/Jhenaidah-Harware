"""Celery application.

Workers are started with ``celery -A config worker``. Tasks are discovered from
``tasks.py`` modules inside installed apps.
"""

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

app = Celery("jhenaidah")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
