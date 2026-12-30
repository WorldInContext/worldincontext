"""A server that only the API may reach: manage.py runserver 8001 --settings internal_settings

It only answers the requests of e-mails. The admin does not have their address.
"""

from settings import *  # noqa: F403

ROOT_URLCONF = "django_rust_bridge.urls"
# DEBUG would also accept localhost. "emails" is the name of this service in compose.yaml.
ALLOWED_HOSTS = ["emails", "localhost", "127.0.0.1"]
