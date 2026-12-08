"""WSGI entry point. Preloads the station index and place list so the first request is fast."""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

application = get_wsgi_application()

from routing.warmup import warm_up  # noqa: E402  (needs Django set up first)

warm_up()
