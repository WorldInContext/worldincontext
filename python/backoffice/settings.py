"""Development settings of the product: the Django libraries together, on PostGIS."""

import sys
from pathlib import Path

from devproject.settings import *  # noqa: F403
from devproject.settings import INSTALLED_APPS, postgres

# The demo command reuses the sample data of the libraries.
PYTHON = Path(__file__).resolve().parents[1]
sys.path += [
    str(PYTHON / name / "example") for name in ("django-geography-core", "django-indicators")
]

INSTALLED_APPS = [
    *INSTALLED_APPS,
    "django.contrib.gis",
    "django_temporal_core",
    "django_geography_core",
    "django_indicators",
    "django_data_coverage",
    "django_rust_bridge",
    "worldincontext",
]
DATABASES = postgres("worldincontext", engine="django.contrib.gis.db.backends.postgis")
