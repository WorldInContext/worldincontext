"""Settings of the product: the Django libraries together, on PostGIS.

They are those of development, unless the environment has a SECRET_KEY: see docker/production.
"""

import os
import sys
from pathlib import Path

from devproject.settings import *  # noqa: F403
from devproject.settings import INSTALLED_APPS, MIDDLEWARE, postgres
from devproject.settings import SECRET_KEY as PUBLIC_KEY

SECRET_KEY = os.environ.get("SECRET_KEY") or PUBLIC_KEY
DEBUG = SECRET_KEY == PUBLIC_KEY
# Django is never published: on a server, the admin is reached through SSH.
ALLOWED_HOSTS = ["localhost", ".localhost", "127.0.0.1", "[::1]"]

# The demo command reuses the sample data of the libraries.
PYTHON = Path(__file__).resolve().parents[1]
sys.path += [
    str(PYTHON / name / "example")
    for name in (
        "django-biographies",
        "django-elections",
        "django-events",
        "django-geography-core",
        "django-heritage",
        "django-indicators",
        "django-infrastructures",
        "django-links",
        "django-parliament",
        "django-public-works",
    )  # fmt: skip
]

INSTALLED_APPS = [
    *INSTALLED_APPS,
    "django.contrib.gis",
    "django.contrib.postgres",  # the index of worldincontext.search
    "django_temporal_core",
    "django_geography_core",
    "django_biographies",
    "django_heritage",
    "django_indicators",
    "django_events",
    "django_infrastructures",
    "django_links",
    "django_mandates",
    "django_parliament",
    "django_public_works",
    "django_elections",
    "django_data_coverage",
    "django_geoaddress",
    "simple_history",
    "django_organizationatlas",
    "worldincontext.accounts",  # before allauth, whose templates it replaces
    # The accounts, and the services they can sign in with, that the API reads. Here, allauth only
    # serves the entrance of the admin: see src/worldincontext/accounts.
    "allauth",
    "allauth.account",
    "allauth.socialaccount",
    "allauth.socialaccount.providers.google",
    "allauth.socialaccount.providers.openid_connect",
    "allauth.mfa",
    "django_rust_bridge",
    "django_providerkit",
    "django_pymissive",
    "django_data_bridge",
    "worldincontext.configured",
    "worldincontext.mail",
    "worldincontext.progress",
    "worldincontext.search",
    "worldincontext.wording",
    "django_tasks_db",
    "worldincontext",
]
MIDDLEWARE = [
    *MIDDLEWARE,
    "allauth.account.middleware.AccountMiddleware",
    "worldincontext.accounts.entrance.SecondFactorMiddleware",
]

if not DEBUG:
    # Django then no longer serves the files of the admin.
    MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")
    STATIC_ROOT = Path(__file__).resolve().parent / "static"

# The entrance of the admin. See "L'entrée de l'administration" in the README.
AUTHENTICATION_BACKENDS = ["worldincontext.accounts.entrance.StaffBackend"]
LOGIN_URL = "account_login"
LOGIN_REDIRECT_URL = "admin:index"
ACCOUNT_LOGOUT_REDIRECT_URL = "account_login"
ACCOUNT_ADAPTER = "worldincontext.accounts.entrance.AccountAdapter"
ACCOUNT_EMAIL_VERIFICATION = "none"  # the API does it
# Wrong passwords and codes, as in the API: 50 per address, and 5 per account, in 15 minutes.
ACCOUNT_RATE_LIMITS = {"login_failed": "50/15m/ip,5/15m/key"}
# They are counted in the cache: in the database, every process sees them and they survive a
# restart. When it is full, entries are lost, so it must be larger than an attacker can fill.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "django_cache",
        "OPTIONS": {"MAX_ENTRIES": 100_000},
    }
}

# The same rules as the API, which cannot run this code: see rust/rust-django-auth.
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": f"django.contrib.auth.password_validation.{name}"}
    for name in (
        "UserAttributeSimilarityValidator",
        "MinimumLengthValidator",
        "CommonPasswordValidator",
        "NumericPasswordValidator",
    )
]
ROOT_URLCONF = "worldincontext.urls"
# The hours shown in the admin, and when a day starts. The database keeps every instant in UTC.
TIME_ZONE = os.environ.get("TIME_ZONE") or "Europe/Paris"
DATABASES = postgres("worldincontext", engine="django.contrib.gis.db.backends.postgis")

# The files of the sources, kept as they were published.
MEDIA_ROOT = Path(__file__).resolve().parent / "media"

# Imports wait in the database for a worker: python manage.py db_worker
# The e-mails have their own, as an import can take hours: db_worker --queue-name emails
TASKS = {"default": {"BACKEND": "django_tasks_db.DatabaseBackend", "QUEUES": ["default", "emails"]}}

# The links that the API asks to send. See "Les e-mails" in the README.
RUST_BRIDGE_EMAILS = {
    "SECRET": os.environ.get("EMAIL_API_SECRET"),
    "APP_URL": os.environ.get("APP_URL", "http://localhost:8090/"),
    "APP_NAME": "WorldInContext",
    "QUEUE": "emails",
}
# The name shown by the applications that give the codes of the second factor.
MFA_TOTP_ISSUER = "WorldInContext"

# "fake" sends nothing: the message is only in the admin.
PYMISSIVE_DEFAULT_PROVIDER = os.environ.get("EMAIL_PROVIDER") or "fake"
PYMISSIVE_ALLOW_FAKE_PROVIDER = True
PYMISSIVE_DEFAULT_SENDER = {
    "name": "WorldInContext",
    "email": os.environ.get("EMAIL_SENDER") or "worldincontext@example.org",
}
PROVIDERKIT_PROVIDERS_CONFIG = {"fake": {"SLEEP_SECONDS": 0, "FAILURE_RATE": 0}}

# Every import declared in the "pipelines" module of a package: nothing to add here.
# The territories come first: the other imports look for them.
DATA_BRIDGE_PIPELINES = ["worldincontext.geography.**.pipelines", "worldincontext.**.pipelines"]
# And those configured in the admin, without code. See src/worldincontext/configured.
DATA_BRIDGE_PIPELINE_SOURCES = ["worldincontext.configured.figures.get_configured"]
# Who is told when a source stays broken: see src/worldincontext/mail/alerts.py. Without any
# address, the active superusers.
DATA_BRIDGE_ALERTS = "worldincontext.mail.alerts.send"
ALERT_EMAILS = [one.strip() for one in os.environ.get("ALERT_EMAIL", "").split(",") if one.strip()]
# How many files to download while an import is recorded, each from another site.
DATA_BRIDGE_DOWNLOADS_AHEAD = int(os.environ.get("DATA_BRIDGE_DOWNLOADS_AHEAD") or 4)
PROVIDERKIT_API_FIELDS = {
    "country": "country: its code",
    "period": "period: a year, a month or a day",
    "value": "value: the figure",
    "label": "label: the name of the country, to help",
    "population": "population: who or what is counted",
    "status": "status: reported, provisional, estimated or forecast",
    "published_on": "published_on: when the source published it",
}
