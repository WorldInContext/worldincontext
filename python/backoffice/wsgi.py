"""What gunicorn runs on a server. manage.py finds the code in the same way."""

import os

from django.core.wsgi import get_wsgi_application

import manage  # noqa: F401

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "settings")
application = get_wsgi_application()
