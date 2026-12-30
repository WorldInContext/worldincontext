"""Development settings of the product: the Django libraries together, on PostGIS."""

import sys
from pathlib import Path

from devproject.settings import *  # noqa: F403
from devproject.settings import INSTALLED_APPS, MIDDLEWARE, postgres

# The demo command reuses the sample data of the libraries.
PYTHON = Path(__file__).resolve().parents[1]
sys.path += [
    str(PYTHON / name / "example")
    for name in (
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
    "django_temporal_core",
    "django_geography_core",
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
    # The accounts, and the services they can sign in with, that the API reads. No page of allauth
    # is served here: see the README.
    "allauth",
    "allauth.account",
    "allauth.socialaccount",
    "allauth.socialaccount.providers.google",
    "allauth.socialaccount.providers.openid_connect",
    "allauth.mfa",
    "django_rust_bridge",
    "django_providerkit",
    "django_data_bridge",
    "worldincontext.configured",
    "worldincontext.progress",
    "django_tasks_db",
    "worldincontext",
]
MIDDLEWARE = [*MIDDLEWARE, "allauth.account.middleware.AccountMiddleware"]
# The same rules as the API, which cannot run this code: see rust/django-rust-auth.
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
DATABASES = postgres("worldincontext", engine="django.contrib.gis.db.backends.postgis")

# The files of the sources, kept as they were published.
MEDIA_ROOT = Path(__file__).resolve().parent / "media"

# Imports wait in the database for a worker: python manage.py db_worker
TASKS = {"default": {"BACKEND": "django_tasks_db.DatabaseBackend"}}
# Every import declared in the "pipelines" module of a package: nothing to add here.
# The territories come first: the other imports look for them.
DATA_BRIDGE_PIPELINES = ["worldincontext.geography.**.pipelines", "worldincontext.**.pipelines"]
# And those configured in the admin, without code. See src/worldincontext/configured.
DATA_BRIDGE_PIPELINE_SOURCES = ["worldincontext.configured.figures.get_configured"]
PROVIDERKIT_API_FIELDS = {
    "country": "country: its code",
    "period": "period: a year, a month or a day",
    "value": "value: the figure",
    "label": "label: the name of the country, to help",
    "population": "population: who or what is counted",
    "status": "status: reported, provisional, estimated or forecast",
    "published_on": "published_on: when the source published it",
}
