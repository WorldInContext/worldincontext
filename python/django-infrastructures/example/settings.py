from devproject.settings import *  # noqa: F403
from devproject.settings import INSTALLED_APPS, postgres

INSTALLED_APPS = [
    *INSTALLED_APPS,
    "django.contrib.gis",
    "django_temporal_core",
    "django_infrastructures",
    "roadworks",
]
DATABASES = postgres("infrastructures", engine="django.contrib.gis.db.backends.postgis")
